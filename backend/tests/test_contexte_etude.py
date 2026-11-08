"""Contexte d'étude agrégé — GEN-01, AUTH-07, MET-03, NFR-06.

Critère d'acceptation de GEN-01 : « pour une étude de test, le service retourne un contexte
complet et typé, couvert par des tests, prêt à être consommé par la génération ». Ces tests
appellent le service comme la génération, sources externes simulées au niveau réseau (`respx`) :
ce sont les vrais clients HubSpot et annuaire qui sont traversés, pas des doublures.

Le second axe est NFR-06 : une source indisponible dégrade le contexte, elle ne le fait pas
échouer — et surtout, elle n'est jamais remplacée par une valeur par défaut.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.integrations.annuaire import Officiers
from app.integrations.base import IntegrationError
from app.integrations.hubspot import HubSpotClient
from app.models import Etude
from app.schemas.contexte import ContexteEtude
from app.services import contexte_etude
from tests.aides import resynchronisation_de


def _dirigeant(
    membre_id: str, prenom: str, nom: str, genre: str, code: str, libelle: str, categorie: str
) -> dict[str, Any]:
    """Un siège tel que le sert `GET /directory/officers` avec les champs demandés (AUTH-07).

    Forme **exacte** du contrat d'ETIC Members (`ExtDirectoryMember`, `ExtPositionBrief`) :
    `id` UUID, et `position` **objet** `{code, name, category, is_board}` — jamais une chaîne.
    Les valeurs reprennent celles des tests d'ETIC Members (`test_ext_directory.py`).
    """
    return {
        "id": membre_id,
        "first_name": prenom,
        "last_name": nom,
        "display_name": f"{prenom} {nom}",
        "gender": genre,
        "position": {"code": code, "name": libelle, "category": categorie, "is_board": True},
    }


PRESIDENT = _dirigeant(
    "0c9d6c1e-2a55-4d0b-9d2f-6f1f3c1a0001",
    "Paul",
    "Prez",
    "male",
    "president",
    "Président",
    "president",
)
SECRETAIRE = _dirigeant(
    "0c9d6c1e-2a55-4d0b-9d2f-6f1f3c1a0002",
    "Sarah",
    "Sec",
    "female",
    "sg",
    "Secrétaire générale",
    "secretary_general",
)
TRESORIER = _dirigeant(
    "0c9d6c1e-2a55-4d0b-9d2f-6f1f3c1a0003",
    "Noa",
    "Petit",
    "female",
    "tresorier",
    "Trésorière",
    "treasurer",
)

#: Libellés d'association **bruts** tels que HubSpot les sert (§5.2) : les libellés affichés.
#: Rappel du piège : le nom interne `signataire` est celui du *client* (« Client.e »), et le
#: signataire des documents (« Signataire ») porte le nom interne `signataire_decideur`.
CONTACTS = (
    ("C-1", ("Client.e",), {"email": "client@exemple.fr"}),
    ("C-2", ("Intervenant.e",), {"firstname": "Camille"}),
    ("C-3", ("Signataire", "payeur"), {}),
    ("C-4", ("libelle_hors_perimetre",), {}),
)


def _contexte(db: Session, etude: Etude, *, etude_id: int | None = None) -> dict[str, Any]:
    """Le contexte tel que le service le rend à la génération, en JSON : la forme typée qu'on
    affirme, sources externes traversées par leurs vrais clients. Le client HubSpot est neuf :
    n'ayant pas lu la transaction pour la resynchronisation, il relit tout — c'est ce qui
    permet de simuler une panne de HubSpot (NFR-06)."""
    contexte = contexte_etude.agreger(
        db,
        etude_id=etude.id if etude_id is None else etude_id,
        hubspot=HubSpotClient(),
        resynchronisation=resynchronisation_de(db, etude),
    )
    return asyncio.run(contexte).model_dump(mode="json")


def _texte(corps: Any) -> str:
    """Réponse entière en texte — pour affirmer qu'une chaîne n'y apparaît **nulle part**."""
    return json.dumps(corps, ensure_ascii=False)


def test_gen01_contexte_complet_et_type(
    db: Session,
    make_etude,
    sources_externes,
    contacts_hubspot,
    entreprise_hubspot,
    officiers_annuaire,
):
    """Les cinq sources de GEN-01 sont présentes dans une même réponse typée."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    sources_externes()
    contacts_hubspot(CONTACTS)
    entreprise_hubspot("E-9", proprietes={"name": "Cliente SAS", "city": "Lyon"})
    officiers_annuaire(PRESIDENT, SECRETAIRE, TRESORIER)

    corps = _contexte(db, etude)
    assert corps["etude"]["numero"] == "0421"
    assert corps["transaction"]["dealname"] == "0421 - Transaction"
    assert corps["entreprise"]["nom"] == "Cliente SAS"
    president = corps["officiers"]["president"]
    assert president["prenom"] == "Paul"
    assert president["nom_affiche"] == "Paul Prez"
    assert president["genre"] == "male"
    assert president["poste"] == {
        "code": "president",
        "libelle": "Président",
        "categorie": "president",
        "membre_du_ca": True,
    }
    assert corps["officiers"]["tresorier"]["membre_id"] == TRESORIER["id"]
    assert corps["sources_indisponibles"] == []
    assert corps["genere_le"]


def test_met03_les_roles_sont_traduits_et_jamais_les_noms_internes(
    db: Session, make_etude, sources_externes, contacts_hubspot
):
    """§5.2 : « Client.e » est le **client**, « Signataire » le signataire des documents.

    Confondre les deux enverrait une convention au mauvais contact. Ce test est le garde-fou
    de bout en bout de cette traduction.
    """
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    sources_externes()
    contacts_hubspot(CONTACTS)

    corps = _contexte(db, etude)

    par_contact = {
        (contact["hubspot_contact_id"], contact["role_metier"]) for contact in corps["contacts"]
    }
    assert ("C-1", "client") in par_contact
    assert ("C-2", "intervenant") in par_contact
    # Un contact à deux libellés connus apparaît une fois par rôle.
    assert ("C-3", "signataire") in par_contact
    assert ("C-3", "payeur") in par_contact
    # Un libellé hors périmètre n'est ni traduit ni masqué.
    assert ("C-4", None) in par_contact
    # Aucun libellé HubSpot ne ressort dans le contrat.
    assert "Signataire" not in _texte(corps)


def test_auth07_un_siege_vacant_vaut_null_et_non_une_erreur(
    db: Session, make_etude, sources_externes, officiers_annuaire
):
    """AUTH-07 : un poste non pourvu est un état normal de l'annuaire."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    sources_externes()
    officiers_annuaire(PRESIDENT, None, TRESORIER)

    corps = _contexte(db, etude)

    assert corps["officiers"]["secretaire_general"] is None
    assert corps["sources_indisponibles"] == []


@pytest.mark.parametrize(
    ("source_en_panne", "attendu"),
    [("hubspot", "hubspot"), ("annuaire", "annuaire")],
)
def test_nfr06_une_source_indisponible_degrade_sans_faire_echouer(
    db: Session,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
    entreprise_hubspot,
    officiers_annuaire,
    source_en_panne: str,
    attendu: str,
):
    """NFR-06 : contexte partiel **explicitement marqué**, jamais d'échec en bloc.

    Et surtout : aucune valeur par défaut n'est inventée pour la source manquante — un nom de
    président par défaut finirait imprimé dans une convention signée.
    """
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(statut_http=503 if source_en_panne == "hubspot" else None)
    contacts_hubspot(CONTACTS, statut_http=503 if source_en_panne == "hubspot" else None)
    entreprise_hubspot()
    officiers_annuaire(PRESIDENT, statut_http=503 if source_en_panne == "annuaire" else None)

    corps = _contexte(db, etude)
    assert corps["sources_indisponibles"] == [attendu]
    if attendu == "hubspot":
        assert corps["transaction"] is None
        assert corps["contacts"] == []
    else:
        assert corps["officiers"]["president"] is None


def test_nfr06_les_deux_sources_en_panne_donnent_un_contexte_vide_mais_valide(
    db: Session,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
    entreprise_hubspot,
    officiers_annuaire,
):
    """Le contexte reste typé et lisible : c'est l'étude qui fait foi, pas les sources."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(statut_http=503)
    contacts_hubspot(statut_http=503)
    entreprise_hubspot()
    officiers_annuaire(statut_http=503)

    corps = _contexte(db, etude)

    assert sorted(corps["sources_indisponibles"]) == ["annuaire", "hubspot"]
    assert corps["etude"]["numero"] == "0421"


@pytest.mark.parametrize(
    "siege",
    [
        # L'ancienne hypothèse d'ETIC Docs : un poste en chaîne. Non conforme au contrat.
        pytest.param({**PRESIDENT, "position": "Président"}, id="poste_en_chaine"),
        pytest.param({**PRESIDENT, "position": {"code": "president"}}, id="poste_incomplet"),
        pytest.param("Paul Prez", id="siege_qui_n_est_pas_un_objet"),
    ],
)
def test_nfr06_une_reponse_d_annuaire_mal_formee_degrade_sans_500(
    db: Session, make_etude, sources_externes, officiers_annuaire, caplog, siege
):
    """C2 : une réponse d'annuaire hors contrat faisait répondre `500` au contexte entier.

    Elle est traitée comme une **indisponibilité** de l'annuaire (NFR-06) : contexte servi,
    officiers vides, source nommée dans `sources_indisponibles`, incident journalisé. Surtout
    pas un siège « vacant » inventé à partir d'une réponse illisible.
    """
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    sources_externes()
    officiers_annuaire(siege, SECRETAIRE, TRESORIER)

    with caplog.at_level(logging.WARNING, logger="app.services.contexte_etude"):
        corps = _contexte(db, etude)
    assert corps["sources_indisponibles"] == ["annuaire"]
    assert corps["officiers"] == {"president": None, "secretaire_general": None, "tresorier": None}
    assert corps["transaction"]["dealname"] == "0421 - Transaction"
    (journal,) = [r for r in caplog.records if "annuaire" in r.getMessage()]
    assert journal.service == "annuaire"
    assert journal.code == "invalid_response"


def test_gen01_le_json_d_etude_est_joint(
    client, entetes_manage, db: Session, make_etude, sources_externes
):
    """Le contexte porte le JSON d'étude et sa fraîcheur (MET-08), lue sur la ligne : la
    génération en dépendra."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    sources_externes()
    client.put(
        f"/api/v1/etudes/{etude.id}/json",
        headers=entetes_manage,
        json={"payload": {"synthese": {"description": "Refonte"}}, "confirmation": True},
    )

    corps = _contexte(db, etude)

    assert corps["json_etude"]["payload"]["synthese"]["description"] == "Refonte"
    assert corps["json_etude"]["fraicheur"]["sync_at"] is None


def test_gen01_une_etude_inexistante_est_introuvable(db: Session, make_etude):
    with pytest.raises(AppError) as refus:
        _contexte(db, make_etude(), etude_id=999999)

    assert refus.value.code == "not_found"


# --- Performance : lectures externes en parallèle ------------------------------------------


class _Rendezvous:
    """Les quatre lectures ne répondent **qu'une fois toutes demandées** : un contexte qui les
    enchaînerait resterait bloqué sur la première jusqu'au délai de garde."""

    def __init__(self, *, entreprise_en_panne: bool = False) -> None:
        self.arrivees = 0
        self.toutes = asyncio.Event()
        self.entreprise_en_panne = entreprise_en_panne

    async def _attendre(self) -> None:
        self.arrivees += 1
        if self.arrivees == 4:
            self.toutes.set()
        await asyncio.wait_for(self.toutes.wait(), timeout=1)

    async def transaction(self, deal_id: str, **_options) -> dict:
        await self._attendre()
        return {"id": deal_id, "properties": {"dealname": "0421 - Transaction"}}

    async def contacts_associes(self, deal_id: str, **_options) -> list:
        await self._attendre()
        return []

    async def entreprise_associee(self, deal_id: str, **_options) -> None:
        await self._attendre()
        if self.entreprise_en_panne:
            raise IntegrationError("hubspot", "http_503", "Panne simulée.", 503)

    async def officiers(self, **_options) -> Officiers:
        await self._attendre()
        return Officiers(president=None, secretary_general=None, treasurer=None)


async def _agreger_au_rendezvous(
    db: Session, etude: Etude, sources: _Rendezvous, monkeypatch: pytest.MonkeyPatch
) -> ContexteEtude:
    """Le contexte, HubSpot **et** annuaire servis par le même rendez-vous."""
    monkeypatch.setattr(contexte_etude, "AnnuaireClient", lambda: sources)
    return await contexte_etude.agreger(
        db,
        etude_id=etude.id,
        hubspot=sources,  # type: ignore[arg-type]
        resynchronisation=resynchronisation_de(db, etude),
    )


async def test_gen01_les_quatre_lectures_partent_ensemble(
    make_etude, db: Session, monkeypatch
) -> None:
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    contexte = await _agreger_au_rendezvous(db, etude, _Rendezvous(), monkeypatch)

    assert contexte.sources_indisponibles == []
    assert contexte.transaction is not None
    assert contexte.transaction.dealname == "0421 - Transaction"


async def test_nfr06_une_lecture_hubspot_en_panne_rend_hubspot_indisponible(
    make_etude, db: Session, monkeypatch
) -> None:
    """Une seule des trois lectures HubSpot échoue : HubSpot est indisponible en bloc — pas de
    transaction servie sans son entreprise —, l'annuaire reste servi."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    sources = _Rendezvous(entreprise_en_panne=True)

    contexte = await _agreger_au_rendezvous(db, etude, sources, monkeypatch)

    assert contexte.sources_indisponibles == ["hubspot"]
    assert contexte.transaction is None
    assert contexte.entreprise is None
