"""Paramètres applicatifs persistés — ADM-04 (`DATABASE.md` §4.8).

Table à clé naturelle, valeur JSON : « extensible au fil du développement » (ADM-04) signifie
qu'ajouter un paramètre ne doit demander ni migration ni changement de contrat — une entrée du
registre `REGLAGES` suffit.

Le critère d'acceptation d'ADM-04 est explicite — « valeur relue après redémarrage de
l'application » : la valeur vit en base, jamais dans un cache mémoire du processus.

Un **préfixe réservé** (`reserver_prefixe`) appartient au module qui le déclare : ses clés ont
leur page et leur route, qui les valident et les mettent en vigueur. Les routes génériques ne
les listent ni ne les écrivent — une écriture par là contournerait ces contrôles — et le
propriétaire écrit par `definir_reservee`.

Les routes génériques n'écrivent que les clés que le code consomme (`REGLAGES`), validées **à
l'écriture** (`422`) ; une autre clé est refusée (`400`). Accepter une clé que rien ne lit, ou
un pourcentage de frais négatif — qui se retrancherait du devis au lieu de s'y ajouter —, c'est
laisser croire à un réglage qui n'a pas l'effet attendu.

Un **secret d'intégration** réglé par un administrateur (la clé API du fournisseur d'IA, le
jeton Slack d'invitation) est en **écriture seule** : chiffré au repos (`core/chiffrement.py`,
NFR-02), il n'est jamais restitué en clair — ni par l'API, ni par le journal d'audit, ni par
les logs. Seul son aperçu s'affiche, au format de la Console du fournisseur
(`chiffrement.apercu`). Son clair ne se relit que par son accesseur (`cle_api_ia`,
`jeton_invitations_slack`), pour l'appel sortant qui en a besoin.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import Principal
from app.core.chiffrement import (
    SUITE_APERCU,
    Chiffreur,
    dechiffrer_enveloppe,
    enveloppe,
    est_enveloppe,
)
from app.core.constants import (
    PRIX_JEH_MAXIMUM,
    TAUX_RETRIBUTION_NORMAL_MAX_DEFAUT,
    TAUX_RETRIBUTION_NORMAL_MIN_DEFAUT,
)
from app.core.db import conflit_si_doublon
from app.core.errors import AppError, champ_refuse, conflict, invalid_request, not_found
from app.core.nombres import est_un_entier, est_un_nombre
from app.integrations.ia.base import ModeleDisponible
from app.models import Parametre
from app.schemas.etude_json.v7 import (
    MESSAGE_PLAGE_ACOMPTE,
    POURCENTAGE_ACOMPTE_MAXIMUM,
    POURCENTAGE_ACOMPTE_MINIMUM,
    pourcentage_acompte_admis,
)
from app.services import audit

logger = logging.getLogger(__name__)

# --- Clés que le code consomme --------------------------------------------------------------
#
# Leur sens est dit ici ; leurs valeurs admises et leur valeur par défaut, dans le registre
# `REGLAGES`, plus bas, d'où se déduisent la validation à l'écriture, le repli des accesseurs
# et `GET /parametres/reglages`.

#: Pourcentages par défaut des frais de gestion et de l'éco-participation (ADM-04, §5.4.4),
#: **du montant total** de l'étude, frais compris : 15 pour 15 %. Les frais sont des
#: **montants** en euros, portés par la transaction HubSpot ; ces pourcentages sont la règle
#: d'un frais sans règle enregistrée que la transaction ne porte pas, appliquée d'elle-même à
#: l'import du phasage et pré-remplie dans la saisie de la carte (décision §15.39). Lus par
#: `pourcentage_frais_gestion_defaut` et `pourcentage_eco_participation_defaut`.
CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT: Final[str] = "pourcentage.frais_gestion_defaut"
CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT: Final[str] = "pourcentage.eco_participation_defaut"

#: Prix unitaire du JEH par défaut, en euros (ADM-04, PHA-04) : celui d'une phase dont le
#: phasage ne donne pas le prix — la colonne est souvent vide. Un nombre entier d'euros, de 1 à
#: `PRIX_JEH_MAXIMUM`. Lu par `prix_jeh_defaut` au moment où
#: l'analyse établit son complément ; l'analyse dit à l'écran quelles phases l'ont reçu
#: (`phasage_resultat.prix_par_defaut`).
CLE_PRIX_JEH_DEFAUT: Final[str] = "montant.prix_jeh_defaut"
#: Le maximum du prix d'une phase, en euros entiers pour le prix par défaut.
_PRIX_JEH_DEFAUT_MAXIMUM: Final[int] = int(PRIX_JEH_MAXIMUM)

#: Durées de la recette d'un livrable, en semaines (ADM-04, GEN-13) : celle d'un livrable
#: **intermédiaire**, et celle d'un livrable **final** — rattaché à la dernière phase non
#: optionnelle de l'étude. Lues par `duree_recette_intermediaire_semaines` et
#: `duree_recette_finale_semaines`. Elles remplacent la durée unique `duree_recette_semaines`
#: (migration `0031`).
CLE_DUREE_RECETTE_INTERMEDIAIRE_SEMAINES: Final[str] = "duree_recette_intermediaire_semaines"
CLE_DUREE_RECETTE_FINALE_SEMAINES: Final[str] = "duree_recette_finale_semaines"
#: Bornes d'une durée de recette : une semaine au moins, un an au plus.
DUREE_RECETTE_SEMAINES_MAX: Final[int] = 52

#: Délai de validité d'une proposition commerciale, en jours depuis sa génération (ADM-04) — lu
#: par `delai_validite_proposition_jours`. La balise `etude.date_validite_proposition` imprime
#: la date de génération plus ce délai.
CLE_DELAI_VALIDITE_PROPOSITION_JOURS: Final[str] = "delai_validite_proposition_jours"
#: Bornes du délai de validité : un jour au moins, un an au plus.
DELAI_VALIDITE_PROPOSITION_JOURS_MAX: Final[int] = 365

#: Pourcentage d'acompte proposé par défaut à la génération d'une PC, CE ou BC (ADM-04, GEN-18),
#: du montant total hors taxe de l'étude, frais compris : 30 pour 30 %. Toujours proposé actif,
#: de 1 à 99, au centième (`pourcentage_acompte_valide`). Lu par `pourcentage_acompte_defaut`.
CLE_POURCENTAGE_ACOMPTE_DEFAUT: Final[str] = "pourcentage.acompte_defaut"

#: Bornes de l'intervalle **normal** du taux de rétribution d'un intervenant (ADM-04, GEN-08),
#: en % entier du prix du JEH facturé, de 0 à 100. Un taux hors de cet intervalle est
#: **inhabituel** : la fenêtre de rétribution avertit, le serveur accepte et le journalise — ce
#: ne sont pas des bornes de validation du taux. La basse ne dépasse jamais la haute : contrôlé à
#: l'écriture de chacune contre l'autre en vigueur (`_verifier_intervalle_retribution`). Lues
#: ensemble par `intervalle_retribution_normal`.
CLE_TAUX_RETRIBUTION_NORMAL_MIN: Final[str] = "retribution.taux_normal_min"
CLE_TAUX_RETRIBUTION_NORMAL_MAX: Final[str] = "retribution.taux_normal_max"

#: Réglages que lit la préparation d'une génération, en **une** lecture (`valeurs`) : durées de
#: recette, délai de validité (`contexte_etude.lire_contexte_generation`) et acompte proposé.
CLES_GENERATION: Final[tuple[str, ...]] = (
    CLE_DUREE_RECETTE_INTERMEDIAIRE_SEMAINES,
    CLE_DUREE_RECETTE_FINALE_SEMAINES,
    CLE_DELAI_VALIDITE_PROPOSITION_JOURS,
    CLE_POURCENTAGE_ACOMPTE_DEFAUT,
)

#: Clé API du fournisseur d'IA (ADM-04, INT-09) : **secret**, chiffré au repos, en écriture
#: seule (NFR-02). Lue par `cle_api_ia`, jamais par `valeur`.
CLE_IA_CLE_API: Final[str] = "ia.cle_api"

#: Modèle du fournisseur d'IA (ADM-04, INT-09) — lu par `modele_ia`.
CLE_IA_MODELE: Final[str] = "ia.modele"

#: Profondeur de réflexion du fournisseur d'IA (ADM-04) — lue par `effort_ia`. Plus l'effort
#: est bas, plus l'analyse est rapide.
CLE_IA_EFFORT: Final[str] = "ia.effort"

#: Niveaux admis, du plus rapide au plus approfondi — ceux de `output_config.effort` chez
#: Anthropic que **tout** modèle proposé accepte (réflexion adaptative). `xhigh` et `max`
#: existent aussi, mais pas sur tous les modèles : réglés sur l'un d'eux, toutes les analyses
#: échoueraient en `http_400`, et une extraction n'en a pas l'usage.
EFFORTS_IA: Final[tuple[str, ...]] = ("low", "medium", "high")

#: Adresse de signature du président (ADM-04, SIG-02) : `{"active": bool, "email": str | None}`.
#: Cochée, la demande de signature du président part à cette adresse, toujours la même, au lieu
#: de celle que l'annuaire ETIC Members lui donne ; il reste le signataire, sous son nom. Décochée,
#: l'adresse est gardée pour la prochaine fois. Lue par `adresse_signature_president`.
CLE_SIGNATURE_ADRESSE_PRESIDENT: Final[str] = "signature.adresse_president"

#: Validité d'une demande de signature, en jours depuis son envoi ou sa dernière relance, quand le
#: prestataire ne donne pas l'échéance (ADM-04, INT-12) — celle de son compte. Lue par
#: `validite_signature_jours`. Sert l'échéance du rappel d'expiration.
CLE_SIGNATURE_VALIDITE_JOURS: Final[str] = "signature.validite_jours"
SIGNATURE_VALIDITE_JOURS_MAX: Final[int] = 365

#: Jours avant l'échéance d'une demande de signature où son rappel est posté dans le canal
#: d'étude (ADM-04, INT-12). Lu par `rappel_expiration_jours`.
CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS: Final[str] = "signature.rappel_expiration_jours"
SIGNATURE_RAPPEL_EXPIRATION_JOURS_MAX: Final[int] = 30

#: Canal Slack des **alertes** (ADM-04, INT-13) : identifiant d'un canal (`C…`, `G…`) où ETIC Docs
#: signale les erreurs à corriger, ou chaîne vide — pas d'alerte. Lu par `canal_alertes_slack`.
CLE_SLACK_CANAL_ALERTES: Final[str] = "slack.canal_alertes"
_MOTIF_CANAL_SLACK: Final[re.Pattern[str]] = re.compile(r"\A[CG][A-Z0-9]{6,20}\Z")

#: Jeton d'utilisateur Slack (`xoxp-…`) du compte administrateur qui a installé l'app (INT-10,
#: §15.49) : **secret**, comme la clé API. Il invite au canal des intervenants les comptes
#: invités de l'espace, que le bot ne peut pas inviter. Lu par `jeton_invitations_slack`.
CLE_SLACK_JETON_INVITATIONS: Final[str] = "slack.jeton_invitations"
PREFIXE_JETON_UTILISATEUR_SLACK: Final[str] = "xoxp-"

#: Forme d'une adresse e-mail, en ASCII : partie locale en lettres, chiffres et `._%+-`, puis un
#: domaine d'au moins deux segments non vides. Le prestataire de signature fait foi ; ce contrôle
#: écarte la faute de frappe qui ferait échouer chaque envoi.
_MOTIF_EMAIL: Final[re.Pattern[str]] = re.compile(
    r"\A[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+\Z"
)
_LONGUEUR_MAX_EMAIL: Final[int] = 254

#: Contexte HKDF des secrets d'intégration : **distinct** de celui des jetons de session
#: (`etic_auth`), pour que la même clé d'infrastructure donne deux clés de chiffrement.
_CONTEXTE_SECRETS: Final[bytes] = b"eticdocs/parametres/secrets/v1"
_CHIFFREUR: Final[Chiffreur] = Chiffreur(contexte=_CONTEXTE_SECRETS, prefixe="v1.")

#: Clés dont la valeur est un secret : chiffrée à l'écriture, liée à sa clé, jamais restituée.
_CLES_SECRETES: Final[frozenset[str]] = frozenset({CLE_IA_CLE_API, CLE_SLACK_JETON_INVITATIONS})

#: Préfixe de type d'un secret (`sk-ant-api03-`, `sk-ant-admin01-`, `xoxp-`…), gardé tel quel
#: dans son aperçu, comme le fait la Console du fournisseur (`chiffrement.apercu`).
_PREFIXES_TYPE: Final[dict[str, re.Pattern[str]]] = {
    CLE_IA_CLE_API: re.compile(r"\Ask-ant-[a-z]+\d*-"),
    CLE_SLACK_JETON_INVITATIONS: re.compile(rf"\A{re.escape(PREFIXE_JETON_UTILISATEUR_SLACK)}"),
}

#: Préfixes réservés → message du refus `400` opposé aux routes génériques. Rempli à l'import
#: par chaque module propriétaire (`reserver_prefixe`), comme `REGLAGES` l'est ici.
_PREFIXES_RESERVES: dict[str, str] = {}

#: Clés en `snake_case`, éventuellement pointées (`pourcentage.frais_gestion_defaut`). Pour que
#: les clés restent utilisables comme identifiants côté front et lisibles dans l'audit.
_MOTIF_CLE: Final[re.Pattern[str]] = re.compile(r"\A[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*\Z")
_LONGUEUR_MAX_CLE: Final[int] = 80

#: Type d'erreur (`details.errors[].type`) d'une valeur refusée pour une clé connue.
_VALEUR_NON_ADMISE: Final[str] = "valeur_non_admise"


def _valider_cle(cle: str) -> str:
    if not isinstance(cle, str) or not _MOTIF_CLE.match(cle) or len(cle) > _LONGUEUR_MAX_CLE:
        raise invalid_request(
            f"Clé de paramètre invalide : « {cle} ».",
            cle=cle,
            attendu="minuscules, chiffres et « _ », segments séparés par des points",
        )
    return cle


def pourcentage_valide(valeur: Any) -> bool:
    """Pourcentage fini, de 0 inclus à 100 exclu. `True` n'est pas un nombre ici.

    100 % est exclu : des frais égaux au montant total ne laisseraient rien aux phases, et
    le calcul du montant (`coherence_json.montants_frais`) n'aurait pas de solution.
    """
    return est_un_nombre(valeur, fini=True) and 0 <= valeur < 100


def pourcentage_acompte_valide(valeur: Any) -> bool:
    """Pourcentage (`pourcentage_valide`) dans la plage unique de l'acompte, de 1 à 99 inclus, au
    centième (`schemas/etude_json/v7.py::pourcentage_acompte_admis`, GEN-18)."""
    return pourcentage_valide(valeur) and pourcentage_acompte_admis(valeur)


def _entier_jusqu_a(maximum: int, *, minimum: int = 1) -> Callable[[Any], bool]:
    """Prédicat : un nombre entier de `minimum` à `maximum`. `True` n'en est pas un."""

    def admis(valeur: Any) -> bool:
        return est_un_entier(valeur) and minimum <= valeur <= maximum

    return admis


def canal_slack_valide(valeur: Any) -> bool:
    """Identifiant de canal Slack (`C0123ABCD`), ou chaîne vide : pas de canal. Un nom de canal
    (`#alertes`) ne suffit pas : l'app poste par l'identifiant."""
    return isinstance(valeur, str) and (valeur == "" or bool(_MOTIF_CANAL_SLACK.match(valeur)))


#: Bornes d'une clé API : assez longue pour en être une, assez courte pour qu'un fichier collé
#: par mégarde dans le champ soit refusé plutôt que chiffré et stocké.
_LONGUEUR_MIN_CLE_API: Final[int] = 16
_LONGUEUR_MAX_CLE_API: Final[int] = 500


def _cle_api_valide(valeur: Any) -> bool:
    """Une clé API est une chaîne, jamais l'aperçu que l'écran vient d'afficher.

    Le champ étant en écriture seule, l'écran renvoie un aperçu là où il afficherait une
    valeur : l'accepter effacerait la clé enregistrée par sa propre représentation. Ses points
    de suspension, qu'aucune clé ne porte, le trahissent. Son refus ne cite **jamais** la
    valeur soumise, qui finirait dans les `details` de la réponse.
    """
    return (
        isinstance(valeur, str)
        and _LONGUEUR_MIN_CLE_API <= len(valeur.strip()) <= _LONGUEUR_MAX_CLE_API
        and SUITE_APERCU not in valeur
    )


def jeton_slack_utilisateur_valide(valeur: Any) -> bool:
    """Un secret (`_cle_api_valide`) qui est un jeton d'utilisateur Slack : un jeton de bot
    (`xoxb-`) n'inviterait pas davantage les comptes invités que le bot lui-même."""
    return _cle_api_valide(valeur) and valeur.strip().startswith(PREFIXE_JETON_UTILISATEUR_SLACK)


#: Forme d'un nom de modèle : celle des identifiants du fournisseur (`claude-opus-5`).
_MOTIF_MODELE_IA: Final[re.Pattern[str]] = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]{0,99}\Z")


def modele_ia_valide(valeur: Any) -> bool:
    """Identifiant de modèle plausible — ni vide, ni phrase, ni espace parasite."""
    return isinstance(valeur, str) and bool(_MOTIF_MODELE_IA.match(valeur))


def effort_ia_valide(valeur: Any) -> bool:
    """Un des niveaux d'effort admis (`EFFORTS_IA`)."""
    return valeur in EFFORTS_IA


def email_valide(valeur: Any) -> bool:
    """Adresse e-mail plausible (`_MOTIF_EMAIL`), sans espace de bord."""
    return (
        isinstance(valeur, str)
        and len(valeur) <= _LONGUEUR_MAX_EMAIL
        and bool(_MOTIF_EMAIL.match(valeur))
    )


def adresse_president_valide(valeur: Any) -> bool:
    """`{"active": bool, "email": str | None}`, rien d'autre ; une adresse valide si elle est
    donnée, et obligatoire quand la case est cochée."""
    if not isinstance(valeur, dict) or set(valeur) != {"active", "email"}:
        return False
    active, email = valeur["active"], valeur["email"]
    if not isinstance(active, bool):
        return False
    if email is None:
        return not active
    return email_valide(email)


# --- Registre des réglages ------------------------------------------------------------------

#: Valeur par défaut d'un réglage : celle qui s'applique tant que sa clé n'est pas enregistrée.
Defaut = float | int | str


@dataclass(frozen=True, slots=True)
class Reglage:
    """Un réglage que le code consomme (ADM-04).

    `admis` : ses valeurs acceptées, à l'écriture comme à la lecture. Une valeur qui ne l'est pas
    est refusée à l'écriture (`422`, `refus` et `bornes` en détails) ; il ne peut en subsister
    qu'une écrite hors API, que les accesseurs ignorent (`_lire`). Sauf un secret, stocké chiffré
    (`_CLES_SECRETES`) : `admis` juge son clair à l'écriture, et seul son accesseur le relit
    (`cle_api_ia`), jamais `_lire`.

    `defaut` : la valeur qui s'applique tant que la clé n'est pas enregistrée, celle que la page
    Paramètres propose de rétablir ; `None` pour un réglage qui n'en a pas (un secret, une adresse,
    un canal : rien ne s'invente). Elle n'est jamais enregistrée (`definir`) : un défaut changé
    dans le code s'applique ainsi à tout réglage que personne n'a écarté.

    `bornes` et `entier` disent `admis` d'un nombre à l'écran, qui le contrôle avant l'envoi
    (`GET /parametres/reglages`).
    """

    admis: Callable[[Any], bool]
    refus: str
    defaut: Defaut | None = None
    bornes: Mapping[str, float] = field(default_factory=dict)
    entier: bool = False


def _jours(quoi: str, maximum: int, defaut: int) -> Reglage:
    """Un nombre entier de jours, de 1 à `maximum`, son défaut en exemple du refus."""
    return Reglage(
        admis=_entier_jusqu_a(maximum),
        refus=f"{quoi} est un nombre entier de jours, de 1 à {maximum} : {defaut} pour "
        f"{defaut} jours.",
        defaut=defaut,
        bornes={"minimum": 1, "maximum": maximum},
        entier=True,
    )


def _pourcentage(defaut: float) -> Reglage:
    """Un pourcentage de frais : négatif, il allégerait le devis ; 100 % n'a pas de sens. Zéro
    reste licite — pas de frais par défaut."""
    return Reglage(
        admis=pourcentage_valide,
        refus="Ce pourcentage se règle de 0 à moins de 100 : 15 pour 15 %.",
        defaut=defaut,
        bornes={"minimum": 0, "maximum_exclu": 100},
    )


def _duree_recette(defaut: int) -> Reglage:
    """Une recette se compte en semaines entières (GEN-13) : l'échéancier en dessine les cases."""
    semaines = "semaine" if defaut <= 1 else "semaines"
    return Reglage(
        admis=_entier_jusqu_a(DUREE_RECETTE_SEMAINES_MAX),
        refus=f"La durée de recette est un nombre entier de semaines, de 1 à "
        f"{DUREE_RECETTE_SEMAINES_MAX} : {defaut} pour {defaut} {semaines}.",
        defaut=defaut,
        bornes={"minimum": 1, "maximum": DUREE_RECETTE_SEMAINES_MAX},
        entier=True,
    )


def _borne_taux_retribution(quelle: str, defaut: int) -> Reglage:
    """Une borne de l'intervalle normal du taux de rétribution, en % entier de 0 à 100 : la
    plage du taux lui-même."""
    return Reglage(
        admis=_entier_jusqu_a(100, minimum=0),
        refus=f"La borne {quelle} du taux de rétribution normal est un pourcentage entier, "
        f"de 0 à 100 : {defaut} pour {defaut} %.",
        defaut=defaut,
        bornes={"minimum": 0, "maximum": 100},
        entier=True,
    )


def _modele_ia(defaut: str) -> Reglage:
    """Le modèle du fournisseur d'IA, son défaut en exemple du refus."""
    return Reglage(
        admis=modele_ia_valide,
        refus=f"Le modèle se désigne par son identifiant, sans espace (ex. {defaut}).",
        defaut=defaut,
    )


#: **Le** registre des clés que le code consomme : leurs valeurs admises et leur valeur par
#: défaut. La validation à l'écriture, le repli des accesseurs et `GET /parametres/reglages` en
#: découlent ; une clé ajoutée ici a tout cela d'un coup (ADM-04 : « extensible au fil du
#: développement »). Hors préfixe réservé, les routes génériques refusent toute autre clé.
REGLAGES: Final[Mapping[str, Reglage]] = MappingProxyType(
    {
        CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT: _pourcentage(15.0),
        CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT: _pourcentage(3.0),
        CLE_POURCENTAGE_ACOMPTE_DEFAUT: Reglage(
            admis=pourcentage_acompte_valide,
            # Proposé **actif** (GEN-18) : hors de sa plage, la fenêtre d'acompte refuserait ce
            # qu'elle propose.
            refus=MESSAGE_PLAGE_ACOMPTE,
            defaut=30.0,
            bornes={
                "minimum": POURCENTAGE_ACOMPTE_MINIMUM,
                "maximum": POURCENTAGE_ACOMPTE_MAXIMUM,
            },
        ),
        CLE_PRIX_JEH_DEFAUT: Reglage(
            # Un prix nul ferait des phases gratuites sans le dire (une phase offerte se marque
            # offerte, GEN-16) ; au-delà du maximum, c'est une faute de frappe. Un nombre entier
            # d'euros : le prix d'une phase, lui, peut porter des centimes.
            admis=_entier_jusqu_a(_PRIX_JEH_DEFAUT_MAXIMUM),
            refus=f"Le prix du JEH par défaut est un nombre entier d'euros, de 1 à "
            f"{_PRIX_JEH_DEFAUT_MAXIMUM} : 450 pour 450 €.",
            # La médiane des prix unitaires des lignes de produit de phase du portail depuis
            # 09/2025.
            defaut=450,
            bornes={"minimum": 1, "maximum": _PRIX_JEH_DEFAUT_MAXIMUM},
            entier=True,
        ),
        CLE_TAUX_RETRIBUTION_NORMAL_MIN: _borne_taux_retribution(
            "basse", TAUX_RETRIBUTION_NORMAL_MIN_DEFAUT
        ),
        CLE_TAUX_RETRIBUTION_NORMAL_MAX: _borne_taux_retribution(
            "haute", TAUX_RETRIBUTION_NORMAL_MAX_DEFAUT
        ),
        CLE_DUREE_RECETTE_INTERMEDIAIRE_SEMAINES: _duree_recette(1),
        CLE_DUREE_RECETTE_FINALE_SEMAINES: _duree_recette(2),
        # Une date de validité est une date : un nombre entier de jours.
        CLE_DELAI_VALIDITE_PROPOSITION_JOURS: _jours(
            "Le délai de validité", DELAI_VALIDITE_PROPOSITION_JOURS_MAX, defaut=30
        ),
        CLE_IA_CLE_API: Reglage(
            admis=_cle_api_valide,
            refus="La clé API se saisit en entier, telle que le fournisseur l'a délivrée.",
        ),
        CLE_IA_MODELE: _modele_ia("claude-sonnet-5-5"),
        CLE_IA_EFFORT: Reglage(
            admis=effort_ia_valide,
            refus=f"L'effort est l'un des niveaux {', '.join(EFFORTS_IA)}.",
            # Choix : au banc, une extraction équivalente à celle d'Opus 5 en `medium`,
            # deux fois plus vite (`INTEGRATIONS.md` §6.2).
            defaut="low",
        ),
        CLE_SIGNATURE_ADRESSE_PRESIDENT: Reglage(
            admis=adresse_president_valide,
            refus="L'adresse de signature du président est une adresse e-mail valide "
            "(ex. signature@etic-insa.com), obligatoire quand elle est activée.",
        ),
        CLE_SIGNATURE_VALIDITE_JOURS: _jours(
            "La validité d'une demande de signature",
            SIGNATURE_VALIDITE_JOURS_MAX,
            defaut=30,
        ),
        CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS: _jours(
            "Le rappel avant expiration",
            SIGNATURE_RAPPEL_EXPIRATION_JOURS_MAX,
            defaut=5,
        ),
        CLE_SLACK_CANAL_ALERTES: Reglage(
            admis=canal_slack_valide,
            refus="L'identifiant d'un canal Slack commence par C ou G, suivi de lettres "
            "majuscules et de chiffres (C0123ABCD) - dans Slack, détails du canal, en bas. "
            "Vide : aucune alerte.",
        ),
        CLE_SLACK_JETON_INVITATIONS: Reglage(
            admis=jeton_slack_utilisateur_valide,
            refus="Le jeton d'invitation est le « User OAuth Token » de l'app Slack "
            f"(« {PREFIXE_JETON_UTILISATEUR_SLACK}… »), saisi en entier.",
        ),
    }
)


def defauts() -> dict[str, Defaut]:
    """Valeur par défaut de chaque réglage qui en a une."""
    return {cle: r.defaut for cle, r in REGLAGES.items() if r.defaut is not None}


def _vaut_defaut(cle: str, valeur: Any) -> bool:
    """`valeur` est le défaut de `cle` au registre : 30 et 30.0 le sont tous deux. Appelée sur
    une valeur déjà admise (`True`, qui vaut 1, ne l'est pour aucun nombre)."""
    reglage = REGLAGES.get(cle)
    return reglage is not None and reglage.defaut is not None and valeur == reglage.defaut


def _valider_valeur(cle: str, valeur: Any) -> None:
    """Valeur non admise d'une clé du registre : `422` sur `valeur`. Le refus ne cite jamais la
    valeur soumise (celle d'un secret finirait dans les `details` de la réponse)."""
    reglage = REGLAGES.get(cle)
    if reglage is not None and not reglage.admis(valeur):
        raise champ_refuse(
            "valeur", reglage.refus, type_=_VALEUR_NON_ADMISE, cle=cle, **reglage.bornes
        )


def reserver_prefixe(prefixe: str, *, message: str) -> None:
    """Réserve les clés `prefixe…` à leur module propriétaire, qui l'appelle à son import.

    `message` est le refus (`400`) opposé aux routes génériques : il dit où se règlent ces clés.
    """
    _PREFIXES_RESERVES[prefixe] = message


def _prefixe_reserve(cle: str) -> str | None:
    """Préfixe réservé qui couvre `cle`, ou `None`."""
    if not isinstance(cle, str):
        return None
    return next((prefixe for prefixe in _PREFIXES_RESERVES if cle.startswith(prefixe)), None)


def lister(db: Session) -> Sequence[Parametre]:
    """Les paramètres de la page générique, triés par clé : les clés du registre enregistrées.
    Une ligne hors registre (écrite hors API) n'a rien à régler : elle n'est pas listée."""
    requete = select(Parametre).where(Parametre.cle.in_(REGLAGES)).order_by(Parametre.cle)
    return db.execute(requete).scalars().all()


def _refuser_hors_registre(cle: str) -> None:
    """Les routes génériques n'écrivent que les clés du registre (`400`) ; une clé réservée
    reçoit le message de son propriétaire, qui dit où elle se règle. Une clé mal formée garde
    son propre refus (`_valider_cle`)."""
    _valider_cle(cle)
    prefixe = _prefixe_reserve(cle)
    if prefixe is not None:
        raise invalid_request(_PREFIXES_RESERVES[prefixe], cle=cle)
    if cle not in REGLAGES:
        raise invalid_request(f"Paramètre inconnu : « {cle} ».", cle=cle)


def chercher(db: Session, cle: str) -> Parametre | None:
    """Paramètre par clé, ou `None`."""
    return db.get(Parametre, _valider_cle(cle))


def obtenir(db: Session, cle: str, *, message: str = "Paramètre introuvable.") -> Parametre:
    """Paramètre par clé, ou 404 explicite — réservée aux paramètres **obligatoires**.

    Le message est celui que lira l'utilisateur : un réglage sans lequel une action est
    refusée doit dire quoi faire, pas seulement qu'il manque (`cle_api_ia`).
    """
    parametre = chercher(db, cle)
    if parametre is None:
        raise not_found(message, cle=cle)
    return parametre


def valeur(db: Session, cle: str, defaut: Any = None) -> Any:
    """Valeur d'un paramètre, ou `defaut` s'il n'est pas défini.

    Accès de confort pour le code métier : un paramètre absent est un état normal — la page
    Paramètres se remplit au fil du temps — et ne doit pas faire échouer un traitement.
    La valeur d'un secret en revient **chiffrée** : son clair passe par `cle_api_ia`.
    """
    parametre = chercher(db, cle)
    return defaut if parametre is None else parametre.valeur


def valeurs(db: Session, cles: Iterable[str]) -> dict[str, Any]:
    """Valeurs de plusieurs paramètres en **une** lecture (`WHERE cle IN`) ; une clé absente
    n'y figure pas. Relues en base à chaque appel, comme par `valeur` (ADM-04) : un traitement
    qui lit plusieurs réglages les passe ensuite aux accès typés (`lus=`), au lieu d'une
    lecture par clé."""
    demandees = sorted({_valider_cle(cle) for cle in cles})
    lignes = db.scalars(select(Parametre).where(Parametre.cle.in_(demandees)))
    return {parametre.cle: parametre.valeur for parametre in lignes}


# --- Accès typés des paramètres que le code consomme (ADM-04) -------------------------------
#
# Chacun lit sa clé en base, ou dans `lus` quand l'appelant a lu ses réglages ensemble
# (`valeurs`) : une clé absente de `lus` n'est pas réglée.

#: Réglages déjà lus par `valeurs`, ou `None` pour une lecture par clé.
Lus = Mapping[str, Any] | None


def _lire(db: Session, cle: str, lus: Lus = None) -> Any:
    """Valeur en vigueur d'une clé du registre : celle enregistrée si elle est admise, sinon son
    défaut (`None` pour un réglage qui n'en a pas).

    Une valeur non admise est refusée à l'écriture ; il ne peut en subsister qu'une écrite hors
    API. Elle est ignorée et journalisée plutôt qu'appliquée — à un devis, à une analyse.
    """
    reglage = REGLAGES[cle]
    enregistree = valeur(db, cle) if lus is None else lus.get(cle)
    if enregistree is None:
        return reglage.defaut
    if not reglage.admis(enregistree):
        logger.warning("réglage non admis, repli sur le défaut", extra={"cle": cle})
        return reglage.defaut
    return enregistree


def pourcentage_frais_gestion_defaut(db: Session, *, lus: Lus = None) -> float:
    """Frais de gestion par défaut, en % du montant total, frais compris (15.0 = 15 %) : la
    règle des frais de gestion sans règle enregistrée ni montant dans HubSpot — §15.39."""
    return float(_lire(db, CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT, lus))


def pourcentage_eco_participation_defaut(db: Session, *, lus: Lus = None) -> float:
    """Éco-participation par défaut, en % du montant total, frais compris (3.0 = 3 %) : la
    règle de l'éco-participation sans règle enregistrée ni montant dans HubSpot — §15.39."""
    return float(_lire(db, CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT, lus))


def pourcentage_acompte_defaut(db: Session, *, lus: Lus = None) -> float:
    """Acompte proposé par défaut, en % du montant total HT de l'étude (30.0 = 30 %) — GEN-18 :
    de 1 à 99, au centième (`pourcentage_acompte_valide`)."""
    return float(_lire(db, CLE_POURCENTAGE_ACOMPTE_DEFAUT, lus))


def prix_jeh_defaut(db: Session, *, lus: Lus = None) -> int:
    """Prix du JEH par défaut, en euros entiers (450 = 450 €) — celui d'une phase dont le
    phasage ne donne pas le prix (PHA-04) : de 1 à `PRIX_JEH_MAXIMUM`."""
    return int(_lire(db, CLE_PRIX_JEH_DEFAUT, lus))


def duree_recette_intermediaire_semaines(db: Session, *, lus: Lus = None) -> int:
    """Durée de la recette d'un livrable intermédiaire, en semaines (GEN-13)."""
    return int(_lire(db, CLE_DUREE_RECETTE_INTERMEDIAIRE_SEMAINES, lus))


def duree_recette_finale_semaines(db: Session, *, lus: Lus = None) -> int:
    """Durée de la recette d'un livrable final, en semaines (GEN-13)."""
    return int(_lire(db, CLE_DUREE_RECETTE_FINALE_SEMAINES, lus))


def intervalle_retribution_normal(db: Session) -> tuple[int, int]:
    """Bornes de l'intervalle normal du taux de rétribution, en % entiers (GEN-08) : un taux
    hors de `[basse, haute]` est inhabituel. Deux bornes inversées, qui ne peuvent avoir été
    écrites que hors API, ramènent l'intervalle à son défaut."""
    lus = valeurs(db, (CLE_TAUX_RETRIBUTION_NORMAL_MIN, CLE_TAUX_RETRIBUTION_NORMAL_MAX))
    basse = int(_lire(db, CLE_TAUX_RETRIBUTION_NORMAL_MIN, lus))
    haute = int(_lire(db, CLE_TAUX_RETRIBUTION_NORMAL_MAX, lus))
    if basse > haute:
        logger.warning("intervalle de rétribution normal inversé, repli sur le défaut")
        return TAUX_RETRIBUTION_NORMAL_MIN_DEFAUT, TAUX_RETRIBUTION_NORMAL_MAX_DEFAUT
    return basse, haute


def _verifier_intervalle_retribution(db: Session, cle: str, valeur: Any) -> None:
    """Une borne du taux de rétribution normal ne croise pas l'autre **en vigueur** (enregistrée,
    sinon son défaut) : `422` sur `valeur`. Appelée sur une valeur déjà admise."""
    if cle == CLE_TAUX_RETRIBUTION_NORMAL_MIN:
        basse, haute = valeur, int(_lire(db, CLE_TAUX_RETRIBUTION_NORMAL_MAX))
    elif cle == CLE_TAUX_RETRIBUTION_NORMAL_MAX:
        basse, haute = int(_lire(db, CLE_TAUX_RETRIBUTION_NORMAL_MIN)), valeur
    else:
        return
    if basse > haute:
        raise champ_refuse(
            "valeur",
            f"La borne basse du taux de rétribution normal ({basse} %) ne peut pas dépasser la "
            f"borne haute ({haute} %).",
            type_=_VALEUR_NON_ADMISE,
            cle=cle,
            basse=basse,
            haute=haute,
        )


def delai_validite_proposition_jours(db: Session, *, lus: Lus = None) -> int:
    """Délai de validité d'une proposition commerciale, en jours."""
    return int(_lire(db, CLE_DELAI_VALIDITE_PROPOSITION_JOURS, lus))


def validite_signature_jours(db: Session, *, lus: Lus = None) -> int:
    """Validité d'une demande de signature, en jours (INT-12)."""
    return int(_lire(db, CLE_SIGNATURE_VALIDITE_JOURS, lus))


def rappel_expiration_jours(db: Session, *, lus: Lus = None) -> int:
    """Jours avant l'échéance où le rappel d'expiration est posté (INT-12)."""
    return int(_lire(db, CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS, lus))


def canal_alertes_slack(db: Session) -> str | None:
    """Canal Slack des alertes (INT-13), ou `None` : vide, absent ou inexploitable."""
    return _lire(db, CLE_SLACK_CANAL_ALERTES) or None


def modele_ia(db: Session) -> str:
    """Modèle du fournisseur d'IA à utiliser (INT-09)."""
    return str(_lire(db, CLE_IA_MODELE))


def effort_ia(db: Session) -> str:
    """Effort du fournisseur d'IA à demander (ADM-04)."""
    return str(_lire(db, CLE_IA_EFFORT))


def adresse_signature_president(db: Session) -> str | None:
    """Adresse fixe à laquelle part la demande de signature du président (SIG-02), ou `None` :
    case décochée, réglage absent ou inexploitable — c'est alors celle de l'annuaire."""
    reglage = _lire(db, CLE_SIGNATURE_ADRESSE_PRESIDENT)
    if reglage is None or not reglage["active"]:
        return None
    return str(reglage["email"])


def modeles_ia_disponibles(db: Session) -> list[ModeleDisponible]:
    """Modèles proposés au réglage `ia.modele`, lus chez le fournisseur avec la clé enregistrée.

    Sans clé, le même refus que l'analyse (`cle_api_ia`). L'import du SDK est fait ici, comme
    dans `analyse_phasage.fournisseur_ia` : lister les paramètres ne doit pas le tirer.
    """
    from app.integrations.ia import claude

    return claude.lister_modeles(cle_api_ia(db))


def cle_api_ia(db: Session) -> str:
    """Clé API du fournisseur d'IA **en clair**, pour l'appel sortant qui en a besoin (INT-09).

    Absente ou illisible, l'action est refusée avec le message qui dit quoi faire : la
    renseigner, ou l'enregistrer de nouveau. Jamais de clé vide passée au fournisseur.
    """
    parametre = obtenir(
        db,
        CLE_IA_CLE_API,
        message="La clé API du fournisseur d'IA n'est pas enregistrée : "
        "un administrateur doit la renseigner dans les paramètres.",
    )
    return _en_clair(
        parametre,
        illisible=not_found(
            "La clé API du fournisseur d'IA est illisible : "
            "un administrateur doit l'enregistrer de nouveau dans les paramètres.",
            cle=CLE_IA_CLE_API,
        ),
    )


def jeton_invitations_slack(db: Session) -> str | None:
    """Jeton d'utilisateur Slack **en clair**, pour les invitations au canal des intervenants
    (INT-10), ou `None` s'il n'est pas enregistré : le bot invite alors lui-même.

    Illisible, l'action est refusée avec le message qui dit quoi faire, plutôt que de laisser
    le bot échouer sur les comptes invités.
    """
    parametre = chercher(db, CLE_SLACK_JETON_INVITATIONS)
    if parametre is None:
        return None
    return _en_clair(
        parametre,
        illisible=conflict(
            "Le jeton Slack d'invitation est illisible : un administrateur doit l'enregistrer "
            "de nouveau dans les paramètres.",
            cle=CLE_SLACK_JETON_INVITATIONS,
        ),
    )


def _en_clair(parametre: Parametre, *, illisible: AppError) -> str:
    """Le clair d'un secret enregistré — le **seul** point du code qui en déchiffre un. Illisible
    (secret d'infrastructure changé, ligne altérée), `illisible` est levée."""
    clair = dechiffrer_enveloppe(parametre.valeur, chiffreur=_CHIFFREUR, lie_a=parametre.cle)
    if clair is None:
        logger.warning("secret de paramètre illisible", extra={"cle": parametre.cle})
        raise illisible
    return clair


def _valeur_a_stocker(cle: str, valeur: Any) -> Any:
    """Clé bien formée (`400`), valeur admise pour une clé connue (`422`), puis valeur **telle
    qu'elle doit être persistée** : chiffrée et liée à sa clé pour un secret (NFR-02)."""
    _valider_cle(cle)
    _valider_valeur(cle, valeur)
    if cle in _CLES_SECRETES:
        return enveloppe(
            str(valeur).strip(),
            chiffreur=_CHIFFREUR,
            lie_a=cle,
            prefixe_type=_PREFIXES_TYPE.get(cle),
        )
    return valeur


def _valeur_journalisee(cle: str, valeur: Any) -> Any:
    """Ce que le journal d'audit garde d'une valeur : d'un secret, ni le clair ni le chiffré.

    NFR-04 journalise la modification d'un paramètre « sans la valeur d'un secret » : c'est
    le fait qu'elle ait changé, et par qui, qui doit rester traçable.
    """
    return audit.VALEUR_REDIGEE if cle in _CLES_SECRETES or est_enveloppe(valeur) else valeur


def _journaliser(
    db: Session,
    principal: Principal,
    *,
    cle: str,
    creation: bool,
    ancienne: Any,
    valeur: Any,
    request: Any,
) -> None:
    """Une écriture de paramètre au journal — les deux valeurs d'un secret rédigées ici, à
    l'endroit unique par lequel toute écriture passe : une rotation de clé ne doit
    pas laisser l'ancienne derrière elle."""
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_PARAMETRE_MODIFICATION,
        cible_type=audit.CIBLE_PARAMETRE,
        cible_id=cle,
        details={
            "creation": creation,
            "valeur_avant": _valeur_journalisee(cle, ancienne),
            "valeur_apres": _valeur_journalisee(cle, valeur),
        },
        request=request,
    )


def definir(
    db: Session,
    *,
    cle: str,
    valeur: Any,
    principal: Principal,
    request: Any = None,
) -> Parametre | None:
    """Crée ou met à jour un paramètre, et journalise le changement.

    L'audit conserve l'ancienne et la nouvelle valeur (rédigées par `audit.rediger`) : un
    paramètre modifie le comportement du système, savoir qui l'a changé et depuis quoi est
    ce qui rend un incident diagnosticable.

    Une clé de `REGLAGES` dont la valeur n'est pas admise est refusée en `422` **avant**
    toute écriture : ni ligne, ni entrée d'audit. Un secret est chiffré au même moment : la
    valeur en clair ne traverse jamais la ligne ni le journal (NFR-02).

    Le **défaut** d'une clé du registre la supprime plutôt que de l'enregistrer — c'est le
    retour au défaut, et un défaut changé dans le code s'appliquera de nouveau : `None`.

    Une clé hors registre est refusée (`400`) ; une clé réservée aussi : son propriétaire
    l'écrit par `definir_reservee`.
    """
    _refuser_hors_registre(cle)
    a_stocker = _valeur_a_stocker(cle, valeur)
    _verifier_intervalle_retribution(db, cle, valeur)
    if _vaut_defaut(cle, valeur):
        _supprimer(db, cle=cle, principal=principal, request=request)
        return None
    return _ecrire(db, cle=cle, a_stocker=a_stocker, principal=principal, request=request)


def definir_reservee(
    db: Session,
    *,
    cle: str,
    valeur: Any,
    defaut: Any,
    principal: Principal,
    request: Any = None,
) -> Parametre | None:
    """`definir` pour le module propriétaire d'un préfixe réservé, qui a validé la valeur et
    tient le défaut de la clé. Même règle que `definir` : `defaut` supprime la clé plutôt que de
    l'enregistrer (`None`) — un défaut changé dans le code s'appliquera de nouveau.

    Une clé hors de tout préfixe réservé est une erreur de programmation, pas une saisie : elle
    lève `ValueError` plutôt que de laisser une coquille contourner la réservation.
    """
    _exiger_reservee(cle)
    a_stocker = _valeur_a_stocker(cle, valeur)
    if valeur == defaut:
        _supprimer(db, cle=cle, principal=principal, request=request)
        return None
    return _ecrire(db, cle=cle, a_stocker=a_stocker, principal=principal, request=request)


def _exiger_reservee(cle: str) -> None:
    if _prefixe_reserve(cle) is None:
        raise ValueError(f"« {cle} » n'est couverte par aucun préfixe réservé.")


def _supprimer(db: Session, *, cle: str, principal: Principal, request: Any) -> None:
    """Retour au défaut : la clé est supprimée. Journalisé comme une écriture
    (`valeur_apres: null`) ; une clé déjà absente ne laisse ni écriture ni entrée d'audit."""
    parametre = db.get(Parametre, cle)
    if parametre is None:
        return
    ancienne = parametre.valeur
    db.delete(parametre)
    db.flush()
    _journaliser(
        db, principal, cle=cle, creation=False, ancienne=ancienne, valeur=None, request=request
    )


def _ecrire(
    db: Session, *, cle: str, a_stocker: Any, principal: Principal, request: Any
) -> Parametre:
    """Écriture commune de `definir` et `definir_reservee`, audit compris. `a_stocker` : la
    valeur déjà validée et préparée (`_valeur_a_stocker`)."""
    parametre = db.get(Parametre, cle)
    ancienne = None if parametre is None else parametre.valeur
    creation = parametre is None

    if parametre is None:
        parametre = Parametre(cle=cle, valeur=a_stocker)
        db.add(parametre)
    else:
        parametre.valeur = a_stocker
    # Deux premières écritures concurrentes d'une même clé : la seconde est un conflit, pas un 500.
    with conflit_si_doublon("Ce paramètre vient d'être créé par ailleurs.", cle=cle):
        db.flush()

    _journaliser(
        db,
        principal,
        cle=cle,
        creation=creation,
        ancienne=ancienne,
        valeur=a_stocker,
        request=request,
    )
    return parametre
