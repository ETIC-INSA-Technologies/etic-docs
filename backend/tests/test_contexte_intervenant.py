"""Contexte intervenant — GEN-07, MET-16, MET-18, NFR-05 (cahier §5.5, §5.4.5, §11.3).

Critère d'acceptation de GEN-07 : « un RM de test porte l'identité, les phases, les JEH et la
rétribution exacts de l'intervenant ; **aucune donnée personnelle n'est écrite en base** ».

La seconde moitié est vérifiée, pas promise : `test_met18_…` sème des valeurs reconnaissables
dans la réponse HubSpot, agrège le contexte, puis **balaie toutes les colonnes de toutes les
tables** et les journaux au niveau `DEBUG`. Une future écriture — une entrée d'audit trop
bavarde, un cache, un `logger.info` de confort — la ferait échouer, ce qu'aucune relecture de
schéma ne garantit dans le temps.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import FORMAT_BALISE_LISTE
from app.core.errors import CODE_VALIDATION_ERROR, AppError
from app.integrations.base import IntegrationError
from app.integrations.hubspot import (
    PROPRIETES_CONTACT,
    PROPRIETES_CONTACT_GENERATION,
    CorrespondanceHubSpot,
    HubSpotClient,
    installer_correspondance,
)
from app.models import Base, EtudeJson
from app.schemas.contexte import ContexteEtude
from app.schemas.etude import EtudeOut
from app.schemas.etude_json import SCHEMA_VERSION_COURANTE
from app.services import contexte_etude, etudes_json, resolution_balises
from tests import HOTE_HUBSPOT
from tests.conftest import CHEMIN_BATCH_CONTACTS
from tests.test_resolution_balises import Balise

INTERVENANT = "C-INT"

#: Valeurs **reconnaissables** : chacune est cherchée ensuite dans toute la base et dans les
#: journaux. Aucune n'est une donnée réelle, et aucune ne ressemble à une valeur de test
#: susceptible d'apparaître ailleurs par hasard.
TEMOINS: dict[str, str] = {
    "civilite_contact": "Mme.",
    "firstname": "Zephyrine",
    "lastname": "Quilloux",
    "email": "zephyrine.quilloux@temoin.test",
    "adresse": "17 impasse Temoin-Quilloux",
    "code_postal": "01190",
    "date_of_birth": "2004-03-07",
    "nationalite": "Temoinienne",
    "n__de_securite_social": "0987654321098",
}

#: Propriétés de contact **personnelles**, lues à la seule génération (MET-18, NFR-05).
PROPRIETES_PERSONNELLES = (
    "adresse",
    "code_postal",
    "date_of_birth",
    "nationalite",
    "n__de_securite_social",
)


def _payload() -> dict[str, Any]:
    """JSON d'étude portant l'intervenant, ses phases et son taux (§5.4.1)."""
    return {
        "schema_version": SCHEMA_VERSION_COURANTE,
        "etude": {
            "numero": "0421",
            "hubspot_deal_id": "DEAL-0421",
            "type_contrat": "CE",
            "titre": None,
        },
        "phases": [
            {
                "numero": 1,
                "titre": "Étude de l'existant",
                "nb_jeh": 4,
                "prix_jeh": 400.0,
                "date_debut": "2026-09-02",
                "date_fin": "2026-09-30",
                "intervenants": [{"hubspot_contact_id": INTERVENANT, "nb_jeh": 4}],
            },
            {
                "numero": 2,
                "titre": "Développement",
                "nb_jeh": 6,
                "prix_jeh": 400.0,
                "intervenants": [
                    {"hubspot_contact_id": INTERVENANT, "nb_jeh": 5},
                    {"hubspot_contact_id": "C-AUTRE", "nb_jeh": 1},
                ],
            },
            {"numero": 3, "titre": "Recette", "nb_jeh": 2, "prix_jeh": 400.0, "intervenants": []},
        ],
        "personnes": {
            "intervenants": [
                {"hubspot_contact_id": INTERVENANT, "taux_retribution": 0.55},
                {"hubspot_contact_id": "C-AUTRE"},
            ],
            "clients": [{"hubspot_contact_id": "C-1"}],
        },
        "sync": {"synchronise_le": "2026-08-14T10:00:00Z"},
    }


@pytest.fixture
def contexte(db: Session, make_etude) -> ContexteEtude:
    """Contexte d'étude (GEN-01) déjà agrégé, JSON compris — le point de départ de GEN-07."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    db.add(
        EtudeJson(
            etude_id=etude.id,
            payload=_payload(),
            schema_version=SCHEMA_VERSION_COURANTE,
            sync_at=datetime(2026, 8, 14, 10, 0, tzinfo=UTC),
        )
    )
    db.commit()
    return ContexteEtude(
        etude=EtudeOut.model_validate(etude),
        json_etude=etudes_json.sortie(etudes_json.obtenir(db, etude.id)),
        genere_le=datetime.now(UTC),
    )


@pytest.fixture
def contact_hubspot(respx_router: respx.MockRouter):
    """Lecture groupée d'un contact, avec les propriétés que la génération demande."""

    def _installer(
        proprietes: dict[str, str] | None = None, *, statut_http: int | None = None
    ) -> respx.Route:
        route = respx_router.route(method="POST", host=HOTE_HUBSPOT, path=CHEMIN_BATCH_CONTACTS)
        if statut_http is not None:
            return route.mock(return_value=httpx.Response(statut_http))
        valeurs = TEMOINS if proprietes is None else proprietes
        return route.mock(
            return_value=httpx.Response(
                200, json={"results": [{"id": INTERVENANT, "properties": valeurs}]}
            )
        )

    return _installer


def _phases(contexte: ContexteEtude, intervenant: Any) -> list[tuple[int, int]]:
    """Les phases de l'intervenant et ses JEH sur chacune, telles que la résolution les calcule
    depuis le JSON d'étude (liste `intervenant.phases`) — le contexte intervenant ne les porte
    pas."""
    resolution = resolution_balises.resoudre(
        contexte,
        [
            Balise("n", "intervenant.phases[].numero", FORMAT_BALISE_LISTE),
            Balise("j", "intervenant.phases[].jeh_intervenant", FORMAT_BALISE_LISTE),
        ],
        intervenant=intervenant,
    )
    if resolution.manquantes:
        return []
    numeros, jeh = resolution.valeurs["n"].split("\n"), resolution.valeurs["j"].split("\n")
    return [(int(n), int(j)) for n, j in zip(numeros, jeh, strict=True)]


def _agreger(contexte: ContexteEtude, *, contact_id: str = INTERVENANT):
    import asyncio

    modele = None if contexte.json_etude is None else contexte.json_etude.payload
    return asyncio.run(
        contexte_etude.agreger_intervenant(
            modele, hubspot_contact_id=contact_id, hubspot=HubSpotClient()
        )
    ).contexte


# --------------------------------------------------------------------------------------
# GEN-07 — ce que le contexte porte
# --------------------------------------------------------------------------------------


def test_gen07_le_contexte_porte_identite_phases_jeh_et_retribution(contexte, contact_hubspot):
    """Les trois provenances de GEN-07 dans un même objet : HubSpot, phasage, rétribution."""
    contact_hubspot()

    intervenant = _agreger(contexte)

    assert intervenant.hubspot_contact_id == INTERVENANT
    assert intervenant.civilite == "Mme."
    assert (intervenant.prenom, intervenant.nom) == ("Zephyrine", "Quilloux")
    assert intervenant.email == TEMOINS["email"]
    assert intervenant.adresse == TEMOINS["adresse"]
    assert intervenant.nationalite == "Temoinienne"
    assert intervenant.date_naissance == "2004-03-07"
    # Ses phases, et elles seules : la phase 3 ne le cite pas.
    assert _phases(contexte, intervenant) == [(1, 4), (2, 5)]
    # Son total de JEH, calculé par le JSON (MET-06), pas celui des phases.
    assert intervenant.nb_jeh == 9
    assert intervenant.taux_retribution == 0.55


def test_gen16_une_phase_optionnelle_n_entre_ni_dans_les_phases_ni_dans_les_jeh(
    contexte, contact_hubspot
):
    """Proposée sans être commandée, une phase optionnelle n'apparaît pas dans le RM : sa liste
    de phases et son total de JEH disent la même chose."""
    contact_hubspot()
    payload = contexte.json_etude.payload
    payload.phases[1].optionnelle = True
    payload = type(payload).model_validate(payload.model_dump())

    intervenant = asyncio.run(
        contexte_etude.agreger_intervenant(
            payload, hubspot_contact_id=INTERVENANT, hubspot=HubSpotClient()
        )
    ).contexte

    assert contexte.json_etude is not None
    modifie = contexte.model_copy(
        update={"json_etude": contexte.json_etude.model_copy(update={"payload": payload})}
    )
    phases = _phases(modifie, intervenant)
    assert [numero for numero, _ in phases] == [1]
    assert intervenant.nb_jeh == sum(jeh for _, jeh in phases)


def test_gen07_les_proprietes_du_portail_se_lisent_avec_l_identite_sans_s_y_meler(
    contexte, contact_hubspot
):
    """§15.15 : les propriétés que les balises désignent sur le contact de l'intervenant sont
    lues **dans la même lecture groupée** que son identité, sans rien demander de plus que les
    deux lectures séparées. Un nom du portail homonyme d'un nom canonique traduit — ici
    `adresse`, que la correspondance fait lire sous `adresse_perso` — ne se confond pas avec lui."""
    installer_correspondance(CorrespondanceHubSpot(proprietes_contact={"adresse": "adresse_perso"}))
    route = contact_hubspot(
        {**TEMOINS, "adresse_perso": "Adresse de l'identité", "adresse": "Propriété du portail"}
    )

    lu = asyncio.run(
        contexte_etude.agreger_intervenant(
            contexte.json_etude.payload,
            hubspot_contact_id=INTERVENANT,
            hubspot=HubSpotClient(),
            noms_portail=("adresse", "secteur_libre"),
        )
    )

    (appel,) = route.calls
    demandees = json.loads(appel.request.content)["properties"]
    assert sorted(demandees) == sorted(
        {"adresse_perso", "adresse", "secteur_libre"}
        | (set(PROPRIETES_CONTACT_GENERATION) - {"adresse"})
    )
    assert lu.contexte.adresse == "Adresse de l'identité"
    assert lu.portail == {"adresse": "Propriété du portail"}


def test_gen07_le_code_postal_et_le_numero_de_securite_sociale_gardent_leurs_zeros(
    contexte, contact_hubspot
):
    """Propriétés **numériques non formatées** du portail : `01190` n'est pas `1190`.

    Elles sont recopiées octet pour octet — les convertir en nombre perdrait le zéro de tête,
    et une convention porterait un code postal faux.
    """
    contact_hubspot()

    intervenant = _agreger(contexte)

    assert intervenant.code_postal == "01190"
    assert intervenant.numero_securite_sociale == "0987654321098"
    assert isinstance(intervenant.code_postal, str)


def test_gen07_une_propriete_hubspot_vide_vaut_absente(contexte, contact_hubspot):
    """HubSpot rend une propriété non renseignée en chaîne vide : la génération doit la voir
    comme manquante, pas comme renseignée (GEN-04)."""
    contact_hubspot({"firstname": "Zephyrine", "lastname": "", "adresse": "   "})

    intervenant = _agreger(contexte)

    assert intervenant.nom is None
    assert intervenant.adresse is None
    assert intervenant.civilite is None


def test_gen07_un_intervenant_sans_taux_ni_phase_est_servi_sans_rien_inventer(
    contexte, contact_hubspot
):
    contact_hubspot({"firstname": "Autre", "lastname": "Personne"})

    intervenant = _agreger(contexte, contact_id="C-AUTRE")

    assert intervenant.taux_retribution is None
    assert _phases(contexte, intervenant) == [(2, 1)]
    assert intervenant.nb_jeh == 1


def test_met16_un_contact_qui_n_est_pas_intervenant_de_l_etude_est_refuse(
    contexte, contact_hubspot
):
    """Générer un récapitulatif de mission pour qui n'intervient pas n'a pas de sens."""
    route = contact_hubspot()

    with pytest.raises(AppError) as leve:
        _agreger(contexte, contact_id="C-1")

    assert leve.value.code == CODE_VALIDATION_ERROR
    assert leve.value.details["errors"][0]["loc"] == ["body", "hubspot_contact_id"]
    # Le refus de l'import, sous le même code : un seul contrôle de MET-16.
    assert leve.value.details["errors"][0]["type"] == "intervenant_hors_etude"
    # Refusé **avant** toute lecture de données personnelles.
    assert not route.called


def test_gen07_une_etude_sans_fiche_de_suivi_est_refusee(contexte, contact_hubspot):
    route = contact_hubspot()
    sans_json = contexte.model_copy(update={"json_etude": None})

    with pytest.raises(AppError) as leve:
        _agreger(sans_json)

    assert leve.value.code == CODE_VALIDATION_ERROR
    assert leve.value.details["errors"][0]["type"] == "intervenant_hors_etude"
    assert not route.called


def test_nfr06_hubspot_indisponible_ne_produit_pas_un_contexte_a_trous(contexte, contact_hubspot):
    """Aucune dégradation partielle ici : un document intervenant sans identité ne se génère pas."""
    contact_hubspot(statut_http=503)

    with pytest.raises(IntegrationError):
        _agreger(contexte)


# --------------------------------------------------------------------------------------
# MET-18, NFR-05 — les données personnelles ne sont ni partagées ni persistées
# --------------------------------------------------------------------------------------


def test_met18_les_proprietes_personnelles_ne_sont_demandees_qu_a_la_generation(
    contexte, contact_hubspot
):
    """Deux tuples distincts : la resynchronisation et la carte ne lisent pas l'adresse.

    Un tuple commun les aurait servies à chaque ouverture de la carte, donc copiées hors du
    CRM sans qu'aucun document ne les demande.
    """
    for propriete in PROPRIETES_PERSONNELLES:
        assert propriete not in PROPRIETES_CONTACT
        assert propriete in PROPRIETES_CONTACT_GENERATION

    route = contact_hubspot()
    _agreger(contexte)

    demandees = route.calls.last.request.content.decode()
    for propriete in PROPRIETES_PERSONNELLES:
        assert propriete in demandees


def _valeurs_en_base(db: Session) -> str:
    """Tout ce que la base contient, toutes tables et toutes colonnes, en un seul texte."""
    morceaux: list[str] = []
    for table in Base.metadata.sorted_tables:
        for ligne in db.execute(select(table)).all():
            morceaux.extend(str(valeur) for valeur in ligne)
    return "\n".join(morceaux)


def test_met18_aucune_donnee_personnelle_n_est_persistee_ni_journalisee(
    db: Session, contexte, contact_hubspot, caplog
):
    """NFR-05 : ces données ne vivent que dans le document produit, sur le Drive.

    Le balayage porte sur **toutes** les tables — l'audit compris, dont les `details` sont du
    JSON libre : c'est là qu'une trace de confort finirait. Les journaux sont capturés au
    niveau le plus bavard, celui qu'un déploiement de mise au point active.
    """
    contact_hubspot()

    with caplog.at_level(logging.DEBUG):
        intervenant = _agreger(contexte)

    db.expire_all()
    contenu_base = _valeurs_en_base(db)
    journaux = caplog.text
    for propriete, temoin in TEMOINS.items():
        assert temoin not in contenu_base, f"{propriete} persistée en base"
        assert temoin not in journaux, f"{propriete} journalisée"

    # La donnée a bien été lue : le test ne passe pas parce que rien ne s'est produit.
    assert intervenant.numero_securite_sociale == TEMOINS["n__de_securite_social"]
    # Seul l'identifiant de contact est en base (MET-11).
    assert INTERVENANT in contenu_base


def test_met18_les_proprietes_du_portail_ne_sont_ni_persistees_ni_journalisees(
    db: Session, contexte, contact_hubspot, definitions_hubspot, caplog
):
    """§15.15 : une balise peut désigner n'importe quelle propriété du portail — une adresse,
    une date de naissance. Leurs valeurs suivent la règle de l'intervenant (NFR-05) : lues à
    la génération, elles ne vivent que dans le document produit. Même balayage, même niveau
    de journal ; une option de liste est lue avec son libellé, témoin lui aussi."""
    contact_hubspot()
    definitions_hubspot(
        "contacts",
        {"name": "civilite", "options": [{"value": "Madame", "label": "Madame Temoinette"}]},
    )
    requises = {"intervenant": {"adresse", "date_of_birth", "civilite"}}

    with caplog.at_level(logging.DEBUG):
        portail = asyncio.run(
            contexte_etude.proprietes_portail(
                contexte, requises, hubspot_contact_id=INTERVENANT, hubspot=HubSpotClient()
            )
        )

    db.expire_all()
    contenu_base = _valeurs_en_base(db)
    journaux = caplog.text
    temoins = [TEMOINS["adresse"], TEMOINS["date_of_birth"], "Madame Temoinette"]
    for temoin in temoins:
        assert temoin not in contenu_base, f"{temoin} persistée en base"
        assert temoin not in journaux, f"{temoin} journalisée"

    # La donnée a bien été lue : le test ne passe pas parce que rien ne s'est produit.
    assert portail.contacts[INTERVENANT]["adresse"] == TEMOINS["adresse"]
    assert portail.options["contacts"]["civilite"] == {"Madame": "Madame Temoinette"}


def test_met18_le_contexte_intervenant_n_est_expose_par_aucune_route(client, entetes_manage):
    """Aucun schéma de sortie de l'API ne porte ces champs : le contexte ne fuit pas par HTTP.

    Le contexte d'étude (GEN-01), lui, reste exposé — il ne contient aucune de ces données.
    """
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert "ContexteEtude" in schemas
    assert "ContexteIntervenant" not in schemas
