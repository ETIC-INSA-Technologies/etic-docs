"""Acompte et modalités de paiement d'une PC, CE ou BC — GEN-18 (cahier §5.7, §15.25).

Critère d'acceptation, mot pour mot : « CE à 13 000 € HT, acompte à 30 % → acompte de
3 900 € HT, "trois mille neuf cents euros", solde de 9 100 € HT ; acompte désactivé → solde de
13 000 € HT ; le choix est pré-rempli à la génération suivante. »

Trois étages, du plus pur au bout en bout :

- le calcul (`services/acompte.py`) et les balises du catalogue (`resolution_balises`), sur un
  contexte construit à la main ;
- la demande de l'aperçu, pré-remplie du dernier choix ou du défaut des Paramètres (ADM-04),
  et décidée par la nature du type (`core/natures.py`) ;
- l'enregistrement (`/generation/acompte`, `/carte/generation/acompte`) : écriture du bloc,
  journal, resynchronisation conservée, aperçu recalculé rendu — puis la génération qui imprime
  les montants.

La base de l'étude de bout en bout vaut 13 000 € HT, frais compris : 12 000 € de total signé sans
frais, 800 € de frais de gestion, 200 € d'éco-participation.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core import natures
from app.core.constants import (
    FORMAT_BALISE_MONTANT,
    FORMAT_BALISE_MONTANT_LETTRES,
    ORIGINE_DONNEE_ACOMPTE,
    ORIGINE_DONNEE_HUBSPOT,
)
from app.core.errors import AppError
from app.core.typographie import INSECABLE, montant_francais
from app.models import EtudeJson
from app.schemas.etude_json import valider_payload
from app.services import acompte, audit, resolution_balises
from tests import VARIABLES
from tests.aides import (
    erreur,
    evenements_audit,
    lectures_associations_contacts,
    lectures_etudes_json,
    lectures_transaction,
    rattacher_balise,
    requetes_sql,
)
from tests.reglages_generation import contexte_generation
from tests.test_resolution_balises import Balise, _payload, contexte

RACINE_DRIVE = VARIABLES["GOOGLE_SHARED_DRIVE_ID"]
SIMULATION = "/api/v1/generation/simulation"
ENREGISTREMENT = "/api/v1/generation/acompte"
GENERATION = "/api/v1/generation"
CHEMIN_CARTE_ACOMPTE = "/api/v1/carte/generation/acompte"


# --- Le calcul -----------------------------------------------------------------------------


def test_gen18_le_critere_d_acceptation_sur_13_000_euros() -> None:
    calcul = acompte.calculer(13000.0, actif=True, pourcentage=30)

    assert (calcul.acompte_ht, calcul.solde_ht) == (3900.0, 9100.0)
    # TTC indicatif, TVA à 20 % : le solde est le reste, acompte et solde font le total.
    assert (calcul.acompte_ttc, calcul.solde_ttc) == (4680.0, 10920.0)


def test_gen18_sans_acompte_le_solde_porte_le_total() -> None:
    calcul = acompte.calculer(13000.0, actif=False, pourcentage=30)

    assert (calcul.acompte_ht, calcul.solde_ht, calcul.solde_ttc) == (0.0, 13000.0, 15600.0)


def test_gen18_l_arrondi_laisse_le_reste_au_solde() -> None:
    """Un tiers de 100,00 € : l'acompte est arrondi au centime, le solde en est le reste."""
    calcul = acompte.calculer(100.0, actif=True, pourcentage=100 / 3)

    assert calcul.acompte_ht == 33.33
    assert calcul.solde_ht == 66.67
    assert calcul.acompte_ttc + calcul.solde_ttc == pytest.approx(120.0)


@pytest.mark.parametrize(
    ("total", "pourcentage", "acompte_ht", "solde_ht"),
    [(2468.25, 50, 1234.13, 1234.12), (1000.50, 25, 250.13, 750.37)],
)
def test_gen18_un_demi_centime_s_arrondit_vers_le_haut(
    total: float, pourcentage: float, acompte_ht: float, solde_ht: float
) -> None:
    """Comme tous les montants imprimés (`typographie.nombre_francais`) : demi vers le haut, et
    non au pair — 1 234,125 € donne 1 234,13 €."""
    calcul = acompte.calculer(total, actif=True, pourcentage=pourcentage)
    assert (calcul.acompte_ht, calcul.solde_ht) == (acompte_ht, solde_ht)
    assert calcul.acompte_ht + calcul.solde_ht == pytest.approx(total)


def test_gen18_la_base_est_le_prix_des_phases_frais_compris() -> None:
    """§15.39 : avec des phases, c'est leur prix que le budget additionne, et le total HT en est
    la somme frais compris — le total signé ne sert qu'avant le phasage."""
    modele = valider_payload(_payload())

    # 4 000 € de phases, 200 € de frais de gestion, 5 € d'éco-participation.
    assert acompte.total_ht(modele) == 4205.0


def test_gen18_avant_le_phasage_la_base_est_le_total_signe() -> None:
    modele = valider_payload(_payload(phases=[], livrables=[], elements_client=[]))

    # 1 800 € de total signé sans frais, 200 € de frais de gestion, 5 € d'éco-participation.
    assert acompte.total_ht(modele) == 2005.0


def test_gen18_sans_total_signe_la_base_part_du_prix_des_phases() -> None:
    transaction = {"montant_frais_gestion": 200.0, "montant_eco_participation": 0.0}
    modele = valider_payload(_payload(transaction=transaction))

    # Deux phases de 4 et 6 JEH à 400 € ; un frais à 0 est un montant, pas une absence.
    assert acompte.total_ht(modele) == 4200.0


@pytest.mark.parametrize("actif", [True, False])
@pytest.mark.parametrize(
    ("pourcentage", "motif"),
    [
        (-1, "pourcentage_hors_plage"),
        (0, "pourcentage_hors_plage"),
        (1e-300, "pourcentage_hors_plage"),
        (0.5, "pourcentage_hors_plage"),
        (99.5, "pourcentage_hors_plage"),
        (100, "pourcentage_hors_plage"),
        (30.123, "pourcentage_au_centieme"),
    ],
)
def test_gen18_le_json_refuse_un_acompte_hors_plage_actif_ou_non(
    actif: bool, pourcentage: float, motif: str
) -> None:
    """La plage de la fenêtre tient aussi pour une édition du JSON, que l'acompte soit actif ou
    non (décision du 2026-10-21). Le bloc `acompte` et les entrées de la fenêtre (admin, carte)
    ont le même type, `PourcentageAcompte` : les bornes se balaient ici, la route n'en rejoue
    que deux."""
    with pytest.raises(AppError) as refus:
        valider_payload(_payload(acompte={"actif": actif, "pourcentage": pourcentage}))
    (erreur_json,) = refus.value.details["erreurs"]
    assert (erreur_json["champ"], erreur_json["type"]) == ("acompte.pourcentage", motif)
    assert erreur_json["message"] == "De 1 % à 99 %, au centième."


@pytest.mark.parametrize("actif", [True, False])
@pytest.mark.parametrize("pourcentage", [1, 99, 30.25])
def test_gen18_le_json_admet_un_acompte_dans_la_plage(actif: bool, pourcentage: float) -> None:
    modele = valider_payload(_payload(acompte={"actif": actif, "pourcentage": pourcentage}))
    assert modele.acompte is not None
    assert (modele.acompte.actif, modele.acompte.pourcentage) == (actif, pourcentage)


def test_gen18_un_total_signe_a_zero_rend_la_base_inconnue() -> None:
    """La base des frais et celle de l'acompte sont une seule règle (`prix_sans_frais`) : avant
    le phasage, un total signé à 0 est une valeur, et un prix nul rend la base de l'acompte
    inconnue."""
    transaction = {
        "montant_total_sans_frais": 0.0,
        "montant_frais_gestion": 200.0,
        "montant_eco_participation": 0.0,
    }
    modele = valider_payload(
        _payload(transaction=transaction, phases=[], livrables=[], elements_client=[])
    )

    assert acompte.prix_sans_frais(modele) == 0.0
    assert acompte.total_ht(modele) is None


def test_gen18_un_frais_inconnu_rend_la_base_inconnue() -> None:
    transaction = {"montant_total_sans_frais": 1800.0, "montant_frais_gestion": 200.0}
    modele = valider_payload(_payload(transaction=transaction))

    assert acompte.total_ht(modele) is None
    assert acompte.montants(modele, actif=True, pourcentage=30) is None


# --- Les balises ---------------------------------------------------------------------------


def _treize_mille(choix: dict[str, Any] | None) -> dict[str, object]:
    """Payload à 13 000 € HT frais compris, avant le phasage, avec le choix d'acompte donné."""
    return _payload(
        transaction={
            "montant_total_sans_frais": 12000.0,
            "montant_frais_gestion": 800.0,
            "montant_eco_participation": 200.0,
        },
        phases=[],
        livrables=[],
        elements_client=[],
        acompte=choix,
    )


def _resoudre(payload: dict[str, object], *balises: Balise) -> resolution_balises.Resolution:
    return resolution_balises.resoudre(
        contexte(payload=payload), balises, generation=contexte_generation()
    )


def test_gen18_les_balises_d_acompte_en_chiffres_et_en_lettres() -> None:
    resolution = _resoudre(
        _treize_mille({"actif": True, "pourcentage": 30}),
        Balise("a", "acompte.montant_ht", FORMAT_BALISE_MONTANT),
        Balise("a_lettres", "acompte.montant_ht", FORMAT_BALISE_MONTANT_LETTRES),
        Balise("a_ttc", "acompte.montant_ttc", FORMAT_BALISE_MONTANT),
        Balise("s", "solde.montant_ht", FORMAT_BALISE_MONTANT),
        Balise("s_ttc", "solde.montant_ttc", FORMAT_BALISE_MONTANT),
        Balise("p", "acompte.pourcentage"),
        Balise("sp", "solde.pourcentage"),
        Balise("n", "acompte.nombre_factures"),
    )

    assert resolution.manquantes == ()
    valeurs = resolution.valeurs
    assert valeurs["a"] == montant_francais(3900)
    assert valeurs["a_lettres"] == "trois mille neuf cents euros"
    assert valeurs["a_ttc"] == montant_francais(4680)
    assert valeurs["s"] == montant_francais(9100)
    assert valeurs["s_ttc"] == montant_francais(10920)
    assert valeurs["p"] == f"30{INSECABLE}%"
    # Modalités de paiement d'une PC (§15.25) : « 2 factures », « … HT - 70 % ».
    assert valeurs["sp"] == f"70{INSECABLE}%"
    assert valeurs["n"] == "2 factures"


def test_gen18_acompte_desactive_le_solde_porte_le_total() -> None:
    resolution = _resoudre(
        _treize_mille({"actif": False, "pourcentage": 30}),
        Balise("s", "solde.montant_ht", FORMAT_BALISE_MONTANT),
        Balise("a", "acompte.montant_ht", FORMAT_BALISE_MONTANT),
        Balise("p", "acompte.pourcentage"),
        Balise("sp", "solde.pourcentage"),
        Balise("n", "acompte.nombre_factures"),
    )

    assert resolution.valeurs == {
        "s": montant_francais(13000),
        "a": montant_francais(0),
        "p": f"0{INSECABLE}%",
        "sp": f"100{INSECABLE}%",
        "n": "1 facture",
    }


def test_gen18_le_pourcentage_du_solde_complete_celui_de_l_acompte() -> None:
    resolution = _resoudre(
        _treize_mille({"actif": True, "pourcentage": 12.5}), Balise("sp", "solde.pourcentage")
    )

    assert resolution.valeurs == {"sp": f"87,5{INSECABLE}%"}


@pytest.mark.parametrize(
    "balise",
    [
        Balise("a", "acompte.montant_ht", FORMAT_BALISE_MONTANT),
        Balise("sp", "solde.pourcentage"),
        Balise("n", "acompte.nombre_factures"),
    ],
)
def test_gen18_un_acompte_non_enregistre_est_une_donnee_manquante(balise) -> None:
    resolution = _resoudre(_treize_mille(None), balise)

    (manquante,) = resolution.manquantes
    assert manquante.origine == ORIGINE_DONNEE_ACOMPTE
    assert "fenêtre de génération" in manquante.message


def test_gen18_un_total_inconnu_renvoie_a_hubspot() -> None:
    payload = _payload(
        transaction={"montant_total_sans_frais": 1800.0}, acompte={"actif": True, "pourcentage": 30}
    )

    balise = Balise("s", "solde.montant_ht", FORMAT_BALISE_MONTANT)
    (manquante,) = _resoudre(payload, balise).manquantes
    assert manquante.origine == ORIGINE_DONNEE_HUBSPOT
    assert "total" in manquante.message


def test_gen18_le_catalogue_propose_les_montants_dans_les_deux_formats() -> None:
    for source in ("acompte.montant_ht", "acompte.montant_ttc", "solde.montant_ht"):
        assert resolution_balises.formats_admis(source) == (
            FORMAT_BALISE_MONTANT,
            FORMAT_BALISE_MONTANT_LETTRES,
        )
    assert resolution_balises.provenance("solde.montant_ttc") == "etude"


# --- La nature décide ----------------------------------------------------------------------


def test_gen18_seuls_la_pc_la_ce_le_bc_et_le_bc_rectificatif_demandent_l_acompte() -> None:
    """Le BC Rectificatif réécrit tout le BC, acompte compris (§15.27)."""
    assert {code for code in natures.CODES_NATURE if natures.demande_acompte(code)} == {
        "PC",
        "CE",
        "BC",
        "BCRE",
    }
    assert natures.demande_acompte(None) is False


# --- De bout en bout -----------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _sources(transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire) -> None:
    """Une transaction à 13 000 € HT frais compris."""
    transaction_hubspot(
        proprietes={
            "date_de_signature": "2026-09-01",
            "amount": "13000",
            "montant_total_sans_frais": "12000",
            "frais_de_gestion": "800",
            "eco_participation": "200",
        }
    )
    contacts_hubspot(())
    entreprise_hubspot("E-1", proprietes={"name": "Cliente SA"})
    officiers_annuaire()


@pytest.fixture
def etude(make_etude):
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


@pytest.fixture
def type_ce(db: Session, type_reference, drive_simule, docs_slides_simule):
    """Une CE dont le template imprime l'acompte et le solde."""
    type_document = type_reference(
        "CE",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle CE",
            racine=RACINE_DRIVE,
            texte="Acompte {{acompte}} ({{acompte_lettres}}), solde {{solde}}.",
        ),
    )
    rattacher_balise(db, type_document, "acompte", "acompte.montant_ht", FORMAT_BALISE_MONTANT)
    rattacher_balise(
        db,
        type_document,
        "acompte_lettres",
        "acompte.montant_ht",
        FORMAT_BALISE_MONTANT_LETTRES,
    )
    rattacher_balise(db, type_document, "solde", "solde.montant_ht", FORMAT_BALISE_MONTANT)
    return type_document


@pytest.fixture
def type_pc(db: Session, type_reference, drive_simule, docs_slides_simule):
    """Une proposition commerciale dont les modalités de paiement impriment l'acompte et le
    solde, avec leurs pourcentages (§15.25)."""
    type_document = type_reference(
        "PC",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle PC",
            racine=RACINE_DRIVE,
            texte=(
                "{{factures}} : acompte {{acompte}} HT - {{pct}}, "
                "solde {{solde}} HT - {{pct_solde}}."
            ),
        ),
    )
    rattacher_balise(db, type_document, "factures", "acompte.nombre_factures")
    rattacher_balise(db, type_document, "acompte", "acompte.montant_ht", FORMAT_BALISE_MONTANT)
    rattacher_balise(db, type_document, "pct", "acompte.pourcentage")
    rattacher_balise(db, type_document, "solde", "solde.montant_ht", FORMAT_BALISE_MONTANT)
    rattacher_balise(db, type_document, "pct_solde", "solde.pourcentage")
    return type_document


@pytest.fixture
def type_nda(db: Session, type_reference, drive_simule, docs_slides_simule):
    """Un accord de confidentialité : il ne demande pas d'acompte."""
    type_document = type_reference(
        "NDA",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle NDA", racine=RACINE_DRIVE, texte="Accord {{numero}}"
        ),
    )
    rattacher_balise(db, type_document, "numero", "etude.numero")
    return type_document


def _demande_acompte(apercu: dict[str, Any]) -> dict[str, Any]:
    (demande,) = [d for d in apercu["demandes"] if d["sorte"] == "acompte"]
    return demande


def _enregistrer(client, entetes, etude, type_document, **choix):
    corps = {"etude_id": etude.id, "type_document_id": type_document.id, **choix}
    return client.post(ENREGISTREMENT, headers=entetes, json=corps)


def test_gen18_la_ce_propose_le_defaut_tant_que_rien_n_est_enregistre(
    client, entetes_manage, etude, type_ce
):
    reponse = client.post(
        SIMULATION,
        headers=entetes_manage,
        json={"etude_id": etude.id, "type_document_id": type_ce.id},
    )

    assert reponse.status_code == 200, reponse.text
    apercu = reponse.json()
    assert _demande_acompte(apercu) == {
        "sorte": "acompte",
        "actif": True,
        "pourcentage": 30.0,
        "enregistre": False,
        "montants": {
            "total_ht": 13000.0,
            "acompte_ht": 3900.0,
            "solde_ht": 9100.0,
            "acompte_ttc": 4680.0,
            "solde_ttc": 10920.0,
        },
    }
    # Le choix n'est pas enregistré : le document ne l'imprimerait pas.
    assert apercu["generation_possible"] is False
    assert {m["origine"] for m in apercu["donnees_manquantes"]} == {ORIGINE_DONNEE_ACOMPTE}


def _simuler(client, entetes, etude, type_document) -> dict[str, Any]:
    reponse = client.post(
        SIMULATION,
        headers=entetes,
        json={"etude_id": etude.id, "type_document_id": type_document.id},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def test_gen18_un_nda_ne_demande_pas_d_acompte(client, entetes_manage, etude, type_nda):
    apercu = _simuler(client, entetes_manage, etude, type_nda)

    assert all(demande["sorte"] != "acompte" for demande in apercu["demandes"])


def test_gen18_la_pc_demande_l_acompte_sans_date_de_signature(
    client, entetes_manage, etude, type_pc, transaction_hubspot
):
    """La PC précède la signature (§15.25) : les montants ne dépendent pas de sa date."""
    transaction_hubspot(
        proprietes={
            "amount": "13000",
            "montant_total_sans_frais": "12000",
            "frais_de_gestion": "800",
            "eco_participation": "200",
        }
    )

    apercu = _simuler(client, entetes_manage, etude, type_pc)

    demande = _demande_acompte(apercu)
    assert (demande["actif"], demande["pourcentage"], demande["enregistre"]) == (True, 30.0, False)
    assert (demande["montants"]["acompte_ht"], demande["montants"]["solde_ht"]) == (
        3900.0,
        9100.0,
    )
    # Comme la CE : un choix non enregistré n'est pas imprimé.
    assert {m["origine"] for m in apercu["donnees_manquantes"]} == {ORIGINE_DONNEE_ACOMPTE}


@pytest.mark.parametrize(
    ("actif", "attendu"),
    [
        (
            True,
            f"2 factures : acompte {montant_francais(3900)} HT - 30{INSECABLE}%, "
            f"solde {montant_francais(9100)} HT - 70{INSECABLE}%.",
        ),
        (
            False,
            f"1 facture : acompte {montant_francais(0)} HT - 0{INSECABLE}%, "
            f"solde {montant_francais(13000)} HT - 100{INSECABLE}%.",
        ),
    ],
)
def test_gen18_la_pc_imprime_ses_modalites_de_paiement(
    client, entetes_manage, etude, type_pc, docs_slides_simule, db: Session, actif, attendu
):
    enregistrement = _enregistrer(
        client, entetes_manage, etude, type_pc, actif=actif, pourcentage=30
    )
    assert enregistrement.status_code == 200, enregistrement.text
    assert enregistrement.json()["generation_possible"] is True
    (entree,) = evenements_audit(db, action=audit.ACTION_ACOMPTE_CONFIRMATION)
    assert entree.details["type_code"] == "PC"

    reponse = client.post(
        GENERATION,
        headers=entetes_manage,
        json={"etude_id": etude.id, "type_document_id": type_pc.id},
    )

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]) == attendu


def test_gen18_l_acompte_de_la_pc_pre_remplit_la_ce(
    client, entetes_manage, etude, type_pc, type_ce
):
    """Un seul bloc `acompte` du JSON pour la PC, la CE et le BC (§15.25)."""
    _enregistrer(client, entetes_manage, etude, type_pc, actif=True, pourcentage=40)

    demande = _demande_acompte(_simuler(client, entetes_manage, etude, type_ce))

    assert (demande["actif"], demande["pourcentage"], demande["enregistre"]) == (True, 40.0, True)


def test_gen18_l_acompte_de_la_ce_pre_remplit_la_pc(
    client, entetes_manage, etude, type_pc, type_ce
):
    _enregistrer(client, entetes_manage, etude, type_ce, actif=False, pourcentage=20)

    demande = _demande_acompte(_simuler(client, entetes_manage, etude, type_pc))

    assert (demande["actif"], demande["pourcentage"], demande["enregistre"]) == (False, 20.0, True)


def test_gen18_enregistrer_ecrit_le_json_journalise_et_rend_l_apercu_recalcule(
    client, entetes_manage, etude, type_ce, db: Session
):
    reponse = _enregistrer(client, entetes_manage, etude, type_ce, actif=True, pourcentage=30)

    assert reponse.status_code == 200, reponse.text
    apercu = reponse.json()
    demande = _demande_acompte(apercu)
    assert (demande["actif"], demande["pourcentage"], demande["enregistre"]) == (True, 30.0, True)
    assert apercu["generation_possible"] is True
    assert apercu["donnees_manquantes"] == []

    db.expire_all()
    ligne = db.get(EtudeJson, etude.id)
    assert ligne is not None
    assert ligne.payload["acompte"] == {"actif": True, "pourcentage": 30.0}
    (entree,) = evenements_audit(db, action=audit.ACTION_ACOMPTE_CONFIRMATION)
    assert entree.details["type_code"] == "CE"
    assert (entree.details["actif"], entree.details["pourcentage"]) == (True, 30.0)


def test_gen18_l_enregistrement_ne_resynchronise_qu_une_fois(
    client, entetes_manage, etude, type_ce, respx_router
):
    """L'aperçu recalculé reprend la ligne écrite et le client HubSpot de la resynchronisation :
    une lecture de la transaction, une des contacts associés, deux lectures du JSON d'étude —
    celle de la resynchronisation, celle de l'écriture du bloc `acompte`."""
    with requetes_sql() as requetes:
        reponse = _enregistrer(client, entetes_manage, etude, type_ce, actif=True, pourcentage=30)

    assert reponse.status_code == 200, reponse.text
    assert lectures_transaction(respx_router, "DEAL-0421") == 1
    assert lectures_associations_contacts(respx_router, "DEAL-0421") == 1
    assert len(lectures_etudes_json(requetes)) == 2


def test_gen18_le_choix_survit_a_la_resynchronisation_et_pre_remplit_la_suivante(
    client, entetes_manage, etude, type_ce
):
    _enregistrer(client, entetes_manage, etude, type_ce, actif=False, pourcentage=25)

    # La simulation resynchronise (MET-10) : le bloc, propre à ETIC Docs, est conservé.
    apercu = client.post(
        SIMULATION,
        headers=entetes_manage,
        json={"etude_id": etude.id, "type_document_id": type_ce.id},
    ).json()

    demande = _demande_acompte(apercu)
    assert (demande["actif"], demande["pourcentage"], demande["enregistre"]) == (False, 25.0, True)
    assert demande["montants"]["solde_ht"] == 13000.0


def test_gen18_la_generation_imprime_les_montants(
    client, entetes_manage, etude, type_ce, docs_slides_simule
):
    _enregistrer(client, entetes_manage, etude, type_ce, actif=True, pourcentage=30)

    reponse = client.post(
        GENERATION,
        headers=entetes_manage,
        json={"etude_id": etude.id, "type_document_id": type_ce.id},
    )

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]) == (
        f"Acompte {montant_francais(3900)} (trois mille neuf cents euros), "
        f"solde {montant_francais(9100)}."
    )


def test_gen18_sans_acompte_enregistre_la_generation_est_refusee(
    client, entetes_manage, etude, type_ce
):
    reponse = client.post(
        GENERATION,
        headers=entetes_manage,
        json={"etude_id": etude.id, "type_document_id": type_ce.id},
    )

    assert reponse.status_code == 409, reponse.text
    manquantes = erreur(reponse)["details"]["donnees_manquantes"]
    assert {m["origine"] for m in manquantes} == {ORIGINE_DONNEE_ACOMPTE}


@pytest.mark.parametrize(
    ("actif", "pourcentage", "motif"),
    [(False, 0.5, "pourcentage_hors_plage"), (True, 30.123, "pourcentage_au_centieme")],
)
def test_gen18_un_pourcentage_hors_plage_est_refuse_actif_ou_non(
    client, entetes_manage, etude, type_ce, db: Session, actif, pourcentage, motif
):
    """Une seule plage, de 1 % à 99 % au centième, que l'acompte soit actif ou non (décision du
    2026-10-21) : sous 1 %, une CE « 2 factures » imprimerait un acompte à 0,00 €. Rien n'est
    écrit. Les bornes, actif ou non, se balaient sur le type partagé
    (`test_gen18_le_json_refuse_un_acompte_hors_plage_actif_ou_non`) ; ici, une raison de
    chaque sorte, pour le branchement de la route. Les bornes admises (1, 99, 30,25) le sont
    sur le type partagé, et un pourcentage admis s'enregistre par la route, actif ou non, dans
    les tests de pré-remplissage plus haut."""
    reponse = _enregistrer(
        client, entetes_manage, etude, type_ce, actif=actif, pourcentage=pourcentage
    )

    assert reponse.status_code == 422, reponse.text
    (refus,) = erreur(reponse)["details"]["errors"]
    assert (refus["loc"], refus["type"]) == (["body", "pourcentage"], motif)
    assert evenements_audit(db, action=audit.ACTION_ACOMPTE_CONFIRMATION) == []


def test_gen18_la_carte_refuse_un_acompte_actif_infime(
    requete_carte, liaison_carte, entetes_write, etude, type_ce
):
    reponse = requete_carte(
        CHEMIN_CARTE_ACOMPTE,
        corps={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "type_document_id": type_ce.id,
            "actif": True,
            "pourcentage": 1e-300,
        },
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == "pourcentage_hors_plage"


def test_gen18_un_read_n_enregistre_rien_depuis_la_carte(
    requete_carte, liaison_carte, entetes_read, etude, type_ce, db: Session
):
    reponse = requete_carte(
        CHEMIN_CARTE_ACOMPTE,
        corps={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "type_document_id": type_ce.id,
            "actif": True,
            "pourcentage": 40,
        },
        entetes_droits=entetes_read,
    )

    assert reponse.status_code == 403, reponse.text
    assert evenements_audit(db, action=audit.ACTION_ACOMPTE_CONFIRMATION) == []


def test_gen18_un_type_sans_acompte_est_refuse(client, entetes_manage, etude, type_nda, db):
    reponse = _enregistrer(client, entetes_manage, etude, type_nda, actif=True, pourcentage=30)

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == "acompte_non_attendu"
    assert evenements_audit(db, action=audit.ACTION_ACOMPTE_CONFIRMATION) == []
    # Le type est contrôlé avant HubSpot (`fenetre.enregistrer_fenetre`).
    assert evenements_audit(db, action=audit.ACTION_JSON_RESYNCHRONISATION) == []


def test_gen18_une_designation_que_le_type_n_attend_pas_est_refusee_avant_l_ecriture(
    client, entetes_manage, etude, type_ce, respx_router, db: Session
):
    """Une CE ne désigne ni livrable ni intervenant : le refus de l'aperçu est opposé **avant**
    la resynchronisation et l'écriture (`fenetre.enregistrer_fenetre`), pas après — rien n'est
    lu dans HubSpot, le bloc `acompte` n'est pas écrit. Livrable et intervenant passent par le
    même contrôle (`fenetre._verifier_cible`) : l'intervenant suffit à en éprouver la place ;
    `livrable_non_attendu` l'est par `test_documents_livrable.py`."""
    _enregistrer(client, entetes_manage, etude, type_ce, actif=True, pourcentage=30)
    lectures = lectures_transaction(respx_router, "DEAL-0421")

    reponse = _enregistrer(
        client, entetes_manage, etude, type_ce, actif=True, pourcentage=40, hubspot_contact_id="C-1"
    )

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == "intervenant_non_attendu"
    assert lectures_transaction(respx_router, "DEAL-0421") == lectures
    db.expire_all()
    assert db.get(EtudeJson, etude.id).payload["acompte"] == {"actif": True, "pourcentage": 30.0}
    assert len(evenements_audit(db, action=audit.ACTION_ACOMPTE_CONFIRMATION)) == 1


def test_gen18_un_read_n_enregistre_rien(client, entetes_read, etude, type_ce):
    reponse = _enregistrer(client, entetes_read, etude, type_ce, actif=True, pourcentage=30)

    assert reponse.status_code == 403, reponse.text


def test_gen18_la_carte_enregistre_et_recoit_l_apercu_recalcule(
    requete_carte, liaison_carte, entetes_write, etude, type_ce
):
    reponse = requete_carte(
        CHEMIN_CARTE_ACOMPTE,
        corps={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "type_document_id": type_ce.id,
            "actif": True,
            "pourcentage": 40,
        },
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    demande = _demande_acompte(reponse.json())
    assert (demande["pourcentage"], demande["enregistre"]) == (40.0, True)
    assert demande["montants"]["acompte_ht"] == 5200.0
