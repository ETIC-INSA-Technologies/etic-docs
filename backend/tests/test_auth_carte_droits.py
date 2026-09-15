"""Droits d'une requête de carte — AUTH-06, `AUTHENTICATION.md` §4.

Une requête de carte est signée par HubSpot mais ne porte **aucun jeton utilisateur** : ses
droits viennent de `GET /api/ext/v1/authz/permissions`, appelé avec les seuls identifiants
d'application. Ce fichier couvre ce chemin de bout en bout.

ETIC Members est mocké **au niveau HTTP** (`respx`) et non en remplaçant
`resoudre_droits_carte` : c'est ce qui fait que ces tests couvrent réellement le client, son
cache et la traduction de ses erreurs, et qu'ils survivent à un refactoring interne.
"""

from __future__ import annotations

import json

import httpx
import pytest
import respx
from sqlalchemy.orm import Session

from app.core.constants import PERMISSION_MANAGE, PERMISSION_READ, PERMISSION_WRITE
from tests import HOTE_ETIC_MEMBERS
from tests.aides import chemin_avec_params, erreur, evenements_audit

CHEMIN_CONTEXTE = "/api/v1/carte/contexte"
CHEMIN_DOCUMENTS = "/api/v1/carte/documents"
CHEMIN_RESYNC = "/api/v1/carte/resynchroniser"
CHEMIN_AUTHZ = "/api/ext/v1/authz/permissions"

MEMBRE = "M-1"


def _lire(client, entetes_carte, chemin_base: str, deal_id: str = "DEAL-0421"):
    chemin = chemin_avec_params(chemin_base, hubspot_deal_id=deal_id, userId="HS-1")
    return client.get(chemin, headers=entetes_carte(chemin))


def _resynchroniser(client, entetes_carte, deal_id: str = "DEAL-0421"):
    chemin = chemin_avec_params(CHEMIN_RESYNC, userId="HS-1")
    corps = json.dumps({"hubspot_deal_id": deal_id}).encode()
    return client.post(
        chemin,
        content=corps,
        headers={
            **entetes_carte(chemin, methode="POST", corps=corps),
            "Content-Type": "application/json",
        },
    )


# --- Chemin nominal : les droits viennent bien d'ETIC Members ------------------------------


def test_auth06_membre_manage_peut_declencher_la_resynchronisation(
    client, entetes_carte, droits_carte, make_liaison, make_etude, sources_externes
) -> None:
    """Un `manage` lié passe la garde d'écriture et la resynchronisation aboutit (MET-09)."""
    droits_carte(MEMBRE, permissions=(PERMISSION_READ, PERMISSION_MANAGE))
    make_liaison(hubspot_user_id="HS-1", membre_id=MEMBRE)
    # Numéro aligné sur le `dealname` que rend la transaction simulée : un écart ferait
    # répondre 409 (MET-15), ce qui n'est pas ce que ce test mesure.
    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    sources_externes()

    reponse = _resynchroniser(client, entetes_carte)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["fraicheur"]["sync_source"] == "hubspot"


def test_auth06_membre_write_peut_declencher_la_resynchronisation(
    client, entetes_carte, droits_carte, make_liaison, make_etude, sources_externes
) -> None:
    """Un `write` lié — chargé ou responsable commercial — écrit depuis la carte sans `manage`.

    La carte reçoit `write` sans `manage` : elle affiche ses actions, pas le lien vers l'admin.
    """
    droits_carte(MEMBRE, permissions=(PERMISSION_READ, PERMISSION_WRITE))
    make_liaison(hubspot_user_id="HS-1", membre_id=MEMBRE)
    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    sources_externes()

    lecture = _lire(client, entetes_carte, CHEMIN_CONTEXTE)
    reponse = _resynchroniser(client, entetes_carte)

    assert lecture.json()["permissions"] == [PERMISSION_READ, PERMISSION_WRITE]
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["fraicheur"]["sync_source"] == "hubspot"


def test_auth06_membre_read_ne_voit_pas_le_bouton_et_ne_peut_pas_ecrire(
    client, transaction_hubspot, entetes_carte, droits_carte, make_liaison, make_etude, db: Session
) -> None:
    """Un `read` lié lit, mais n'écrit pas — et la carte reçoit de quoi masquer le bouton.

    `permissions` dans la réponse est ce sur quoi la carte branche `peutEcrire` : le masquage
    de l'interface et le refus du serveur doivent dire la même chose.
    """
    transaction_hubspot()
    droits_carte(MEMBRE, permissions=(PERMISSION_READ,))
    make_liaison(hubspot_user_id="HS-1", membre_id=MEMBRE)
    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    lecture = _lire(client, entetes_carte, CHEMIN_CONTEXTE)
    ecriture = _resynchroniser(client, entetes_carte)

    assert lecture.status_code == 200, lecture.text
    assert lecture.json()["permissions"] == [PERMISSION_READ]

    assert ecriture.status_code == 403, ecriture.text
    assert erreur(ecriture)["details"]["required_permission"] == PERMISSION_WRITE
    assert list(evenements_audit(db, action="etude.resynchronisation")) == []


def test_auth06_superadmin_recoit_ses_codes_developpes(
    client, transaction_hubspot, entetes_carte, droits_carte, make_liaison, make_etude
) -> None:
    """Le wildcard n'arrive jamais : ETIC Members développe les codes du superadministrateur."""
    transaction_hubspot()
    droits_carte(MEMBRE, permissions=(PERMISSION_READ, PERMISSION_MANAGE), is_superadmin=True)
    make_liaison(hubspot_user_id="HS-1", membre_id=MEMBRE)
    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = _lire(client, entetes_carte, CHEMIN_CONTEXTE)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["permissions"] == [PERMISSION_MANAGE, PERMISSION_READ, PERMISSION_WRITE]
    assert "*" not in reponse.json()["permissions"]


def test_auth06_aucun_jeton_utilisateur_dans_l_appel_de_droits(
    client, transaction_hubspot, entetes_carte, droits_carte, make_liaison, make_etude
) -> None:
    """La route se lit avec les **seuls** en-têtes d'application : jamais d'`Authorization`.

    C'est toute la raison d'être de `/authz/permissions` — et c'est aussi ce qui distingue
    l'identité (signature HubSpot + liaison) des droits (cette route).
    """
    transaction_hubspot()
    route = droits_carte(MEMBRE, permissions=(PERMISSION_READ,))
    make_liaison(hubspot_user_id="HS-1", membre_id=MEMBRE)
    make_etude(hubspot_deal_id="DEAL-0421")

    _lire(client, entetes_carte, CHEMIN_CONTEXTE)

    requete = route.calls[0].request
    assert "authorization" not in requete.headers
    assert requete.headers["X-Application-Code"] == "eticdocs"
    assert requete.headers["X-Application-Secret"]
    assert requete.url.params["member_id"] == MEMBRE


# --- Statuts de membre : le contrat les porte pour éviter un second appel -------------------


def test_auth06_membre_desactive_recoit_un_code_dedie(
    client, entetes_carte, droits_carte, make_liaison, make_etude
) -> None:
    """Un `disabled` est un `200` vide côté contrat — ici un refus qui **dit** pourquoi.

    Le rapprochement automatique cherche avec `status="all"`
    (`integrations/annuaire.py`) : un membre désactivé **peut** donc être lié, et c'est à sa
    première requête qu'il est arrêté. La carte doit pouvoir afficher « compte désactivé »,
    pas « permission insuffisante » ni un écran de panne.
    """
    droits_carte(MEMBRE, permissions=(), status="disabled")
    make_liaison(hubspot_user_id="HS-1", membre_id=MEMBRE)
    make_etude(hubspot_deal_id="DEAL-0421")

    reponse = _lire(client, entetes_carte, CHEMIN_CONTEXTE)

    assert reponse.status_code == 403, reponse.text
    assert erreur(reponse)["code"] == "account_disabled"
    assert "désactivé" in erreur(reponse)["message"]


def test_auth06_membre_alumni_refuse_avec_son_propre_code(
    client, entetes_carte, droits_carte, make_liaison, make_etude
) -> None:
    """Décision d'ETIC Docs : un ancien membre n'agit pas sur les études (`ARCHITECTURE.md` §5).

    Le contrat laisse le choix au satellite (`alumni` répond `200` avec ses permissions
    calculées) ; le refus est donc écrit ici, avec un code distinct de `disabled` pour que la
    carte n'affiche pas un message faux.
    """
    droits_carte(MEMBRE, permissions=(PERMISSION_READ,), status="alumni")
    make_liaison(hubspot_user_id="HS-1", membre_id=MEMBRE)
    make_etude(hubspot_deal_id="DEAL-0421")

    reponse = _lire(client, entetes_carte, CHEMIN_CONTEXTE)

    assert reponse.status_code == 403, reponse.text
    assert erreur(reponse)["code"] == "account_alumni"


def test_auth06_statut_hors_contrat_refuse_sans_repli_permissif(
    client, entetes_carte, droits_carte, make_liaison, make_etude
) -> None:
    """Un statut inconnu ne vaut pas « actif » : on refuse plutôt que de supposer."""
    droits_carte(MEMBRE, permissions=(PERMISSION_READ,), status="en_conge")
    make_liaison(hubspot_user_id="HS-1", membre_id=MEMBRE)
    make_etude(hubspot_deal_id="DEAL-0421")

    reponse = _lire(client, entetes_carte, CHEMIN_CONTEXTE)

    assert reponse.status_code == 403, reponse.text


# --- Défaillances d'ETIC Members : jamais de repli permissif --------------------------------


def test_nfr06_etic_members_indisponible_est_un_502_sans_ecriture_ni_audit(
    client, entetes_carte, droits_carte, make_liaison, make_etude, db: Session
) -> None:
    """NFR-06 : une panne est un `502`, jamais des droits vides.

    « Service indisponible » et « aucun droit » ne doivent pas se confondre : les confondre
    ferait passer une panne d'ETIC Members pour un refus de permission.
    """
    droits_carte(MEMBRE, statut_http=503)
    make_liaison(hubspot_user_id="HS-1", membre_id=MEMBRE)
    make_etude(hubspot_deal_id="DEAL-0421")

    reponse = _resynchroniser(client, entetes_carte)

    assert reponse.status_code == 502, reponse.text
    assert erreur(reponse)["code"] == "external_service_unavailable"
    assert list(evenements_audit(db)) == []


def test_auth06_membre_inconnu_est_une_liaison_orpheline_pas_une_panne(
    client, entetes_carte, droits_carte, make_liaison, make_etude
) -> None:
    """`404` : la liaison locale désigne un membre supprimé d'ETIC Members.

    Ni un `502` (le rejouer ne corrigerait rien) ni un `403` (ce n'est pas un défaut de
    droit) : une incohérence entre les deux systèmes, qu'un administrateur doit trancher.
    """
    droits_carte(MEMBRE, statut_http=404)
    make_liaison(hubspot_user_id="HS-1", membre_id=MEMBRE)
    make_etude(hubspot_deal_id="DEAL-0421")

    reponse = _lire(client, entetes_carte, CHEMIN_CONTEXTE)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["code"] == "account_link_stale"


def test_auth06_scope_absent_est_signale_comme_un_defaut_de_configuration(
    client, entetes_carte, droits_carte, make_liaison, make_etude
) -> None:
    """`403` amont = application sans le scope `eticmembers.authz.read`, ou révoquée.

    Ce n'est pas le problème de l'utilisateur : il reçoit un `502` lisible plutôt qu'un renvoi
    en boucle vers une reconnexion qui n'y changera rien.
    """
    droits_carte(MEMBRE, statut_http=403)
    make_liaison(hubspot_user_id="HS-1", membre_id=MEMBRE)
    make_etude(hubspot_deal_id="DEAL-0421")

    reponse = _lire(client, entetes_carte, CHEMIN_CONTEXTE)

    assert reponse.status_code == 502, reponse.text
    assert erreur(reponse)["code"] == "external_service_unavailable"


# --- Cache : la route est appelée à chaque rendu de carte -----------------------------------


def test_auth06_les_droits_sont_mis_en_cache_entre_deux_requetes(
    client, transaction_hubspot, entetes_carte, droits_carte, make_liaison, make_etude
) -> None:
    """Un rendu de carte = deux requêtes (contexte + documents) : un seul appel sortant.

    Le contrat recommande explicitement un cache court côté satellite (30-60 s) ; ETIC Members
    plafonne d'ailleurs cette route et dédoublonne ses traces d'audit.
    """
    transaction_hubspot()
    route = droits_carte(MEMBRE, permissions=(PERMISSION_READ,))
    make_liaison(hubspot_user_id="HS-1", membre_id=MEMBRE)
    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    premiere = _lire(client, entetes_carte, CHEMIN_CONTEXTE)
    seconde = _lire(client, entetes_carte, CHEMIN_DOCUMENTS)

    assert (premiere.status_code, seconde.status_code) == (200, 200)
    assert route.call_count == 1


def test_auth06_le_cache_de_droits_est_purge_entre_deux_tests(
    client, entetes_carte, droits_carte, make_liaison, make_etude
) -> None:
    """Garde d'isolation : sans purge, ce test hériterait des droits du précédent.

    Le cache est un état **global du module** (`ARCHITECTURE.md` §11) ; il est purgé par
    `conftest._purger_etats_globaux`, et c'est ce que ce test vérifie — le membre et la
    liaison sont les mêmes qu'au test précédent, mais les droits y sont différents.
    """
    route = droits_carte(MEMBRE, permissions=())
    make_liaison(hubspot_user_id="HS-1", membre_id=MEMBRE)
    make_etude(hubspot_deal_id="DEAL-0421")

    reponse = _lire(client, entetes_carte, CHEMIN_CONTEXTE)

    assert reponse.status_code == 403, reponse.text
    assert route.call_count == 1


def test_auth06_le_cache_ne_melange_pas_deux_membres(
    client,
    transaction_hubspot,
    entetes_carte,
    respx_router: respx.MockRouter,
    make_liaison,
    make_etude,
) -> None:
    """Le cache est indexé par membre : deux comptes liés ne partagent pas leurs droits."""
    transaction_hubspot()
    droits = {
        "M-1": {"permissions": [PERMISSION_READ], "is_superadmin": False},
        "M-2": {"permissions": [], "is_superadmin": False},
    }

    def _repondre(requete: httpx.Request) -> httpx.Response:
        membre_id = requete.url.params["member_id"]
        return httpx.Response(
            200, json={"member_id": membre_id, "status": "active", **droits[membre_id]}
        )

    respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS, path=CHEMIN_AUTHZ).mock(
        side_effect=_repondre
    )
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    make_liaison(hubspot_user_id="HS-2", membre_id="M-2")
    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    chemin_1 = chemin_avec_params(CHEMIN_CONTEXTE, hubspot_deal_id="DEAL-0421", userId="HS-1")
    chemin_2 = chemin_avec_params(CHEMIN_CONTEXTE, hubspot_deal_id="DEAL-0421", userId="HS-2")

    autorise = client.get(chemin_1, headers=entetes_carte(chemin_1))
    refuse = client.get(chemin_2, headers=entetes_carte(chemin_2))

    assert autorise.status_code == 200, autorise.text
    assert refuse.status_code == 403, refuse.text


# --- L'identité ne se fabrique pas côté carte (AUTH-03) -------------------------------------


@pytest.mark.parametrize("emplacement", ["corps", "query_non_signee"])
def test_auth03_identite_hubspot_fournie_par_le_client_est_rejetee(
    client, entetes_carte, droits_carte, make_liaison, make_etude, emplacement
) -> None:
    """L'identité vient du proxy HubSpot, jamais d'une valeur rédigée par l'extension.

    La signature protège la requête **en transit** ; elle ne dit rien de la provenance d'une
    valeur que le code de la carte aurait choisie lui-même. `userId` n'est lu que dans la
    query string signée, que HubSpot renseigne et que l'extension ne peut pas composer — un
    identifiant glissé dans le corps JSON ne doit donc jamais servir d'identité.
    """
    droits_carte("M-VICTIME", permissions=(PERMISSION_READ, PERMISSION_MANAGE))
    make_liaison(hubspot_user_id="HS-VICTIME", membre_id="M-VICTIME")
    make_etude(hubspot_deal_id="DEAL-0421")

    # HubSpot renseigne toujours `portalId` ; c'est `userId` qui est ici la valeur convoitée.
    chemin_signe = chemin_avec_params(CHEMIN_RESYNC, portalId="42")

    if emplacement == "corps":
        # `userId` absent de l'URI signée, glissé dans le corps : la requête est parfaitement
        # signée, et pourtant sans identité exploitable.
        chemin = chemin_signe
        corps = json.dumps({"hubspot_deal_id": "DEAL-0421", "userId": "HS-VICTIME"}).encode()
    else:
        # `userId` ajouté à l'URL **après** signature : la signature ne couvre plus l'URI.
        chemin = chemin_signe + "&userId=HS-VICTIME"
        corps = json.dumps({"hubspot_deal_id": "DEAL-0421"}).encode()

    entetes = entetes_carte(chemin_signe, methode="POST", corps=corps)
    reponse = client.post(
        chemin,
        content=corps,
        headers={**entetes, "Content-Type": "application/json"},
    )

    assert reponse.status_code == 401, reponse.text
    assert erreur(reponse)["code"] == "unauthenticated"
