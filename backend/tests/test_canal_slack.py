"""Canal Slack des intervenants — HUB-14, INT-10 (cahier §6.7, §15.49).

Un bouton de l'onglet Intervenants : crée le canal public `intervenant<identifiant>`, ou reprend
celui que la transaction désigne (`slack_intervenant_id`), puis y invite le chef de projet et les
intervenants. Le vrai client Slack est exercé contre un espace de travail simulé au niveau HTTP
(`EspaceSlack`), comme HubSpot l'est par les fixtures de `conftest.py`.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.integrations.base import IntegrationError
from app.integrations.slack import SlackClient
from app.services import audit, notifications_slack
from tests import HOTE_HUBSPOT
from tests.aides import corps_carte, erreur, evenements_audit
from tests.conftest import CHEMIN_CARTE_CONTEXTE, MOTIF_TRANSACTION_HUBSPOT

CHEMIN = "/api/v1/carte/canal-slack"

CHEF = "OWNER-1"
INTERVENANT = "C-INTERVENANT"
SANS_EMAIL = "C-SANS-EMAIL"
INCONNU = "C-INCONNU"
CONTACTS: tuple[tuple[str, tuple[str, ...], dict[str, Any]], ...] = (
    (
        INTERVENANT,
        ("Intervenant.e",),
        {"firstname": "Jeanne", "lastname": "Martin", "email": "jeanne@exemple.fr"},
    ),
    (SANS_EMAIL, ("Intervenant.e",), {"firstname": "Paul", "lastname": "Sansmail"}),
    (
        INCONNU,
        ("Intervenant.e",),
        {"firstname": "Inès", "lastname": "Ailleurs", "email": "ines@ailleurs.fr"},
    ),
)

#: Membres de l'espace Slack, par e-mail.
MEMBRES = {"chef@exemple.fr": "U-CHEF", "jeanne@exemple.fr": "U-JEANNE"}

#: Qui appelle, selon son jeton : le bot de l'app, ou le compte administrateur qui l'a installée.
JETONS = {"Bearer xoxb-test": "BOT", "Bearer xoxp-test": "ADMIN"}


class EspaceSlack:
    """Espace de travail Slack simulé : canaux, membres, et les appels reçus.

    `refus` force la réponse d'une méthode : un code d'erreur Slack (`{"ok": false}`), ou un
    statut HTTP (entier)."""

    def __init__(self) -> None:
        self.canaux: dict[str, dict[str, Any]] = {}
        self.membres_canal: dict[str, set[str]] = {}
        self.appels: list[tuple[str, dict[str, Any]]] = []
        self.refus: dict[str, str | int] = {}
        self.refus_invitation: dict[str, str] = {}
        #: Comptes invités de l'espace : le bot ne peut pas les inviter (`user_is_restricted`).
        self.comptes_invites: set[str] = set()
        #: Membres de l'espace par e-mail, et ses domaines d'e-mail (`team.info`).
        self.membres = dict(MEMBRES)
        self.domaines_email = ""
        #: Qui a fait chaque appel, dans l'ordre : `BOT`, ou `ADMIN` (jeton d'utilisateur).
        self.acteurs: list[tuple[str, str]] = []
        self._acteur = "BOT"

    def ajouter_canal(
        self, canal_id: str, nom: str, *, prive=False, archive=False, membres=(), bot=False
    ):
        self.canaux[canal_id] = {
            "id": canal_id,
            "name": nom,
            "is_private": prive,
            "is_archived": archive,
        }
        self.membres_canal[canal_id] = set(membres) | ({"BOT"} if bot else set())

    def methodes(self) -> list[str]:
        return [methode for methode, _ in self.appels]

    def _canal(self, canal_id: str) -> dict[str, Any]:
        return {**self.canaux[canal_id], "is_member": "BOT" in self.membres_canal[canal_id]}

    def repondre(self, requete: httpx.Request) -> httpx.Response:
        methode = requete.url.path.rsplit("/", 1)[-1]
        self._acteur = JETONS[requete.headers["Authorization"]]
        arguments = dict(requete.url.params)
        if requete.content:
            arguments.update(json.loads(requete.content))
        self.appels.append((methode, arguments))
        self.acteurs.append((methode, self._acteur))
        if methode in self.refus:
            refus = self.refus[methode]
            if isinstance(refus, int):
                return httpx.Response(refus)
            return httpx.Response(200, json={"ok": False, "error": refus})
        return httpx.Response(
            200, json={"ok": True, **getattr(self, "_" + methode.replace(".", "_"))(arguments)}
        )

    def _conversations_info(self, arguments):
        canal = self.canaux.get(arguments["channel"])
        # L'app n'a que les scopes des canaux publics : un canal privé lui est introuvable.
        if canal is None or canal["is_private"]:
            raise _Refus("channel_not_found")
        return {"channel": self._canal(canal["id"])}

    def _conversations_create(self, arguments):
        if any(canal["name"] == arguments["name"] for canal in self.canaux.values()):
            raise _Refus("name_taken")
        canal_id = f"C{len(self.canaux) + 1:04d}"
        self.ajouter_canal(canal_id, arguments["name"], prive=arguments["is_private"], bot=True)
        return {"channel": self._canal(canal_id)}

    def _conversations_join(self, arguments):
        self.membres_canal[arguments["channel"]].add(self._acteur)
        return {"channel": self._canal(arguments["channel"])}

    def _conversations_list(self, arguments):
        publics = [
            self._canal(c["id"])
            for c in self.canaux.values()
            if not c["is_private"] and not c["is_archived"]
        ]
        # Une page par canal : la pagination est exercée dès deux canaux.
        debut = int(arguments.get("cursor") or 0)
        suite = str(debut + 1) if debut + 1 < len(publics) else ""
        return {"channels": publics[debut : debut + 1], "response_metadata": {"next_cursor": suite}}

    def _conversations_invite(self, arguments):
        utilisateur = arguments["users"]
        if utilisateur in self.refus_invitation:
            raise _Refus(self.refus_invitation[utilisateur])
        if self._acteur not in self.membres_canal[arguments["channel"]]:
            raise _Refus("not_in_channel")
        if self._acteur == "BOT" and utilisateur in self.comptes_invites:
            raise _Refus("user_is_restricted")
        if utilisateur in self.membres_canal[arguments["channel"]]:
            raise _Refus("already_in_channel")
        self.membres_canal[arguments["channel"]].add(utilisateur)
        return {"channel": self._canal(arguments["channel"])}

    def _users_lookupByEmail(self, arguments):  # noqa: N802 — nom de la méthode Slack
        utilisateur = self.membres.get(arguments["email"])
        if utilisateur is None:
            raise _Refus("users_not_found")
        return {"user": {"id": utilisateur, "deleted": False, "is_bot": False}}

    def _team_info(self, _arguments):
        return {"team": {"id": "T-1", "email_domain": self.domaines_email}}


class _Refus(Exception):  # noqa: N818
    pass


@pytest.fixture(autouse=True)
def alertes(monkeypatch) -> list[str]:
    """Clés des alertes Slack demandées, sans la tâche détachée qui les poste : sa session lit
    le canal des alertes sur la connexion SQLite partagée des tests, et sa fermeture y annulait
    l'écriture en cours de la requête (l'audit d'un canal créé), selon l'ordre des tests."""
    demandees: list[str] = []
    monkeypatch.setattr(notifications_slack, "alerter", lambda cle, _texte: demandees.append(cle))
    return demandees


@pytest.fixture
def slack(respx_router, monkeypatch) -> EspaceSlack:
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test")
    get_settings.cache_clear()
    espace = EspaceSlack()

    def _repondre(requete: httpx.Request) -> httpx.Response:
        try:
            return espace.repondre(requete)
        except _Refus as refus:
            return httpx.Response(200, json={"ok": False, "error": str(refus)})

    respx_router.route(host="slack.com", path__regex=r"^/api/[\w.]+$").mock(side_effect=_repondre)
    return espace


@pytest.fixture
def hubspot(respx_router, transaction_hubspot_modifiable, contacts_hubspot):
    """Transaction de l'étude, son chef de projet et ses intervenants. Rend les écritures."""

    def _installer(contacts=CONTACTS, **proprietes: str) -> list[dict[str, str]]:
        contacts_hubspot(contacts)
        respx_router.route(method="GET", host=HOTE_HUBSPOT, path__regex=r"^/crm/owners/").mock(
            return_value=httpx.Response(
                200,
                json={
                    "id": CHEF,
                    "userId": 77,
                    "email": "chef@exemple.fr",
                    "firstName": "Camille",
                    "lastName": "Chef",
                },
            )
        )
        return transaction_hubspot_modifiable({"charge_de_qualite": "1", **proprietes})

    return _installer


def _agir(requete_carte, entetes, etude):
    return requete_carte(
        CHEMIN, corps={"hubspot_deal_id": etude.hubspot_deal_id}, entetes_droits=entetes
    )


# --- Client --------------------------------------------------------------------------------


async def test_int10_une_lecture_limitee_respecte_retry_after(respx_router, monkeypatch) -> None:
    monkeypatch.setenv("EXTERNAL_MAX_RETRIES", "1")
    get_settings.cache_clear()
    route = respx_router.route(host="slack.com", path="/api/users.lookupByEmail").mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "0"}),
            httpx.Response(200, json={"ok": True, "user": {"id": "U-1"}}),
        ]
    )

    assert await SlackClient(token="xoxb-test").utilisateur_par_email("a@exemple.fr") == "U-1"
    assert route.call_count == 2


async def test_int10_la_creation_n_est_jamais_rejouee(respx_router, monkeypatch) -> None:
    monkeypatch.setenv("EXTERNAL_MAX_RETRIES", "1")
    get_settings.cache_clear()
    route = respx_router.route(host="slack.com", path="/api/conversations.create").mock(
        return_value=httpx.Response(429, headers={"Retry-After": "0"})
    )

    with pytest.raises(IntegrationError) as capture:
        await SlackClient(token="xoxb-test").creer_canal("intervenant0421")

    assert capture.value.service == "slack"
    assert route.call_count == 1


async def test_int10_un_refus_ok_false_porte_le_code_de_slack(respx_router) -> None:
    respx_router.route(host="slack.com", path="/api/conversations.info").mock(
        return_value=httpx.Response(200, json={"ok": False, "error": "channel_not_found"})
    )

    with pytest.raises(IntegrationError) as capture:
        await SlackClient(token="xoxb-test").canal("C-1")

    assert (capture.value.service, capture.value.code, capture.value.refus) == (
        "slack",
        "channel_not_found",
        None,
    )


# --- Création ------------------------------------------------------------------------------


def test_hub14_cree_le_canal_l_enregistre_et_invite(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack, db: Session
):
    ecritures = hubspot()

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 200, reponse.text
    assert corps_carte(reponse) == {
        "nom": "intervenant0421",
        "lien": "https://slack.com/app_redirect?channel=C0001",
        "cree": True,
        "invites": 2,
        "deja_membres": 0,
        "introuvables": ["Paul Sansmail", "Inès Ailleurs"],
        "non_invites": [],
    }
    assert slack.canaux["C0001"]["is_private"] is False
    assert slack.membres_canal["C0001"] == {"BOT", "U-CHEF", "U-JEANNE"}
    assert ecritures == [{"slack_intervenant_id": "C0001"}]
    # Un e-mail ne part qu'à la recherche du membre, et seulement s'il existe.
    recherches = [args["email"] for m, args in slack.appels if m == "users.lookupByEmail"]
    assert sorted(recherches) == ["chef@exemple.fr", "ines@ailleurs.fr", "jeanne@exemple.fr"]

    (evenement,) = evenements_audit(db, action=audit.ACTION_SLACK_CANAL_INTERVENANTS)
    assert evenement.details == {
        "numero": "0421",
        "canal": "intervenant0421",
        "cree": True,
        "abouti": True,
        "invites": 2,
        "deja_membres": 0,
        "introuvables": 2,
        "non_invites": 0,
    }


def test_hub14_un_second_clic_reprend_le_canal_sans_en_creer(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack
):
    hubspot()
    _agir(requete_carte, entetes_write, etude)

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["cree"] is False
    assert reponse.json()["invites"] == 0
    assert reponse.json()["deja_membres"] == 2
    assert slack.methodes().count("conversations.create") == 1


def test_hub14_nom_deja_pris_le_canal_public_est_repris(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack
):
    """Un canal créé par un clic dont l'écriture dans HubSpot a échoué se retrouve par son nom."""
    ecritures = hubspot()
    slack.ajouter_canal("C-AUTRE", "general")
    slack.ajouter_canal("C-ANCIEN", "intervenant0421", membres={"U-JEANNE"})

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["cree"] is False
    assert reponse.json()["deja_membres"] == 1
    assert ecritures == [{"slack_intervenant_id": "C-ANCIEN"}]
    assert "BOT" in slack.membres_canal["C-ANCIEN"]


def test_hub14_creation_incertaine_jamais_rejouee(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack
):
    """Un `503` à la création n'est pas rejoué : le canal est cherché par son nom."""
    hubspot()
    slack.refus["conversations.create"] = 503

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 502, reponse.text
    assert slack.methodes().count("conversations.create") == 1
    assert "conversations.list" in slack.methodes()


def test_hub14_nom_pris_par_un_canal_invisible_refuse(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack
):
    ecritures = hubspot()
    slack.ajouter_canal("C-PRIVE", "intervenant0421", prive=True)

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "nom_canal_slack_indisponible"
    assert ecritures == []


def test_hub14_hubspot_refuse_l_identifiant_502_qui_le_dit(
    respx_router, requete_carte, liaison_carte, entetes_write, etude, hubspot, slack
):
    hubspot()
    respx_router.route(
        method="PATCH", host=HOTE_HUBSPOT, path__regex=MOTIF_TRANSACTION_HUBSPOT
    ).mock(return_value=httpx.Response(500))

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 502, reponse.text
    assert "retrouvé par son nom" in erreur(reponse)["message"]
    assert "conversations.invite" not in slack.methodes()


def test_hub14_un_canal_cree_est_journalise_meme_si_la_suite_echoue(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack, alertes, db: Session
):
    """Le canal existe dans Slack : l'audit le garde, même quand l'invitation s'arrête."""
    hubspot()
    slack.refus_invitation["U-CHEF"] = "missing_scope"

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 502, reponse.text
    # Un scope manquant est un refus d'accès : l'alerte est demandée (INT-13).
    assert alertes == ["acces_refuse:slack:missing_scope"]
    (evenement,) = evenements_audit(db, action=audit.ACTION_SLACK_CANAL_INTERVENANTS)
    assert evenement.details == {
        "numero": "0421",
        "canal": "intervenant0421",
        "cree": True,
        "abouti": False,
    }


def test_hub14_retrouve_apres_une_creation_incertaine_il_compte_comme_cree(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack
):
    """Slack a créé le canal mais répondu `503` : retrouvé par son nom, c'est ce clic qui l'a
    créé."""
    ecritures = hubspot()
    slack.ajouter_canal("C-NEUF", "intervenant0421", bot=True)
    slack.refus["conversations.create"] = 503

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["cree"] is True
    assert ecritures == [{"slack_intervenant_id": "C-NEUF"}]


# --- Canal enregistré ----------------------------------------------------------------------


def test_hub14_canal_enregistre_public_le_bot_le_rejoint(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack
):
    ecritures = hubspot(slack_intervenant_id="C-EXISTANT")
    slack.ajouter_canal("C-EXISTANT", "intervenants-0421", membres={"U-CHEF"})

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["nom"] == "intervenants-0421"
    assert reponse.json()["invites"] == 1
    assert reponse.json()["deja_membres"] == 1
    assert "conversations.create" not in slack.methodes()
    assert "conversations.join" in slack.methodes()
    assert ecritures == []


@pytest.mark.parametrize(
    ("canal", "raison"),
    [
        ({"prive": True}, "canal_slack_inaccessible"),
        ({"archive": True}, "canal_slack_archive"),
        (None, "canal_slack_inaccessible"),
    ],
    ids=["prive", "archive", "supprime"],
)
def test_hub14_canal_enregistre_inutilisable_refuse_sans_en_creer(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack, canal, raison
):
    hubspot(slack_intervenant_id="C-EXISTANT")
    if canal is not None:
        slack.ajouter_canal("C-EXISTANT", "intervenant0421", **canal)

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == raison
    assert "conversations.create" not in slack.methodes()
    assert "conversations.invite" not in slack.methodes()


def test_hub14_une_invitation_refusee_est_rapportee_par_nom(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack
):
    hubspot()
    slack.refus_invitation["U-JEANNE"] = "user_is_restricted"

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["non_invites"] == ["Jeanne Martin"]
    assert reponse.json()["invites"] == 1


def test_hub14_le_bot_ne_peut_pas_inviter_un_compte_invite(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack
):
    hubspot()
    slack.comptes_invites.add("U-JEANNE")

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["non_invites"] == ["Jeanne Martin"]


#: Un intervenant connu de HubSpot par son adresse d'école, de Slack par celle de la Junior.
ECOLE = (
    "C-ECOLE",
    ("Intervenant.e",),
    {"firstname": "Léa", "lastname": "Ecole", "email": "lea.ecole@ecole.fr"},
)


def test_hub14_une_adresse_secondaire_du_contact_retrouve_la_personne(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack
):
    contact_id, libelles, proprietes = ECOLE
    secondaires = {"hs_additional_emails": "lea@perso.fr;lea.ecole@junior.fr"}
    hubspot(contacts=((contact_id, libelles, {**proprietes, **secondaires}),))
    slack.membres["lea.ecole@junior.fr"] = "U-LEA"

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["introuvables"] == []
    assert "U-LEA" in slack.membres_canal["C0001"]
    assert "team.info" not in slack.methodes()


def test_hub14_le_meme_identifiant_sur_le_domaine_de_l_espace_retrouve_la_personne(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack
):
    hubspot(contacts=(ECOLE, CONTACTS[2]))
    slack.domaines_email = "Junior.fr, autre.fr"
    slack.membres["lea.ecole@autre.fr"] = "U-LEA"

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["introuvables"] == ["Inès Ailleurs"]
    assert "U-LEA" in slack.membres_canal["C0001"]
    # Les domaines ne sont lus qu'une fois, pour toutes les personnes non trouvées.
    assert slack.methodes().count("team.info") == 1
    recherches = [args["email"] for m, args in slack.appels if m == "users.lookupByEmail"]
    assert recherches.index("lea.ecole@junior.fr") < recherches.index("lea.ecole@autre.fr")


def test_hub14_sans_droit_de_lire_l_espace_les_autres_sont_invites(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack, alertes
):
    """L'app pas encore réinstallée avec `team:read` : pas de second essai, rien n'est bloqué,
    le droit manquant est signalé."""
    hubspot(contacts=(ECOLE, CONTACTS[0]))
    slack.refus["team.info"] = "missing_scope"

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["introuvables"] == ["Léa Ecole"]
    assert reponse.json()["invites"] == 2
    assert alertes


@pytest.fixture
def jeton_utilisateur(monkeypatch) -> None:
    """Le compte administrateur qui a installé l'app invite au canal (`SLACK_USER_TOKEN`)."""
    monkeypatch.setenv("SLACK_USER_TOKEN", "xoxp-test")
    get_settings.cache_clear()


def test_hub14_avec_un_jeton_d_utilisateur_son_compte_rejoint_et_invite(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack, jeton_utilisateur
):
    """Le compte administrateur invite aussi les comptes invités de l'espace ; le bot crée
    le canal et cherche les personnes, comme sans jeton d'utilisateur."""
    hubspot()
    slack.comptes_invites.add("U-JEANNE")

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["invites"] == 2
    assert reponse.json()["non_invites"] == []
    assert slack.membres_canal["C0001"] == {"BOT", "ADMIN", "U-CHEF", "U-JEANNE"}
    par_admin = [methode for methode, acteur in slack.acteurs if acteur == "ADMIN"]
    assert par_admin == ["conversations.join", "conversations.invite", "conversations.invite"]


def test_hub14_jeton_d_utilisateur_refuse_502_qui_le_dit(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack, jeton_utilisateur
):
    hubspot()
    slack.refus["conversations.join"] = "token_revoked"

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 502, reponse.text
    assert "compte qui invite" in erreur(reponse)["message"]
    assert "xoxp-test" not in reponse.text
    assert "conversations.invite" not in slack.methodes()


def test_hub14_jeton_refuse_par_slack_502_qui_le_dit(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, slack
):
    hubspot()
    slack.refus["conversations.create"] = "invalid_auth"

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 502, reponse.text
    assert erreur(reponse)["details"]["service"] == "slack"
    assert "app « ETIC Docs »" in erreur(reponse)["message"]
    assert "xoxb-test" not in reponse.text


# --- Règles communes des actions de carte --------------------------------------------------


def test_hub14_sans_jeton_l_action_n_est_ni_proposee_ni_acceptee(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, monkeypatch
):
    hubspot()
    monkeypatch.setenv("SLACK_BOT_TOKEN", "")
    get_settings.cache_clear()

    contexte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    )
    action = _agir(requete_carte, entetes_write, etude)
    lecture = requete_carte(
        CHEMIN, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    )

    assert contexte.json()["canal_slack_disponible"] is False
    for reponse in (action, lecture):
        assert reponse.status_code == 409, reponse.text
        assert erreur(reponse)["details"]["raison"] == "slack_desactive"


def test_hub14_un_lecteur_n_a_pas_l_action(
    requete_carte, liaison_carte, entetes_read, etude, hubspot, slack
):
    hubspot()

    reponse = _agir(requete_carte, entetes_read, etude)

    assert reponse.status_code == 403, reponse.text
    assert slack.appels == []


def test_hub14_etude_incoherente_refusee_sans_appel_a_slack(
    requete_carte, liaison_carte, entetes_write, etude, transaction_hubspot, contacts_hubspot, slack
):
    """MET-10 : la transaction a changé de type de contrat, l'action est refusée."""
    contacts_hubspot(CONTACTS)
    transaction_hubspot(type_contrat="CC")

    reponse = _agir(requete_carte, entetes_write, etude)

    assert reponse.status_code == 409, reponse.text
    assert slack.appels == []


def test_hub14_la_carte_lit_le_lien_du_canal_enregistre(
    requete_carte, liaison_carte, entetes_read, etude, hubspot, slack
):
    hubspot(slack_intervenant_id="C-EXISTANT")

    contexte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )
    lecture = requete_carte(
        CHEMIN, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert contexte.json()["canal_slack_disponible"] is True
    assert lecture.status_code == 200, lecture.text
    assert corps_carte(lecture) == {"lien": "https://slack.com/app_redirect?channel=C-EXISTANT"}
    assert slack.appels == []
