"""Génération composée d'un Google Docs, de bout en bout — GEN-09, GEN-10, GEN-14, NFR-06.

Même dispositif que `test_generation.py`, dont ce fichier reprend les sources (HubSpot et
l'annuaire mockés, services Google simulés) : la route de génération, le vrai client Drive et
le vrai client Docs/Slides, sur un template de PVF qui porte un tableau des livrables et un bloc
conditionnel.

Les éléments des listes viennent soit de l'étude elle-même — son JSON écrit par la route
d'édition, puis la vraie résolution (`Resolution.fournisseur`), sans substitut —, soit, pour
les cas de géométrie et de panne, d'un faux `FournisseurElements` posé à la place de celui de la
résolution (fixture `elements`).
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.typographie import montant_document
from app.integrations.drive import MIME_DOCUMENT
from app.models import Document
from app.services.resolution_balises import Resolution, neutraliser_balises
from tests.aides import rattacher_balise
from tests.aides_generation import (
    RACINE_DRIVE,
    _a_la_corbeille,
    _erreur,
    _generer,
    _simuler,
    _sources,  # noqa: F401 - sources de la génération (autouse)
)
from tests.faux_docs_slides_structure import document, paragraphe, tableau_docs
from tests.faux_drive import lecture_de_contenu, requete_en_panne
from tests.faux_elements import FauxElements

NOM_COPIE = "0421 - PVF - Procès-verbal de fin d'étude"


def _template_pvf(*, condition: str = "livrables not empty") -> dict:
    return document(
        paragraphe("Procès-verbal de fin de l'étude {{numero}}"),
        paragraphe("{{#if numero is 0421}}"),
        paragraphe("Clause propre à l'étude 0421."),
        paragraphe("{{/if}}"),
        paragraphe(f"{{{{#if {condition}}}}}"),
        paragraphe("Livrables validés :"),
        tableau_docs(
            [
                ["Livrable", "Pièce de validation"],
                ["{{livrable.nom}}", "{{livrable.format}} — étude {{numero}}"],
            ],
            entete=1,
        ),
        paragraphe("{{/if}}"),
        paragraphe("Fait à Villeurbanne."),
    )


@pytest.fixture
def type_pvf(db: Session, type_reference, drive_simule):
    def _type(structure: dict | None = None):
        type_document = type_reference(
            "PVF",
            template_drive_file_id=drive_simule.deposer_template(
                "Modèle PVF",
                racine=RACINE_DRIVE,
                mime_type=MIME_DOCUMENT,
                structure=structure or _template_pvf(),
            ),
        )
        rattacher_balise(db, type_document, "numero", "etude.numero")
        return type_document

    return _type


@pytest.fixture
def elements(monkeypatch: pytest.MonkeyPatch):
    """Pose les éléments des listes que la génération composera."""

    def _poser(listes: dict[str, list[dict[str, str]]]) -> FauxElements:
        faux = FauxElements(listes)
        monkeypatch.setattr(Resolution, "fournisseur", lambda _resolution: faux)
        return faux

    return _poser


def _livrables(nombre: int) -> list[dict[str, str]]:
    return [{"nom": f"Livrable {rang}", "format": "PDF"} for rang in range(1, nombre + 1)]


def _copie(drive_simule) -> str:
    copies = [f for f in drive_simule.fichiers if f["name"] == NOM_COPIE]
    assert copies, "aucune copie du template : l'échec est survenu avant la copie"
    return str(copies[-1]["id"])


def _lectures_structurees(drive_simule) -> list[dict[str, Any]]:
    return [
        kw
        for nom, kw in drive_simule.appels
        if nom == "get.documentId" and kw.get("fields") and lecture_de_contenu(kw)
    ]


def _lectures(drive_simule) -> list[tuple[str, bool]]:
    """Chaque `documents.get` : le fichier lu, et s'il l'a été sous un masque (structuré)."""
    return [
        (kw["documentId"], bool(kw.get("fields")))
        for nom, kw in drive_simule.appels
        if nom == "get.documentId" and lecture_de_contenu(kw)
    ]


def test_gen10_un_pvf_a_trois_livrables_se_compose_puis_se_remplit(
    client, entetes_manage, etude, type_pvf, elements, drive_simule, docs_slides_simule
):
    type_document = type_pvf()
    elements({"livrables": _livrables(3)})

    reponse = _generer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 201, reponse.text
    texte = docs_slides_simule.texte(reponse.json()["drive_file_id"])
    assert texte.split("\n") == [
        "Procès-verbal de fin de l'étude 0421",
        "Clause propre à l'étude 0421.",
        "Livrables validés :",
        "Livrable",
        "Pièce de validation",
        "Livrable 1",
        "PDF — étude 0421",
        "Livrable 2",
        "PDF — étude 0421",
        "Livrable 3",
        "PDF — étude 0421",
        "Fait à Villeurbanne.",
    ]
    structure = drive_simule.structures[reponse.json()["drive_file_id"]]
    lignes = structure["tabs"][0]["documentTab"]["body"]["content"][4]["table"]["tableRows"]
    assert [bool(ligne["tableRowStyle"].get("tableHeader")) for ligne in lignes] == [
        True,
        False,
        False,
        False,
    ]
    # Le template est lu une fois avant la copie, entier — texte et structure d'un même `get` —,
    # la copie une fois, structurée, avant de composer ; aucun bloc retiré, aucune relecture.
    assert _lectures(drive_simule) == [
        (type_document.template_drive_file_id, False),
        (reponse.json()["drive_file_id"], True),
    ]
    # Le template reste intact.
    assert "{{livrable.nom}}" in drive_simule.textes[type_document.template_drive_file_id]


def test_gen14_une_liste_facultative_vide_retire_son_bloc_et_la_generation_aboutit(
    client, entetes_manage, etude, type_pvf, elements, docs_slides_simule
):
    elements({"livrables": []})

    reponse = _generer(client, entetes_manage, etude, type_pvf())

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]).split("\n") == [
        "Procès-verbal de fin de l'étude 0421",
        "Clause propre à l'étude 0421.",
        "Fait à Villeurbanne.",
    ]


def test_gen04_une_liste_obligatoire_vide_refuse_avant_toute_copie(
    client, entetes_manage, etude, type_pvf, elements, drive_simule, db: Session
):
    """Le tableau n'est encadré par aucun bloc : sa liste vide refuse (GEN-04). La composition
    est rejouée à blanc sur le template avant la copie : l'aperçu l'annonce, la génération la
    refuse sans créer de fichier."""
    structure = document(
        paragraphe("PVF {{numero}}"),
        tableau_docs([["Livrable"], ["{{livrable.nom}}"]], entete=1),
        paragraphe("Fin"),
    )
    elements({"livrables": []})
    type_document = type_pvf(structure)

    apercu = _simuler(client, entetes_manage, etude, type_document).json()
    corps = _erreur(_generer(client, entetes_manage, etude, type_document), 409)

    assert apercu["generation_possible"] is False
    assert [d["cle"] for d in apercu["donnees_manquantes"]] == ["livrables"]
    assert corps["details"]["raison"] == "donnees_manquantes"
    assert [d["cle"] for d in corps["details"]["donnees_manquantes"]] == ["livrables"]
    assert drive_simule.parametres("copy") == []
    assert db.query(Document).count() == 0


def test_gen09_une_condition_inconnue_refuse_avant_toute_copie(
    client, entetes_manage, etude, type_pvf, elements, drive_simule, db: Session
):
    elements({"livrables": _livrables(1)})

    corps = _erreur(
        _generer(
            client, entetes_manage, etude, type_pvf(_template_pvf(condition="livrables plein"))
        ),
        409,
    )

    assert corps["details"]["raison"] == "template_mal_forme"
    assert [c["code"] for c in corps["details"]["constats"]] == ["condition_inconnue"]
    assert drive_simule.parametres("copy") == []
    assert db.query(Document).count() == 0


@pytest.mark.parametrize("avec_rendus", [False, True])
def test_sig_les_directives_de_signature_restent_dans_le_document_genere(
    client, entetes_manage, etude, type_pvf, elements, docs_slides_simule, avec_rendus
):
    """Les directives de signature ne sont ni des balises à remplacer ni des rendus : la
    génération aboutit — aucun `balise_non_remplacee` —, et la copie les garde, ancres du PDF
    envoyé en signature. Sans autre marqueur comme à côté d'un bloc et d'un tableau."""
    elements({"livrables": _livrables(1)})
    signatures = [
        paragraphe("Pour ETIC : {{#signature president}}"),
        tableau_docs([["Le client", "{{#signature recipient}}"]]),
    ]
    debut = _corps(_template_pvf()) if avec_rendus else [paragraphe("PVF {{numero}}")]

    reponse = _generer(client, entetes_manage, etude, type_pvf(document(*debut, *signatures)))

    assert reponse.status_code == 201, reponse.text
    texte = docs_slides_simule.texte(reponse.json()["drive_file_id"])
    assert "Pour ETIC : {{#signature president}}" in texte
    assert "{{#signature recipient}}" in texte
    assert "0421" in texte


def _corps(structure: dict) -> list[dict]:
    """Les éléments du corps d'un document fabriqué, sans le saut de section initial."""
    return structure["tabs"][0]["documentTab"]["body"]["content"][1:]


def _ecrire_livrables(client, entetes, etude, livrables: list[dict[str, str]]) -> None:
    """Écrit les livrables de l'étude par la route d'édition du JSON (MET-17), comme l'admin :
    la génération les relit après sa resynchronisation, qui garde les blocs du phasage."""
    _ecrire_json(client, entetes, etude, {"livrables": livrables})


def _ecrire_json(client, entetes, etude, payload: dict[str, Any]) -> None:
    lu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes)
    reponse = client.put(
        f"/api/v1/etudes/{etude.id}/json",
        json={
            "payload": payload,
            "confirmation": True,
            "updated_at_lu": lu.json()["updated_at"] if lu.status_code == 200 else None,
        },
        headers=entetes,
    )
    assert reponse.status_code == 200, reponse.text


def test_gen10_un_pvf_se_compose_avec_les_livrables_reels_de_l_etude(
    client, entetes_manage, etude, type_pvf, drive_simule, docs_slides_simule, db: Session
):
    """De bout en bout, sans substitut : les livrables du JSON de l'étude, résolus par la
    résolution structurée dans le format de leur source, composent le tableau ; le bloc
    `{{#if livrables not empty}}` est gardé, le document référencé."""
    _ecrire_livrables(
        client,
        entetes_manage,
        etude,
        [
            {"nom": "Maquettes", "format": "Figma"},
            {"nom": "Rapport final", "format": "PDF"},
        ],
    )
    type_document = type_pvf()

    reponse = _generer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert docs_slides_simule.texte(corps["drive_file_id"]).split("\n") == [
        "Procès-verbal de fin de l'étude 0421",
        "Clause propre à l'étude 0421.",
        "Livrables validés :",
        "Livrable",
        "Pièce de validation",
        "Maquettes",
        "Figma — étude 0421",
        "Rapport final",
        "PDF — étude 0421",
        "Fait à Villeurbanne.",
    ]
    (document_genere,) = db.query(Document).all()
    assert document_genere.id == corps["id"]
    assert document_genere.drive_file_id == corps["drive_file_id"] == _copie(drive_simule)
    assert document_genere.type_document_id == type_document.id
    assert _a_la_corbeille(drive_simule, corps["drive_file_id"]) is False


def test_gen04_un_livrable_reel_sans_valeur_requise_refuse_avant_toute_copie(
    client, entetes_manage, etude, type_pvf, drive_simule, db: Session
):
    """L'utilisation du second livrable manque : la donnée manquante est celle de la
    résolution, au rang de l'élément. L'aperçu la lit comme la composition la lirait, et la
    génération refuse sans qu'aucun fichier soit créé (GEN-04 : « aucun fichier créé »)."""
    _ecrire_livrables(
        client,
        entetes_manage,
        etude,
        [{"nom": "Maquettes", "utilisation": "Recette"}, {"nom": "Code"}],
    )
    type_document = type_pvf(
        document(
            paragraphe("PVF {{numero}}"),
            tableau_docs(
                [["Livrable", "Usage"], ["{{livrable.nom}}", "{{livrable.utilisation}}"]], entete=1
            ),
        )
    )

    apercu = _simuler(client, entetes_manage, etude, type_document).json()
    corps = _erreur(_generer(client, entetes_manage, etude, type_document), 409)

    assert apercu["generation_possible"] is False
    assert [d["cle"] for d in apercu["donnees_manquantes"]] == ["livrable.utilisation"]
    assert corps["details"]["raison"] == "donnees_manquantes"
    (manquante,) = corps["details"]["donnees_manquantes"]
    assert manquante["cle"] == "livrable.utilisation"
    assert "« Code »" in manquante["message"]
    assert drive_simule.parametres("copy") == []
    assert db.query(Document).count() == 0


def test_gen04_un_champ_absent_de_plusieurs_livrables_fait_une_seule_entree(
    client, entetes_manage, etude, type_pvf
):
    """L'aperçu nomme d'un coup tous les livrables concernés, champ par champ, et dit ce que le
    champ attend ; le refus porte la même liste, et compte ses entrées."""
    _ecrire_livrables(
        client,
        entetes_manage,
        etude,
        [{"nom": "Code"}, {"nom": "Maquettes", "utilisation": "Recette"}, {"nom": "Site"}],
    )
    type_document = type_pvf(
        document(
            paragraphe("PVF {{numero}}"),
            tableau_docs(
                [
                    ["Livrable", "Usage", "Ressources"],
                    ["{{livrable.nom}}", "{{livrable.utilisation}}", "{{livrable.ressources}}"],
                ],
                entete=1,
            ),
        )
    )

    apercu = _simuler(client, entetes_manage, etude, type_document).json()
    corps = _erreur(_generer(client, entetes_manage, etude, type_document), 409)

    ressources, utilisation = sorted(apercu["donnees_manquantes"], key=lambda d: d["libelle"])
    assert utilisation["libelle"] == "Livrable - utilisation"
    assert utilisation["message"] == (
        "Ce à quoi le livrable servira au client, par exemple « former ses équipes ». "
        "Manque pour : « Code », « Site ». Renseignez cette donnée dans la fenêtre de "
        "génération ou dans l'onglet « Contenu » de la carte d'étude, ou appliquez une analyse "
        "qui la renseigne."
    )
    assert ressources["libelle"] == "Livrable - ressources"
    assert "« Code », « Maquettes », « Site »" in ressources["message"]
    assert corps["details"]["donnees_manquantes"] == apercu["donnees_manquantes"]
    assert "2 donnée(s)" in corps["message"]


def test_gen04_un_livrable_sans_format_ne_bloque_pas_la_generation(
    client, entetes_manage, etude, type_pvf, docs_slides_simule
):
    """Le format est facultatif : absent, sa case s'imprime vide."""
    _ecrire_livrables(
        client, entetes_manage, etude, [{"nom": "Maquettes", "format": "Figma"}, {"nom": "Code"}]
    )
    type_document = type_pvf()

    apercu = _simuler(client, entetes_manage, etude, type_document).json()
    reponse = _generer(client, entetes_manage, etude, type_document)

    assert apercu["generation_possible"] is True
    assert apercu["donnees_manquantes"] == []
    assert reponse.status_code == 201, reponse.text
    texte = docs_slides_simule.texte(reponse.json()["drive_file_id"]).split("\n")
    assert texte[texte.index("Code") + 1] == " — étude 0421"


def test_gen14_la_donnee_d_une_condition_dans_un_bloc_retire_n_est_pas_exigee(
    client, entetes_manage, etude, type_pvf, drive_simule, docs_slides_simule, db: Session
):
    """Le SIRET et la forme juridique d'un client particulier, sous le bloc réservé aux
    entreprises : ni l'un ni l'autre n'est demandé, la condition imbriquée n'est pas lue
    (GEN-14, §15.24)."""
    structure = document(
        paragraphe("PVF {{numero}}"),
        paragraphe("{{#if numero is 9999}}"),
        paragraphe("SIRET {{siret}}"),
        paragraphe("{{#if forme is SAS}}"),
        paragraphe("Société par actions simplifiée."),
        paragraphe("{{/if}}"),
        paragraphe("{{/if}}"),
        paragraphe("Fin"),
    )
    type_document = type_pvf(structure)
    # Deux sources que le catalogue ne connaît pas : sans valeur, toujours.
    rattacher_balise(db, type_document, "siret", "ancien.siret")
    rattacher_balise(db, type_document, "forme", "ancien.forme")

    apercu = _simuler(client, entetes_manage, etude, type_document).json()
    reponse = _generer(client, entetes_manage, etude, type_document)

    assert apercu["generation_possible"] is True, apercu["donnees_manquantes"]
    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]).split("\n") == [
        "PVF 0421",
        "Fin",
    ]


# --- GEN-21 — génération forcée d'un document composé ------------------------------------


def test_gen21_l_apercu_liste_d_un_coup_les_balises_et_les_elements_manquants(
    client, entetes_manage, etude, type_pvf, drive_simule, docs_slides_simule, db: Session
):
    """Une balise ordinaire sans valeur **et** un livrable sans utilisation : l'aperçu les
    annonce ensemble — la liste d'une génération forcée —, et la génération forcée laisse
    chacune en clair, la balise d'élément à la place de la valeur dans sa ligne."""
    _ecrire_livrables(
        client,
        entetes_manage,
        etude,
        [{"nom": "Maquettes", "utilisation": "Recette"}, {"nom": "Code"}],
    )
    structure = document(
        paragraphe("Client {{oubliee}}"),
        tableau_docs(
            [
                ["Livrable", "Pièce"],
                ["{{livrable.nom}}", "{{livrable.utilisation}} — étude {{numero}}"],
            ],
            entete=1,
        ),
    )
    type_document = type_pvf(structure)

    apercu = _simuler(client, entetes_manage, etude, type_document).json()
    reponse = _generer(client, entetes_manage, etude, type_document, forcer=True)

    manquantes = ["oubliee", "livrable.utilisation"]
    assert [d["cle"] for d in apercu["donnees_manquantes"]] == manquantes
    assert apercu["generation_forcable"] is True
    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert [d["cle"] for d in corps["balises_non_remplacees"]] == manquantes
    texte = docs_slides_simule.texte(corps["drive_file_id"]).split("\n")
    assert "Client {{oubliee}}" in texte
    assert texte[texte.index("Code") + 1] == "{{livrable.utilisation}} — étude 0421"


def test_gen21_une_liste_obligatoire_vide_laisse_sa_ligne_modele(
    client, entetes_manage, etude, type_pvf, drive_simule, docs_slides_simule, db: Session
):
    structure = document(
        paragraphe("PVF {{numero}}"),
        tableau_docs([["Livrable"], ["{{livrable.nom}}"]], entete=1),
        paragraphe("Fin"),
    )
    _ecrire_livrables(client, entetes_manage, etude, [])
    type_document = type_pvf(structure)

    reponse = _generer(client, entetes_manage, etude, type_document, forcer=True)

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert [d["cle"] for d in corps["balises_non_remplacees"]] == ["livrables"]
    assert docs_slides_simule.texte(corps["drive_file_id"]).split("\n") == [
        "PVF 0421",
        "Livrable",
        "{{livrable.nom}}",
        "Fin",
    ]


def test_gen21_une_condition_indecidable_garde_son_bloc(
    client, entetes_manage, etude, type_pvf, drive_simule, docs_slides_simule, db: Session
):
    structure = document(
        paragraphe("PVF {{numero}}"),
        paragraphe("{{#if forme is SAS}}"),
        paragraphe("Société par actions simplifiée."),
        paragraphe("{{/if}}"),
        paragraphe("Fin"),
    )
    type_document = type_pvf(structure)
    rattacher_balise(db, type_document, "forme", "ancien.forme")

    apercu = _simuler(client, entetes_manage, etude, type_document).json()
    reponse = _generer(client, entetes_manage, etude, type_document, forcer=True)

    assert apercu["generation_forcable"] is True, apercu
    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert "forme" in [d["cle"] for d in corps["balises_non_remplacees"]]
    assert docs_slides_simule.texte(corps["drive_file_id"]).split("\n") == [
        "PVF 0421",
        "Société par actions simplifiée.",
        "Fin",
    ]


def test_s2_une_valeur_qui_porte_une_balise_n_est_ni_reecrite_ni_laissee_en_balise(
    client, entetes_manage, etude, type_pvf, docs_slides_simule
):
    """Un livrable nommé `Rapport {{numero}}` : le remplacement des balises ne réécrit pas le
    texte inséré, et ce texte n'est plus une balise — ses accolades sont neutralisées."""
    _ecrire_livrables(
        client,
        entetes_manage,
        etude,
        [{"nom": "Rapport {{numero}}", "format": "PDF {{inconnue}}"}],
    )

    reponse = _generer(client, entetes_manage, etude, type_pvf())

    assert reponse.status_code == 201, reponse.text
    lignes = docs_slides_simule.texte(reponse.json()["drive_file_id"]).split("\n")
    assert "Rapport 0421" not in lignes
    assert all("{{" not in ligne for ligne in lignes)
    assert neutraliser_balises("Rapport {{numero}}") in lignes


def test_gen16_le_budget_d_une_ce_imprime_offert_sur_la_phase_offerte(
    client, entetes_manage, etude, type_reference, drive_simule, docs_slides_simule
):
    """De bout en bout, phases réelles : la phase offerte porte « OFFERT », l'optionnelle son
    prix. La phase facturée fait les 1 600 € de la transaction (MET-10)."""
    _ecrire_json(
        client,
        entetes_manage,
        etude,
        {
            "phases": [
                {"numero": 1, "titre": "Réalisation", "nb_jeh": 4, "prix_jeh": 400.0},
                {
                    "numero": 2,
                    "titre": "Formation",
                    "nb_jeh": 2,
                    "prix_jeh": 400.0,
                    "offerte": True,
                },
                {
                    "numero": 3,
                    "titre": "Maintenance",
                    "nb_jeh": 1,
                    "prix_jeh": 300.0,
                    "optionnelle": True,
                },
            ]
        },
    )
    type_document = type_reference(
        "CE",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle CE",
            racine=RACINE_DRIVE,
            mime_type=MIME_DOCUMENT,
            structure=document(
                paragraphe("Budget"),
                tableau_docs(
                    [["Phase", "Prix"], ["{{phase.titre}}", "{{phase.prix_phase}}"]], entete=1
                ),
            ),
        ),
    )

    reponse = _generer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]).split("\n") == [
        "Budget",
        "Phase",
        "Prix",
        "Réalisation",
        montant_document(1600.0),
        "Formation",
        "OFFERT",
        "Maintenance",
        montant_document(300.0),
    ]


def test_gen14_une_balise_ordinaire_du_seul_bloc_retire_ne_refuse_pas(
    client, entetes_manage, etude, type_pvf, docs_slides_simule, db: Session
):
    """Un bloc retiré emporte ses balises ordinaires : qu'aucune occurrence n'en reste n'est
    pas une balise coupée par la mise en forme, et la génération aboutit (GEN-14)."""
    structure = document(
        paragraphe("PVF {{numero}}"),
        paragraphe("{{#if livrables not empty}}"),
        paragraphe("Livrables de l'étude {{numero_bloc}} :"),
        tableau_docs([["Livrable"], ["{{livrable.nom}}"]], entete=1),
        paragraphe("{{/if}}"),
        paragraphe("Fin"),
    )
    type_document = type_pvf(structure)
    rattacher_balise(db, type_document, "numero_bloc", "etude.numero")

    reponse = _generer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]).split("\n") == [
        "PVF 0421",
        "Fin",
    ]


def test_nfr06_un_echec_a_mi_composition_met_la_copie_a_la_corbeille(
    client,
    entetes_manage,
    etude,
    type_pvf,
    elements,
    drive_simule,
    docs_slides_simule,
    db: Session,
):
    """La composition passe par plusieurs requêtes : le lot des rendus, puis celui des balises.
    Une panne du premier met la copie à la corbeille, et rien n'est référencé (GEN-09, NFR-06).
    Celle du second est compensée par le même `try` (`ecriture.generer`), quelle que soit
    l'étape : `test_generation.py::test_nfr06_un_echec_du_remplissage_des_balises_…`."""
    type_document = type_pvf()
    elements({"livrables": _livrables(2)})
    documents_reels = docs_slides_simule.documents
    lots: list[int] = []

    class _DocumentsEnPanne:
        def __getattr__(self, nom: str) -> Any:
            return getattr(documents_reels(), nom)

        def batchUpdate(self, **kw: Any):  # noqa: N802 - nom imposé par l'API Google
            lots.append(1)
            if len(lots) == 1:
                drive_simule.appels.append(("batchUpdate.documentId", kw))
                return requete_en_panne(drive_simule, 500)
            return documents_reels().batchUpdate(**kw)

    docs_slides_simule.documents = _DocumentsEnPanne  # type: ignore[method-assign]
    try:
        reponse = _generer(client, entetes_manage, etude, type_document)
    finally:
        docs_slides_simule.documents = documents_reels  # type: ignore[method-assign]

    _erreur(reponse, 502)
    assert len(lots) == 1
    assert _a_la_corbeille(drive_simule, _copie(drive_simule)) is True
    assert db.query(Document).count() == 0


def test_gen10_la_copie_est_toujours_relue_meme_quand_le_template_est_en_cache(
    client, entetes_manage, etude, type_pvf, elements, drive_simule
):
    """Deux générations : le template n'est lu entier qu'une fois — son analyse est en cache —,
    mais chaque copie l'est avant sa composition, structurée : jamais de cache sur une copie."""
    type_document = type_pvf()
    template = type_document.template_drive_file_id
    elements({"livrables": _livrables(2)})

    premiere = _generer(client, entetes_manage, etude, type_document)
    assert premiere.status_code == 201, premiere.text
    seconde = _generer(client, entetes_manage, etude, type_document)

    assert seconde.status_code == 201, seconde.text
    copies = [premiere.json()["drive_file_id"], seconde.json()["drive_file_id"]]
    assert _lectures(drive_simule) == [(template, False), (copies[0], True), (copies[1], True)]


def test_gen09_un_template_sans_rendu_suit_le_chemin_de_toujours(
    client, entetes_manage, etude, type_pvf, drive_simule, docs_slides_simule
):
    """Ni lecture structurée, ni fournisseur d'éléments, ni lot de composition : un relevé du
    texte, une copie, un remplacement."""
    type_document = type_pvf(document(paragraphe("PVF de l'étude {{numero}}")))

    reponse = _generer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]) == "PVF de l'étude 0421"
    assert _lectures_structurees(drive_simule) == []
    assert len([nom for nom, _ in drive_simule.appels if nom.startswith("batchUpdate")]) == 1
