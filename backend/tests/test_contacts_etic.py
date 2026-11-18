"""Contacts ETIC de la génération — GEN-19 (cahier §5.7), MET-18, NFR-05, INT-02.

Le chef de projet et le responsable suivi d'étude sont désignés sur la transaction par une
propriété qui contient un identifiant de **propriétaire** HubSpot. La génération le traduit en
utilisateur (`GET /crm/owners/2026-09/{id}`), puis retrouve le membre ETIC Members dont `hubspot_id`
est cet utilisateur, avec son e-mail et son téléphone. Rien de tout cela n'est lu sans balise
qui l'emploie, ni conservé, ni journalisé.

HubSpot et l'annuaire sont mockés au niveau HTTP (`respx`) : c'est le vrai client qui est exercé.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from app.integrations.annuaire import AnnuaireClient
from app.integrations.base import IntegrationError
from app.integrations.hubspot import (
    PROPRIETES_TRANSACTION,
    PROPRIETES_TRANSACTION_PARAMETRABLES,
    HubSpotClient,
)
from app.models import Base, EtudeJson
from app.schemas.contexte import ContexteEtude, TransactionHubSpot
from app.schemas.etude import EtudeOut
from app.services import contexte_etude, etudes_json, resolution_balises
from app.services.resolution_balises import (
    CONTACT_ETIC_CHEF_PROJET,
    CONTACT_ETIC_RESPONSABLE_SUIVI,
    ContactsEtic,
    MembreEtic,
)
from tests import HOTE_ETIC_MEMBERS, HOTE_HUBSPOT, VARIABLES
from tests.aides import (
    appels,
    erreur,
    erreur_members,
    evenements_audit,
    lectures_transaction,
    rattacher_balise,
    resynchronisation_de,
)
from tests.conftest import CHEMIN_MEMBRES
from tests.reglages_generation import contexte_generation

CHEMIN_OWNERS = "/crm/owners/2026-09/"
RACINE_DRIVE = VARIABLES["GOOGLE_SHARED_DRIVE_ID"]

#: Propriétaire (et utilisateur) du chef de projet, et du responsable suivi d'étude.
OWNER_CDP, USER_CDP = "83890687", "83890687"
OWNER_RSE, USER_RSE = "51234567", "70000001"

#: Valeurs **reconnaissables**, cherchées ensuite dans toute la base et dans les journaux.
TEMOINS_CDP: dict[str, Any] = {
    "id": "6f1c5b0e-0000-4000-8000-000000000001",
    "first_name": "Bérénice",
    "last_name": "Temoinvald",
    "display_name": "Bérénice Temoinvald",
    "gender": "female",
    "position": {"code": "cdp", "name": "Cheffe de projet", "category": "member"},
    "email": "berenice.temoinvald@temoin.test",
    "phone": "+33 6 98 76 54 32",
}
TEMOINS_RSE: dict[str, Any] = {
    "id": "6f1c5b0e-0000-4000-8000-000000000002",
    "first_name": "Octave",
    "last_name": "Quidamoz",
    "display_name": "Octave Quidamoz",
    "gender": "male",
    "position": {"code": "rco", "name": "Responsable commercial", "category": "board"},
    "email": "octave.quidamoz@temoin.test",
    "phone": "+33 7 11 22 33 44",
}
#: E-mail que la réponse des propriétaires porte : lu par HubSpot, jamais retenu.
EMAIL_OWNER = "owner.temoin@hubspot-temoin.test"


# --------------------------------------------------------------------------------------
# Services simulés
# --------------------------------------------------------------------------------------


@pytest.fixture
def owners_hubspot(respx_router: respx.MockRouter):
    """`GET /crm/owners/2026-09/{id}` : `{owner_id: user_id}` ; `None` sert le propriétaire sans
    `userId` (utilisateur désactivé), un identifiant absent répond `404`."""

    def _installer(
        utilisateurs: dict[str, str | None] | None = None, *, statut_http: int | None = None
    ) -> respx.Route:
        table = {OWNER_CDP: USER_CDP, OWNER_RSE: USER_RSE} if utilisateurs is None else utilisateurs

        def _repondre(requete: httpx.Request) -> httpx.Response:
            if statut_http is not None:
                return httpx.Response(statut_http)
            owner_id = requete.url.path.rsplit("/", 1)[-1]
            if owner_id not in table:
                return httpx.Response(404, json={"status": "error"})
            corps: dict[str, Any] = {
                "id": owner_id,
                "email": EMAIL_OWNER,
                "firstName": "Owner",
                "lastName": "Temoin",
                "archived": False,
            }
            if table[owner_id] is not None:
                corps["userId"] = int(table[owner_id])  # type: ignore[arg-type]
            return httpx.Response(200, json=corps)

        return respx_router.route(
            method="GET", host=HOTE_HUBSPOT, path__startswith=CHEMIN_OWNERS
        ).mock(side_effect=_repondre)

    return _installer


@pytest.fixture
def membres_annuaire(respx_router: respx.MockRouter):
    """`GET /directory/members?hubspot_id=…` : `{user_id: membre}` ; un utilisateur absent n'a
    aucun membre."""

    def _installer(
        membres: dict[str, dict[str, Any]] | None = None, *, statut_http: int | None = None
    ) -> respx.Route:
        table = {USER_CDP: TEMOINS_CDP, USER_RSE: TEMOINS_RSE} if membres is None else membres

        def _repondre(requete: httpx.Request) -> httpx.Response:
            if statut_http is not None:
                return erreur_members(statut_http)
            trouve = table.get(requete.url.params.get("hubspot_id", ""))
            items = [] if trouve is None else [trouve]
            return httpx.Response(
                200, json={"items": items, "total": len(items), "limit": 2, "offset": 0}
            )

        return respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS, path=CHEMIN_MEMBRES).mock(
            side_effect=_repondre
        )

    return _installer


def _contexte(make_etude, **proprietes: str) -> ContexteEtude:
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    db = object_session(etude)
    assert db is not None
    resynchronisation = resynchronisation_de(db, etude)
    return ContexteEtude(
        etude=EtudeOut.model_validate(etude),
        json_etude=etudes_json.sortie(resynchronisation.ligne, resynchronisation.modele),
        transaction=TransactionHubSpot(
            hubspot_deal_id="DEAL-0421", dealname="0421 - Étude", proprietes=dict(proprietes)
        ),
        genere_le=datetime.now(UTC),
    )


def _lire(contexte: ContexteEtude, roles: set[str]) -> ContactsEtic:
    return asyncio.run(
        contexte_etude.lire_contacts_etic(
            contexte, roles, hubspot=HubSpotClient(), annuaire=AnnuaireClient()
        )
    )


TOUS = {CONTACT_ETIC_CHEF_PROJET, CONTACT_ETIC_RESPONSABLE_SUIVI}


# --------------------------------------------------------------------------------------
# HubSpot : propriétaire → utilisateur
# --------------------------------------------------------------------------------------


def test_gen19_les_deux_proprietes_se_lisent_avec_la_transaction_et_se_reglent():
    """Lues dans la lecture de la transaction (aucun appel de plus), et réglables dans la
    Correspondance HubSpot (§15.12)."""
    for nom in ("charge_de_qualite", "responsable_ua"):
        assert nom in PROPRIETES_TRANSACTION
        assert nom in PROPRIETES_TRANSACTION_PARAMETRABLES


def test_gen19_le_proprietaire_sert_son_utilisateur_garde_cinq_minutes(owners_hubspot):
    route = owners_hubspot()

    async def deux_lectures():
        return (
            await HubSpotClient().proprietaire(OWNER_RSE),
            await HubSpotClient().proprietaire(OWNER_RSE),
        )

    premier, second = asyncio.run(deux_lectures())

    assert premier is not None
    assert premier.user_id == USER_RSE
    assert second == premier
    assert route.call_count == 1
    assert route.calls.last.request.url.params["idProperty"] == "id"


@pytest.mark.parametrize(
    ("utilisateurs", "owner_id", "attendu"),
    [
        pytest.param({}, OWNER_CDP, None, id="inconnu_404"),
        pytest.param({OWNER_CDP: None}, OWNER_CDP, "inactif", id="sans_user_id"),
    ],
)
def test_gen19_proprietaire_inconnu_ou_inactif(owners_hubspot, utilisateurs, owner_id, attendu):
    owners_hubspot(utilisateurs)

    lu = asyncio.run(HubSpotClient().proprietaire(owner_id))

    if attendu is None:
        assert lu is None
    else:
        assert lu is not None
        assert lu.user_id is None


def test_gen19_un_identifiant_non_numerique_n_appelle_pas_hubspot(owners_hubspot):
    route = owners_hubspot()

    assert asyncio.run(HubSpotClient().proprietaire("../deals/1")) is None
    assert not route.called


def test_gen19_un_refus_de_hubspot_autre_que_404_est_leve(owners_hubspot):
    owners_hubspot(statut_http=500)

    with pytest.raises(IntegrationError):
        asyncio.run(HubSpotClient().proprietaire(OWNER_CDP))


# --------------------------------------------------------------------------------------
# Lecture des contacts ETIC
# --------------------------------------------------------------------------------------


def test_gen19_nom_poste_email_et_telephone_sont_lus_dans_l_annuaire(
    make_etude, owners_hubspot, membres_annuaire
):
    owners_hubspot()
    route = membres_annuaire()
    contexte = _contexte(make_etude, charge_de_qualite=OWNER_CDP, responsable_ua=OWNER_RSE)

    lus = _lire(contexte, TOUS)

    assert lus.manques == {}
    assert lus.membres[CONTACT_ETIC_CHEF_PROJET] == MembreEtic(
        prenom="Bérénice",
        nom="Temoinvald",
        nom_affiche="Bérénice Temoinvald",
        genre="female",
        poste="Cheffe de projet",
        email=TEMOINS_CDP["email"],
        telephone=TEMOINS_CDP["phone"],
        id=TEMOINS_CDP["id"],
    )
    assert lus.membres[CONTACT_ETIC_RESPONSABLE_SUIVI].poste == "Responsable commercial"
    assert lus.membres[CONTACT_ETIC_RESPONSABLE_SUIVI].genre == "male"
    # Le membre est cherché par l'**utilisateur**, pas par le propriétaire, e-mail et
    # téléphone demandés explicitement (scope `directory.contact`).
    demandes = {appel.request.url.params["hubspot_id"] for appel in route.calls}
    assert demandes == {USER_CDP, USER_RSE}
    champs = set(route.calls.last.request.url.params["fields"].split(","))
    assert {"email", "phone", "display_name", "gender", "position"} <= champs
    assert "hubspot_id" not in champs
    # La photo n'est jamais demandée avec les contacts : le scope `directory.photo` n'est exigé
    # que par un template qui la porte (`lire_photos`).
    assert "has_photo" not in champs


def test_gen19_la_photo_se_lit_par_l_identifiant_du_membre(noms_annuaire):
    noms_annuaire[TEMOINS_CDP["id"]] = {"has_photo": True}
    noms_annuaire[TEMOINS_RSE["id"]] = 403
    contacts = ContactsEtic(
        membres={
            CONTACT_ETIC_CHEF_PROJET: MembreEtic(id=TEMOINS_CDP["id"]),
            CONTACT_ETIC_RESPONSABLE_SUIVI: MembreEtic(id=TEMOINS_RSE["id"]),
        }
    )

    lus = asyncio.run(contexte_etude.lire_photos(contacts, TOUS, annuaire=AnnuaireClient()))

    assert lus.membres[CONTACT_ETIC_CHEF_PROJET].a_photo is True
    # Un refus de l'annuaire fait un manque qui dit pourquoi, pas une photo absente.
    assert CONTACT_ETIC_RESPONSABLE_SUIVI not in lus.membres
    assert lus.manques[CONTACT_ETIC_RESPONSABLE_SUIVI] == "annuaire_refuse"


def test_gen19_seuls_les_proprietaires_demandes_sont_lus(noms_annuaire, respx_router):
    contacts = ContactsEtic(membres={CONTACT_ETIC_CHEF_PROJET: MembreEtic(id=TEMOINS_CDP["id"])})

    lus = asyncio.run(contexte_etude.lire_photos(contacts, {"president"}))

    assert lus == contacts


def test_gen19_sans_balise_aucun_appel(make_etude, owners_hubspot, membres_annuaire):
    """Seulement si le template emploie une de leurs balises (NFR-05)."""
    owners = owners_hubspot()
    annuaire = membres_annuaire()

    lus = _lire(_contexte(make_etude, charge_de_qualite=OWNER_CDP), set())

    assert lus == ContactsEtic()
    assert not owners.called
    assert not annuaire.called


def test_gen19_seul_le_contact_employe_est_lu(make_etude, owners_hubspot, membres_annuaire):
    owners = owners_hubspot()
    membres_annuaire()
    contexte = _contexte(make_etude, charge_de_qualite=OWNER_CDP, responsable_ua=OWNER_RSE)

    lus = _lire(contexte, {CONTACT_ETIC_CHEF_PROJET})

    assert set(lus.membres) == {CONTACT_ETIC_CHEF_PROJET}
    assert owners.call_count == 1


def test_gen19_une_meme_personne_pour_les_deux_roles_n_est_lue_qu_une_fois(
    make_etude, owners_hubspot, membres_annuaire
):
    owners = owners_hubspot()
    annuaire = membres_annuaire()
    contexte = _contexte(make_etude, charge_de_qualite=OWNER_CDP, responsable_ua=OWNER_CDP)

    lus = _lire(contexte, TOUS)

    assert lus.membres[CONTACT_ETIC_CHEF_PROJET] == lus.membres[CONTACT_ETIC_RESPONSABLE_SUIVI]
    assert owners.call_count == 1
    assert annuaire.call_count == 1


@pytest.mark.parametrize(
    ("proprietes", "utilisateurs", "membres", "statut_annuaire", "motif"),
    [
        pytest.param({}, None, None, None, "propriete_vide", id="propriete_vide"),
        pytest.param({"charge_de_qualite": "  "}, None, None, None, "propriete_vide", id="blanc"),
        pytest.param(
            {"charge_de_qualite": OWNER_CDP}, {}, None, None, "proprietaire_inconnu", id="404"
        ),
        pytest.param(
            {"charge_de_qualite": OWNER_CDP},
            {OWNER_CDP: None},
            None,
            None,
            "utilisateur_inactif",
            id="inactif",
        ),
        pytest.param(
            {"charge_de_qualite": OWNER_CDP}, None, {}, None, "sans_membre", id="sans_membre"
        ),
        pytest.param(
            {"charge_de_qualite": OWNER_CDP}, None, None, 403, "annuaire_refuse", id="403"
        ),
        pytest.param(
            {"charge_de_qualite": OWNER_CDP},
            None,
            None,
            503,
            "annuaire_indisponible",
            id="indisponible",
        ),
    ],
)
def test_gen19_chaque_manque_a_son_motif(
    make_etude,
    owners_hubspot,
    membres_annuaire,
    proprietes,
    utilisateurs,
    membres,
    statut_annuaire,
    motif,
):
    owners_hubspot(utilisateurs)
    membres_annuaire(membres, statut_http=statut_annuaire)

    lus = _lire(_contexte(make_etude, **proprietes), {CONTACT_ETIC_CHEF_PROJET})

    assert lus.membres == {}
    assert lus.manques == {CONTACT_ETIC_CHEF_PROJET: motif}


def test_gen19_hubspot_refuse_l_acces_aux_proprietaires(
    make_etude, owners_hubspot, membres_annuaire
):
    """Scope `crm.objects.owners.read` non accordé : un motif qui renvoie à un administrateur,
    pas « réessayez »."""
    owners_hubspot(statut_http=403)
    annuaire = membres_annuaire()

    lus = _lire(_contexte(make_etude, charge_de_qualite=OWNER_CDP), {CONTACT_ETIC_CHEF_PROJET})

    assert lus.manques == {CONTACT_ETIC_CHEF_PROJET: "hubspot_refuse"}
    assert not annuaire.called


def test_nfr06_hubspot_en_panne_sur_les_proprietaires_est_leve(
    make_etude, owners_hubspot, membres_annuaire
):
    owners_hubspot(statut_http=503)
    membres_annuaire()

    with pytest.raises(IntegrationError):
        _lire(_contexte(make_etude, charge_de_qualite=OWNER_CDP), {CONTACT_ETIC_CHEF_PROJET})


# --------------------------------------------------------------------------------------
# Balises et refus nommés (GEN-04)
# --------------------------------------------------------------------------------------


class _Balise:
    def __init__(self, cle: str, source: str) -> None:
        self.cle, self.source, self.format = cle, source, "texte"


def _resoudre(make_etude, contacts: ContactsEtic, *sources: str):
    contexte = _contexte(make_etude)
    balises = [_Balise(f"b{rang}", source) for rang, source in enumerate(sources)]
    return resolution_balises.resoudre(
        contexte, balises, contacts_etic=contacts, generation=contexte_generation()
    )


def test_gen19_le_catalogue_porte_les_deux_contacts_et_leur_photo():
    chemins = {source.chemin: source for source in resolution_balises.catalogue()}
    for role in ("chef_projet", "responsable_suivi"):
        for champ in ("prenom", "nom", "nom_complet", "poste", "email", "telephone", "photo"):
            source = chemins[f"contacts.{role}.{champ}"]
            assert source.provenance == "contacts_etic"
            assert source.origine == "annuaire"
    assert sorted(chemin for chemin in chemins if "photo" in chemin) == sorted(
        resolution_balises.SOURCES_PHOTO
    )
    assert chemins["contacts.chef_projet.telephone"].libelle == "Chef de projet - téléphone"
    assert chemins["contacts.chef_projet.photo"].libelle == "Chef de projet - photo"


def test_gen19_une_photo_se_resout_en_identifiant_du_membre(make_etude):
    contacts = ContactsEtic(
        membres={CONTACT_ETIC_CHEF_PROJET: MembreEtic(id=TEMOINS_CDP["id"], a_photo=True)}
    )

    resolution = _resoudre(make_etude, contacts, "contacts.chef_projet.photo")

    assert resolution.complete
    # Jamais dans `valeurs`, qui ne porte que du texte à imprimer.
    assert resolution.valeurs == {}
    assert resolution.photos == {"b0": TEMOINS_CDP["id"]}
    assert resolution.photos_absentes == ()


def test_gen19_une_photo_absente_n_est_pas_une_donnee_manquante(make_etude):
    """Le membre est lu, sa fiche n'a pas de photo : la génération reste possible, sur accord
    (`sans_photo`) ; l'image du template restera."""
    contacts = ContactsEtic(
        membres={
            CONTACT_ETIC_CHEF_PROJET: MembreEtic(
                id=TEMOINS_CDP["id"], nom_affiche="Bérénice Temoinvald", a_photo=False
            )
        }
    )

    resolution = _resoudre(make_etude, contacts, "contacts.chef_projet.photo")

    assert resolution.complete
    assert resolution.valeurs == {}
    (absente,) = resolution.photos_absentes
    assert absente.libelle == "Chef de projet - photo"
    assert "Bérénice Temoinvald" in absente.message
    assert "fiche ETIC Members" in absente.message


def test_gen19_la_photo_d_un_contact_illisible_reste_une_donnee_manquante(make_etude):
    contacts = ContactsEtic(manques={CONTACT_ETIC_CHEF_PROJET: "sans_membre"})

    resolution = _resoudre(make_etude, contacts, "contacts.chef_projet.photo")

    assert not resolution.complete
    assert resolution.photos_absentes == ()


def test_gen19_la_photo_du_president_demande_ses_coordonnees():
    balises = [_Balise("a", "president.photo"), _Balise("b", "contacts.chef_projet.nom")]

    assert resolution_balises.contacts_etic_requis(balises) == {
        CONTACT_ETIC_CHEF_PROJET,
        resolution_balises.COORDONNEES_PRESIDENT,
    }
    assert resolution_balises.proprietaire_photo(" president.photo ") == "president"
    assert resolution_balises.proprietaire_photo("contacts.chef_projet.photo") == "chef_projet"


def test_gen19_les_balises_se_resolvent_depuis_le_membre(make_etude):
    contacts = ContactsEtic(
        membres={
            CONTACT_ETIC_CHEF_PROJET: MembreEtic(
                prenom="Bérénice",
                nom="Temoinvald",
                poste="Cheffe de projet",
                email="b@temoin.test",
                telephone="06",
            )
        }
    )

    resolution = _resoudre(
        make_etude,
        contacts,
        "contacts.chef_projet.nom_complet",
        "contacts.chef_projet.poste",
        "contacts.chef_projet.email",
        "contacts.chef_projet.telephone",
    )

    assert resolution.complete
    assert list(resolution.valeurs.values()) == [
        "Bérénice TEMOINVALD",
        "Cheffe de projet",
        "b@temoin.test",
        "06",
    ]


def test_gen19_un_telephone_absent_refuse_en_nommant_le_membre(make_etude):
    contacts = ContactsEtic(
        membres={
            CONTACT_ETIC_RESPONSABLE_SUIVI: MembreEtic(nom_affiche="Octave Quidamoz", email="o@t")
        }
    )

    (manquante,) = _resoudre(
        make_etude, contacts, "contacts.responsable_suivi.telephone"
    ).manquantes

    assert manquante.origine == "annuaire"
    assert manquante.libelle == "Responsable suivi d'étude - téléphone"
    assert "Octave Quidamoz" in manquante.message
    assert "fiche ETIC Members" in manquante.message


@pytest.mark.parametrize(
    ("motif", "origine", "fragment"),
    [
        ("propriete_vide", "hubspot", "« Chef de projet »"),
        ("proprietaire_inconnu", "hubspot", "n'est plus un utilisateur de HubSpot"),
        ("utilisateur_inactif", "hubspot", "désactivé"),
        ("sans_membre", "annuaire", "lie son compte"),
        ("hubspot_refuse", "hubspot", "administrateur"),
        ("annuaire_refuse", "annuaire", "administrateur"),
        ("annuaire_indisponible", "annuaire", "n'a pas répondu"),
    ],
)
def test_gen04_chaque_motif_dit_ou_corriger(make_etude, motif, origine, fragment):
    contacts = ContactsEtic(manques={CONTACT_ETIC_CHEF_PROJET: motif})

    (manquante,) = _resoudre(make_etude, contacts, "contacts.chef_projet.email").manquantes

    assert manquante.origine == origine
    assert fragment in manquante.message


def test_gen19_contacts_requis_selon_les_balises():
    balises = [
        _Balise("a", "contacts.chef_projet.telephone"),
        _Balise("b", " contacts.chef_projet.nom "),
        _Balise("c", "president.nom"),
        _Balise("d", "hubspot.transaction.contacts"),
    ]

    assert resolution_balises.contacts_etic_requis(balises) == {CONTACT_ETIC_CHEF_PROJET}


# --------------------------------------------------------------------------------------
# MET-18, NFR-05 — ni persistés, ni journalisés
# --------------------------------------------------------------------------------------


def _valeurs_en_base(db: Session) -> str:
    morceaux: list[str] = []
    for table in Base.metadata.sorted_tables:
        for ligne in db.execute(select(table)).all():
            morceaux.extend(str(valeur) for valeur in ligne)
    return "\n".join(morceaux)


def test_met18_les_contacts_etic_ne_sont_ni_persistes_ni_journalises(
    db: Session, make_etude, owners_hubspot, membres_annuaire, caplog
):
    owners_hubspot()
    membres_annuaire()
    contexte = _contexte(make_etude, charge_de_qualite=OWNER_CDP, responsable_ua=OWNER_RSE)

    with caplog.at_level(logging.DEBUG):
        lus = _lire(contexte, TOUS)
        resolution_balises.resoudre(
            contexte,
            [_Balise("tel", "contacts.chef_projet.telephone")],
            contacts_etic=lus,
            generation=contexte_generation(),
        )

    db.expire_all()
    contenu_base = _valeurs_en_base(db)
    temoins = [
        EMAIL_OWNER,
        *(TEMOINS_CDP[cle] for cle in ("email", "phone", "last_name")),
        *(TEMOINS_RSE[cle] for cle in ("email", "phone", "last_name")),
    ]
    for temoin in temoins:
        assert temoin not in contenu_base, f"{temoin} persisté en base"
        assert temoin not in caplog.text, f"{temoin} journalisé"
    # La donnée a bien été lue : le test ne passe pas parce que rien ne s'est produit.
    assert lus.membres[CONTACT_ETIC_CHEF_PROJET].telephone == TEMOINS_CDP["phone"]


# --------------------------------------------------------------------------------------
# De bout en bout : génération d'une CE
# --------------------------------------------------------------------------------------


@pytest.fixture
def sources_generation(
    transaction_hubspot,
    contacts_hubspot,
    entreprise_hubspot,
    officiers_annuaire,
    docs_slides_simule,
):
    def _installer(**proprietes: str) -> None:
        transaction_hubspot(proprietes=proprietes)
        contacts_hubspot(())
        entreprise_hubspot("E-1", proprietes={"name": "Cliente SA"})
        officiers_annuaire()

    return _installer


@pytest.fixture
def ce_contacts(db: Session, type_reference, drive_simule):
    """Une CE qui imprime le nom, le poste et le téléphone de son chef de projet."""
    type_document = type_reference(
        "CE",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle CE",
            racine=RACINE_DRIVE,
            texte="Suivie par {{cdp_nom}} ({{cdp_poste}}), {{cdp_tel}}.",
        ),
    )
    rattacher_balise(db, type_document, "cdp_nom", "contacts.chef_projet.nom_complet")
    rattacher_balise(db, type_document, "cdp_poste", "contacts.chef_projet.poste")
    rattacher_balise(db, type_document, "cdp_tel", "contacts.chef_projet.telephone")
    return type_document


def _generer(client, entetes, etude, type_document):
    return client.post(
        "/api/v1/generation",
        headers=entetes,
        json={"etude_id": etude.id, "type_document_id": type_document.id},
    )


def test_gen19_une_ce_imprime_son_chef_de_projet_de_bout_en_bout(
    client,
    entetes_manage,
    make_etude,
    ce_contacts,
    sources_generation,
    owners_hubspot,
    membres_annuaire,
    docs_slides_simule,
    respx_router,
    db: Session,
):
    """CA de GEN-19 : nom, poste et téléphone exacts ; la transaction n'est lue qu'une fois, et
    aucune de ces données n'est écrite en base — JSON d'étude et audit compris."""
    sources_generation(charge_de_qualite=OWNER_CDP, responsable_ua=OWNER_RSE)
    owners_hubspot()
    membres_annuaire()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = _generer(client, entetes_manage, etude, ce_contacts)

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]) == (
        "Suivie par Bérénice TEMOINVALD (Cheffe de projet), +33 6 98 76 54 32."
    )
    # Seul le chef de projet est employé : le responsable suivi d'étude n'est pas lu.
    assert appels(respx_router, "GET", CHEMIN_OWNERS) == 1
    assert lectures_transaction(respx_router, "DEAL-0421") == 1
    payload = str(db.scalar(select(EtudeJson.payload).where(EtudeJson.etude_id == etude.id)))
    assert OWNER_CDP not in payload
    conserve = _valeurs_en_base(db) + str([e.details for e in evenements_audit(db)])
    assert TEMOINS_CDP["phone"] not in conserve
    assert TEMOINS_CDP["last_name"] not in conserve


def test_gen19_sans_balise_de_contact_ni_proprietaire_ni_annuaire(
    client,
    entetes_manage,
    make_etude,
    type_reference,
    drive_simule,
    sources_generation,
    owners_hubspot,
    membres_annuaire,
    db: Session,
):
    sources_generation(charge_de_qualite=OWNER_CDP)
    owners = owners_hubspot()
    annuaire = membres_annuaire()
    type_ce = type_reference(
        "CE",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle CE", racine=RACINE_DRIVE, texte="Étude {{numero}}."
        ),
    )
    rattacher_balise(db, type_ce, "numero", "etude.numero")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert reponse.status_code == 201, reponse.text
    assert not owners.called
    assert not annuaire.called


def test_gen19_un_chef_de_projet_sans_membre_ni_telephone_refuse_la_generation(
    client,
    entetes_manage,
    make_etude,
    ce_contacts,
    sources_generation,
    owners_hubspot,
    membres_annuaire,
    drive_simule,
):
    """CA de GEN-19 : chef de projet sans compte ETIC Members rattaché → refus qui le dit."""
    sources_generation(charge_de_qualite=OWNER_CDP)
    owners_hubspot()
    membres_annuaire({})
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = _generer(client, entetes_manage, etude, ce_contacts)

    assert reponse.status_code == 409, reponse.text
    manquantes = erreur(reponse)["details"]["donnees_manquantes"]
    assert {m["cle"] for m in manquantes} == {"cdp_nom", "cdp_poste", "cdp_tel"}
    assert all("ETIC Members" in m["message"] for m in manquantes)
    assert drive_simule.parametres("copy") == []
