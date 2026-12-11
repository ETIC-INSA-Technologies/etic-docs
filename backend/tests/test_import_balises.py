"""Import des balises de référence — ADM-03, §15.15, NFR-04 (`services/import_balises.py`).

La liste versionnée (`seeds/balises_reference.json`) porte les balises des templates d'ETIC et
les types de référence qui les emploient. L'import la **complète** dans la base : il crée ce qui
manque, rattache ce qui manque, et ne modifie, ne détache ni ne supprime jamais rien. HubSpot est
simulé au niveau HTTP (`respx`) : la vérification des propriétés sur le portail est la vraie.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from typing import Any

import pytest
import respx
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import natures
from app.models import Balise, EvenementAudit, TypeDocument, TypeDocumentBalise
from app.schemas.balise import BaliseIn
from app.services import audit, balises, resolution_balises, types_document
from app.services.import_balises import (
    LISTE_REFERENCE,
    BaliseReference,
    BilanImport,
    charger_liste,
    importer,
)
from tests.aides import charger_module, evenements_audit

LISTE = charger_liste()

# Les cas limites de l'import portent sur une liste courte : un import de la liste complète coûte
# environ 90 ms. Elle reste éprouvée entière par `test_adm03_import_sur_base_vide…`.
PETITE_LISTE = [
    BaliseReference(cle="etude.titre", source="etude.titre", titre="Titre", types=["CE", "PC"]),
    BaliseReference(cle="etude.numero", source="etude.numero", titre="Numéro", types=["NDA", "RM"]),
    BaliseReference(
        cle="hubspot.entreprise.numero_de_siret",
        source="hubspot.entreprise.numero_de_siret",
        format="siret",
        titre="SIRET",
        types=["CE", "NDA"],
    ),
    BaliseReference(
        cle="intervenant.retribution_lettres",
        source="intervenant.retribution",
        format="montant_lettres",
        titre="Rétribution en lettres",
        types=["RM"],
    ),
]


@pytest.fixture
def portail(definitions_hubspot) -> dict[str, respx.Route]:
    """Le portail connaît chaque propriété que la liste désigne (la courte en est un
    sous-ensemble) ; rend la route de chaque objet."""
    par_objet: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entree in LISTE:
        if (designee := resolution_balises.propriete_designee(entree.source)) is not None:
            par_objet[designee.objet].append({"name": designee.nom})
    return {
        objet: definitions_hubspot(objet, *definitions) for objet, definitions in par_objet.items()
    }


def _rattachements(db: Session) -> set[tuple[str, str]]:
    db.expire_all()
    return set(
        db.execute(
            select(TypeDocument.code, Balise.cle)
            .join(TypeDocumentBalise, TypeDocumentBalise.type_document_id == TypeDocument.id)
            .join(Balise, Balise.id == TypeDocumentBalise.balise_id)
        ).all()
    )


def _attendus(liste: list[BaliseReference]) -> set[tuple[str, str]]:
    return {(code, entree.cle) for entree in liste for code in entree.types}


def _nb_balises(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Balise)) or 0


# --- La liste -------------------------------------------------------------------------------


def test_adm03_la_liste_de_reference_est_valide():
    """Clés uniques et telles qu'un template les écrit, sources du catalogue (ou propriétés du
    portail bien formées) au format admis, types qui sont des natures, et aucune balise qu'un de
    ses types ne remplirait jamais."""
    assert LISTE_REFERENCE.name == "balises_reference.json"
    cles = [entree.cle for entree in LISTE]
    assert len(cles) == len(set(cles))
    for entree in LISTE:
        definition = BaliseIn.model_validate(entree.model_dump(exclude={"types"}))
        assert balises.normaliser(definition) == definition, entree.cle
        assert resolution_balises.source_connue(entree.source), entree.cle
        assert entree.format in resolution_balises.formats_admis(entree.source), entree.cle
        if entree.source.startswith(resolution_balises.PREFIXE_HUBSPOT):
            assert resolution_balises.propriete_designee(entree.source) is not None, entree.cle
        assert entree.titre, entree.cle
        assert len(entree.types) == len(set(entree.types)), entree.cle
        for code in entree.types:
            nature = natures.NATURES.get(code)
            assert nature is not None, (entree.cle, code)
            if resolution_balises.source_intervenant(entree.source):
                assert nature.cible == natures.CIBLE_INTERVENANT, (entree.cle, code)
            if resolution_balises.source_livrable(entree.source):
                assert nature.cible == natures.CIBLE_LIVRABLE, (entree.cle, code)
            if resolution_balises.source_avenant(entree.source):
                assert nature.avenant_de, (entree.cle, code)


def test_la_petite_liste_ne_designe_que_des_sources_de_la_liste_de_reference():
    """Les cas limites portent sur `PETITE_LISTE` : ses sources (et formats) doivent rester ceux
    de la vraie liste, sans quoi ils éprouveraient des balises que l'import ne voit jamais."""
    reelles = {(entree.source, entree.format) for entree in LISTE}
    assert {(entree.source, entree.format) for entree in PETITE_LISTE} <= reelles


def test_adm03_la_liste_versionnee_est_deja_normalisee():
    """Le chargement normalise chaque entrée ; le fichier, lui, doit déjà l'être : une espace
    parasite dans une clé ou une source se corrige dans `balises_reference.json`, pas en silence
    à chaque import."""
    brute = json.loads(LISTE_REFERENCE.read_text(encoding="utf-8"))
    assert brute == [entree.model_dump(mode="json", exclude_none=True) for entree in LISTE]


def test_adm03_la_liste_suit_les_decisions_du_2026_10_21():
    """`acompte.nombre_factures` n'est plus employée ; `acompte.actif` est interrogée par la PC,
    `etude.reference_cc` remplace les « XXXX/CC » du BC et du BC RE."""
    par_cle = {entree.cle: entree for entree in LISTE}
    assert "acompte.nombre_factures" not in par_cle
    assert "PC" in par_cle["acompte.actif"].types
    assert {"BC", "BCRE"} <= set(par_cle["etude.reference_cc"].types)


# --- L'import -------------------------------------------------------------------------------


async def test_adm03_import_sur_base_vide_cree_et_rattache_tout(
    db: Session, types_reference, portail
):
    bilan = await importer(db, LISTE)
    db.commit()

    assert sorted(bilan.creees) == sorted(entree.cle for entree in LISTE)
    assert bilan.nb_rattachements == len(_attendus(LISTE))
    assert (bilan.ecarts, bilan.refus, bilan.types_absents) == ([], [], {})
    assert _rattachements(db) == _attendus(LISTE)
    cree = db.scalar(select(Balise).where(Balise.cle == "intervenant.retribution_lettres"))
    assert (cree.source, cree.format) == ("intervenant.retribution", "montant_lettres")
    # Une lecture des définitions par objet du portail, pour toute la liste.
    assert {objet: route.call_count for objet, route in portail.items()} == dict.fromkeys(
        portail, 1
    )


async def test_nfr04_l_import_se_journalise_comme_l_admin_par_l_acteur_systeme(
    db: Session, types_reference, portail
):
    """Une `balise.creation` par balise créée, sur la balise ; une `type.modification` par type
    dont le choix des balises change, sur le type : le journal filtré par cible les montre, comme
    pour une écriture de l'admin (`details.origine = "import"`, comme le seed)."""
    await importer(db, PETITE_LISTE)
    db.commit()

    evenements = evenements_audit(db)
    assert {e.acteur_type for e in evenements} == {audit.ACTEUR_SYSTEME}
    assert {e.acteur_id for e in evenements} == {None}
    assert {e.details["origine"] for e in evenements} == {"import"}
    creations = evenements_audit(db, action=audit.ACTION_BALISE_CREATION)
    assert len(creations) == len(PETITE_LISTE)
    cree = db.scalar(select(Balise).where(Balise.cle == "etude.titre"))
    (creation,) = [e for e in creations if e.cible_id == str(cree.id)]
    assert creation.cible_type == audit.CIBLE_BALISE
    assert creation.details == {
        "cle": "etude.titre",
        "source": cree.source,
        "format": cree.format,
        "origine": "import",
    }
    modifications = evenements_audit(db, action=audit.ACTION_TYPE_MODIFICATION)
    assert len(modifications) == len({code for code, _ in _attendus(PETITE_LISTE)})
    ce = types_reference["CE"]
    (du_ce,) = [e for e in modifications if e.cible_id == str(ce.id)]
    assert du_ce.cible_type == audit.CIBLE_TYPE_DOCUMENT
    assert du_ce.details["operation"] == "balises"
    assert du_ce.details["code"] == "CE"
    assert du_ce.details["ajoutees"] == sorted(
        cle for code, cle in _attendus(PETITE_LISTE) if code == "CE"
    )
    assert (du_ce.details["retirees"], du_ce.details["remises"]) == ([], [])
    assert len(evenements) == len(creations) + len(modifications)


async def test_adm03_un_second_import_n_ecrit_rien(db: Session, types_reference, portail):
    await importer(db, PETITE_LISTE)
    db.commit()
    avant = (_nb_balises(db), _rattachements(db), len(evenements_audit(db)))

    bilan = await importer(db, PETITE_LISTE)
    db.commit()

    assert (bilan.creees, bilan.rattachements, bilan.ecrit) == ([], {}, False)
    assert len(bilan.deja_presentes) == len(PETITE_LISTE)
    assert (_nb_balises(db), _rattachements(db), len(evenements_audit(db))) == avant


async def test_adm03_une_balise_existante_n_est_jamais_modifiee_l_ecart_est_signale(
    db: Session, types_reference, portail
):
    """Source et format différents : écarts, laissés tels qu'en base ; titre et description, des
    libellés différents. La balise est tout de même rattachée à ses types : la clé est celle du
    template."""
    db.add(
        Balise(
            cle="etude.titre",
            titre="À moi",
            source="etude.numero",
            format="texte",
            description="Ma note",
        )
    )
    db.commit()

    bilan = await importer(db, PETITE_LISTE)
    db.commit()

    assert [(e.cle, e.champ, e.en_base, e.liste) for e in bilan.ecarts] == [
        ("etude.titre", "source", "etude.numero", "etude.titre")
    ]
    assert [(e.cle, e.champ, e.en_base, e.liste) for e in bilan.libelles_differents] == [
        ("etude.titre", "titre", "À moi", "Titre"),
        ("etude.titre", "description", "Ma note", None),
    ]
    assert "etude.titre" not in bilan.creees
    db.expire_all()
    balise = db.scalar(select(Balise).where(Balise.cle == "etude.titre"))
    assert (balise.source, balise.titre, balise.description) == ("etude.numero", "À moi", "Ma note")
    assert _rattachements(db) == _attendus(PETITE_LISTE)
    # Rien n'est journalisé de la balise existante : elle n'est pas créée.
    creations = evenements_audit(db, action=audit.ACTION_BALISE_CREATION)
    assert "etude.titre" not in {e.details["cle"] for e in creations}


async def test_adm03_une_entree_aux_espaces_parasites_est_lue_normalisee(
    db: Session, types_reference, tmp_path
):
    """La liste est normalisée au chargement, comme une saisie de l'admin : une clé, une source
    ou un titre aux espaces de bord désigne la balise en base — déjà présente, sans
    faux écart ni libellé différent."""
    db.add(Balise(cle="etude.titre", source="etude.titre", format="texte", titre="Titre"))
    db.commit()
    chemin = tmp_path / "liste.json"
    entree = {
        "cle": " etude.titre ",
        "source": "etude.titre ",
        "titre": "Titre ",
        "types": ["CE"],
    }
    chemin.write_text(json.dumps([entree]), encoding="utf-8")

    liste = charger_liste(chemin)
    bilan = await importer(db, liste)

    assert (liste[0].cle, liste[0].source, liste[0].titre) == (
        "etude.titre",
        "etude.titre",
        "Titre",
    )
    assert (bilan.creees, bilan.deja_presentes) == ([], ["etude.titre"])
    assert (bilan.ecarts, bilan.libelles_differents, bilan.refus) == ([], [], [])
    assert bilan.rattachements == {"CE": ["etude.titre"]}


async def test_adm03_un_rattachement_retire_par_l_admin_est_remis_et_signale_a_part(
    db: Session, types_reference, portail, principal_manage
):
    """L'import complète, il ne converge pas vers un état : une balise de la liste que l'admin a
    retirée d'un de ses types y revient — signalée à part des rattachements neufs, d'après le
    journal —, et rien d'autre ne bouge."""
    await importer(db, PETITE_LISTE)
    db.commit()
    ce = db.scalar(select(TypeDocument).where(TypeDocument.code == "CE"))
    gardees = [balise.id for balise in ce.balises if balise.cle != "etude.titre"]
    types_document.remplacer_balises(
        db, type_document_id=ce.id, balise_ids=gardees, principal=principal_manage
    )
    db.commit()

    bilan = await importer(db, PETITE_LISTE)
    db.commit()

    assert bilan.creees == []
    assert (bilan.rattachements, bilan.remises) == ({}, {"CE": ["etude.titre"]})
    assert bilan.nb_rattachements == 1
    assert _rattachements(db) == _attendus(PETITE_LISTE)
    derniere = evenements_audit(db, action=audit.ACTION_TYPE_MODIFICATION)[-1]
    assert (derniere.acteur_type, derniere.cible_id) == (audit.ACTEUR_SYSTEME, str(ce.id))
    assert (derniere.details["ajoutees"], derniere.details["remises"]) == (
        ["etude.titre"],
        ["etude.titre"],
    )


async def test_adm03_un_rattachement_manquant_sans_retrait_au_journal_est_neuf(
    db: Session, types_reference, portail
):
    """Une balise absente d'un type sans que le journal dise que l'admin l'en a retirée : c'est
    un rattachement neuf, pas une remise."""
    db.add(Balise(cle="etude.titre", source="etude.titre", format="texte", titre="Titre"))
    db.commit()

    bilan = await importer(db, PETITE_LISTE)

    assert bilan.remises == {}
    assert "etude.titre" in bilan.rattachements["CE"]


async def test_adm03_un_type_absent_est_signale_et_les_balises_creees_pour_les_autres(
    db: Session, types_reference, portail
):
    db.delete(types_reference["NDA"])
    db.commit()

    bilan = await importer(db, PETITE_LISTE)
    db.commit()

    attendus = _attendus(PETITE_LISTE)
    assert set(bilan.types_absents) == {"NDA"}
    assert set(bilan.types_absents["NDA"]) == {cle for code, cle in attendus if code == "NDA"}
    assert sorted(bilan.creees) == sorted(entree.cle for entree in PETITE_LISTE)
    assert _rattachements(db) == {(code, cle) for code, cle in attendus if code != "NDA"}


async def test_adm03_une_propriete_absente_du_portail_est_refusee_sans_arreter_l_import(
    db: Session, types_reference, definitions_hubspot
):
    """Même vérification que l'admin : la balise refusée n'est ni créée ni rattachée."""
    entrees = [
        BaliseReference(
            cle="hubspot.entreprise.numero_de_siret",
            source="hubspot.entreprise.numero_de_siret",
            titre="SIRET",
            types=["CE"],
        ),
        BaliseReference(cle="etude.titre", source="etude.titre", titre="Titre", types=["CE"]),
    ]
    definitions_hubspot("companies", {"name": "name"})

    bilan = await importer(db, entrees)
    db.commit()

    assert bilan.creees == ["etude.titre"]
    (refus,) = bilan.refus
    assert (refus.cle, refus.type_code) == ("hubspot.entreprise.numero_de_siret", None)
    assert "numero_de_siret" in refus.motif
    assert _rattachements(db) == {("CE", "etude.titre")}


async def test_adm03_un_rattachement_que_le_type_ne_remplirait_pas_est_refuse(
    db: Session, types_reference
):
    """Une balise déjà en base avec une source d'intervenant ne se rattache pas à un type qui
    n'a pas l'intervenant pour cible : le contrôle de l'admin porte sur la source en base."""
    db.add(Balise(cle="etude.titre", titre="Titre", source="intervenant.nom", format="texte"))
    db.commit()
    entree = BaliseReference(
        cle="etude.titre", titre="Titre", source="etude.titre", types=["CE", "RM"]
    )

    bilan = await importer(db, [entree])
    db.commit()

    (refus,) = bilan.refus
    assert (refus.cle, refus.type_code) == ("etude.titre", "CE")
    assert bilan.rattachements == {"RM": ["etude.titre"]}


# --- Le script ------------------------------------------------------------------------------


def _script():
    return charger_module(LISTE_REFERENCE.parents[1] / "scripts" / "importer_balises.py")


def test_adm03_la_simulation_n_ecrit_rien_et_rend_le_meme_rapport(
    db: Session, types_reference, portail, capsys, monkeypatch
):
    script = _script()
    monkeypatch.setattr(script, "charger_liste", lambda: PETITE_LISTE)
    nb = len(PETITE_LISTE)

    assert script.main(["--simulation"]) == 0
    simulation = capsys.readouterr().out
    assert (_nb_balises(db), _rattachements(db), evenements_audit(db)) == (0, set(), [])
    assert "SIMULATION" in simulation
    assert f"Balises qui seraient créées ({nb})" in simulation

    assert script.main([]) == 0
    import_reel = capsys.readouterr().out
    assert _nb_balises(db) == nb
    assert _rattachements(db) == _attendus(PETITE_LISTE)
    assert f"Balises qui ont été créées ({nb})" in import_reel
    assert len(evenements_audit(db, action=audit.ACTION_BALISE_CREATION)) == nb


def test_adm03_le_rapport_signale_les_remises_a_part():
    bilan = BilanImport(rattachements={"PC": ["etude.numero"]}, remises={"CE": ["etude.titre"]})

    texte = _script().rapport(bilan, LISTE, simulation=False)

    assert "Rattachements qui ont été ajoutés (1) :\n  PC (1) : etude.numero" in texte
    assert (
        "Balises rattachées de nouveau après un retrait par l'admin (1) :\n  CE (1) : etude.titre"
    ) in texte
    assert "2 rattachement(s) ajouté(s) dont 1 après un retrait" in texte


def test_adm03_les_avertissements_du_script_gardent_leurs_extras_sur_stderr(monkeypatch, capsys):
    """« HubSpot n'a pas répondu » sort avec sa cause (service, code, objet), en JSON sur
    stderr : le rapport reste seul sur stdout."""
    racine = logging.getLogger()
    monkeypatch.setattr(racine, "handlers", [])
    monkeypatch.setattr(racine, "level", racine.level)

    _script()._journaliser_sur_stderr()
    logging.getLogger("app.services.balises").warning(
        "propriété de balise non vérifiée : HubSpot n'a pas répondu",
        extra={"service": "hubspot", "code": "external_service_unavailable", "objet": "deals"},
    )

    sorties = capsys.readouterr()
    assert sorties.out == ""
    ligne = json.loads(sorties.err.strip().splitlines()[-1])
    assert (ligne["service"], ligne["code"], ligne["objet"]) == (
        "hubspot",
        "external_service_unavailable",
        "deals",
    )


def test_adm03_une_erreur_empeche_l_import_et_sort_en_echec(
    db: Session, types_reference, portail, capsys, monkeypatch
):
    script = _script()

    async def _panne(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("base injoignable")

    monkeypatch.setattr(script, "importer", _panne)

    assert script.main([]) == 1
    assert "rien n'a été écrit" in capsys.readouterr().err
    assert _nb_balises(db) == 0
    assert db.scalar(select(func.count()).select_from(EvenementAudit)) == 0


# --- Migration 0039 ---------------------------------------------------------------------

(_CHEMIN_0039,) = (LISTE_REFERENCE.parents[1] / "alembic" / "versions").glob("0039_*.py")
M0039 = charger_module(_CHEMIN_0039)
(_TYPE_DE_LIVRABLE, _DESCRIPTION_AVANT), (_GARANTIE, _DESCRIPTION_APRES) = M0039.AVANT, M0039.APRES


def _migrer_0039(connexion: sa.Connection, sens: str) -> None:
    with Operations.context(MigrationContext.configure(connexion)):
        getattr(M0039, sens)()


def _balises_0038(connexion: sa.Connection, *lignes: tuple[int, str, str, str | None]) -> None:
    connexion.exec_driver_sql(
        "CREATE TABLE balises (id INTEGER PRIMARY KEY, cle TEXT UNIQUE, source TEXT, "
        "description TEXT)"
    )
    for ligne in lignes:
        connexion.execute(
            sa.text("INSERT INTO balises VALUES (:i, :c, :s, :d)"),
            dict(zip(("i", "c", "s", "d"), ligne, strict=True)),
        )


def _lire(connexion: sa.Connection) -> set[tuple[Any, ...]]:
    lignes = connexion.execute(sa.text("SELECT id, cle, source, description FROM balises"))
    return {tuple(ligne) for ligne in lignes}


def test_0039_renomme_la_balise_du_type_de_livrable_en_garantie_et_y_revient() -> None:
    """La clé et la description suivent si ce sont celles de la liste ; une clé ou une
    description réglée à la main est gardée ; les autres balises ne bougent pas."""
    avant = {
        (1, _TYPE_DE_LIVRABLE, _TYPE_DE_LIVRABLE, _DESCRIPTION_AVANT),
        (2, "livrable_maison", _TYPE_DE_LIVRABLE, "Réglée à la main"),
        (3, "etude.titre", "etude.titre", None),
    }
    with sa.create_engine("sqlite://").begin() as connexion:
        _balises_0038(connexion, *avant)

        _migrer_0039(connexion, "upgrade")
        apres = {
            (1, _GARANTIE, _GARANTIE, _DESCRIPTION_APRES),
            (2, "livrable_maison", _GARANTIE, "Réglée à la main"),
            (3, "etude.titre", "etude.titre", None),
        }
        assert _lire(connexion) == apres
        _migrer_0039(connexion, "upgrade")
        assert _lire(connexion) == apres

        _migrer_0039(connexion, "downgrade")
        assert _lire(connexion) == avant


def test_0039_une_cle_garantie_deja_prise_ne_change_que_la_source() -> None:
    with sa.create_engine("sqlite://").begin() as connexion:
        _balises_0038(
            connexion,
            (1, _TYPE_DE_LIVRABLE, _TYPE_DE_LIVRABLE, _DESCRIPTION_AVANT),
            (2, _GARANTIE, _GARANTIE, None),
        )

        _migrer_0039(connexion, "upgrade")

        assert _lire(connexion) == {
            (1, _TYPE_DE_LIVRABLE, _GARANTIE, _DESCRIPTION_AVANT),
            (2, _GARANTIE, _GARANTIE, None),
        }


def test_0039_la_liste_de_reference_porte_la_balise_de_la_garantie() -> None:
    """La migration renomme vers la balise de la liste : un import ultérieur la retrouve. Son
    titre a perdu depuis le tiret cadratin (0055)."""
    (garantie,) = [b for b in LISTE if b.cle == _GARANTIE]
    source, titre = M0039.APRES
    assert (garantie.source, garantie.titre) == (source, titre.replace("—", "-"))
    assert not any(b.source == _TYPE_DE_LIVRABLE for b in LISTE)


# --- Migration 0050 ---------------------------------------------------------------------

(_CHEMIN_0050,) = (LISTE_REFERENCE.parents[1] / "alembic" / "versions").glob("0050_*.py")
M0050 = charger_module(_CHEMIN_0050)


def test_0050_la_description_devient_le_titre_et_y_revient() -> None:
    """Toute description devient le titre, sur une ligne et coupée à la longueur d'un titre ;
    elle se vide si le titre la reprend à l'identique, reste entière sinon. Sans description, le
    titre est la clé."""
    longue = "Montant " + "x" * M0050.LONGUEUR_TITRE
    avant = {
        (1, "acompte.montant_ht", "acompte.montant_ht", "Acompte — montant HT"),
        (2, "etude.titre", "etude.titre", None),
        (3, "etude.numero", "etude.numero", longue),
        (4, "etude.code", "etude.code", " Code\r\n\r\nde l'étude\n"),
        (5, "etude.vide", "etude.vide", " \n "),
        (6, "etude.date", "etude.date", "Date du contrat "),
    }
    with sa.create_engine("sqlite://").begin() as connexion:
        _balises_0038(connexion, *avant)

        with Operations.context(MigrationContext.configure(connexion)):
            M0050.upgrade()
        lignes = connexion.execute(sa.text("SELECT id, titre, description FROM balises"))
        assert {tuple(ligne) for ligne in lignes} == {
            (1, "Acompte — montant HT", None),
            (2, "etude.titre", None),
            (3, longue[: M0050.LONGUEUR_TITRE], longue),
            (4, "Code de l'étude", " Code\r\n\r\nde l'étude\n"),
            (5, "etude.vide", " \n "),
            (6, "Date du contrat", None),
        }

        with Operations.context(MigrationContext.configure(connexion)):
            M0050.downgrade()
        # Seules les espaces de bord d'une description vidée ne reviennent pas.
        bordee = (6, "etude.date", "etude.date", "Date du contrat ")
        assert _lire(connexion) == (avant - {bordee}) | {(*bordee[:3], "Date du contrat")}


# --- Migration 0055 ---------------------------------------------------------------------

(_CHEMIN_0055,) = (LISTE_REFERENCE.parents[1] / "alembic" / "versions").glob("0055_*.py")
M0055 = charger_module(_CHEMIN_0055)


def test_0055_les_titres_perdent_le_tiret_cadratin_et_la_mention_toutes_les_lignes() -> None:
    """Chaque séparateur « — » d'un titre devient « - », la mention « (toutes les lignes) » qui
    le termine disparaît ; un « — » collé, une mention au milieu et les descriptions restent."""
    with sa.create_engine("sqlite://").begin() as connexion:
        connexion.execute(sa.text("CREATE TABLE balises (id INT, titre TEXT, description TEXT)"))
        connexion.execute(
            sa.text(
                "INSERT INTO balises VALUES (1, 'Acompte — montant HT', 'a — b'), "
                "(2, 'Phase — date de fin (toutes les lignes)', NULL), (3, 'etude.titre', NULL), "
                "(4, 'Période 2025—2026 (toutes les lignes) incluses', NULL)"
            )
        )

        with Operations.context(MigrationContext.configure(connexion)):
            M0055.upgrade()
        lignes = connexion.execute(sa.text("SELECT id, titre, description FROM balises"))
        assert {tuple(ligne) for ligne in lignes} == {
            (1, "Acompte - montant HT", "a — b"),
            (2, "Phase - date de fin", None),
            (3, "etude.titre", None),
            (4, "Période 2025—2026 (toutes les lignes) incluses", None),
        }
