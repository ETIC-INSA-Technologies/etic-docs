"""Paramètres applicatifs persistés — ADM-04 (`DATABASE.md` §4.8).

Table à clé naturelle, valeur JSON libre : « extensible au fil du développement » (ADM-04)
signifie qu'ajouter un paramètre ne doit demander ni migration ni changement de contrat.

Le critère d'acceptation d'ADM-04 est explicite — « valeur relue après redémarrage de
l'application » : la valeur vit en base, jamais dans un cache mémoire du processus.

Un **préfixe réservé** (`reserver_prefixe`) appartient au module qui le déclare : ses clés ont
leur page et leur route, qui les valident et les mettent en vigueur. Les routes génériques ne
les listent ni ne les écrivent — une écriture par là contournerait ces contrôles — et le
propriétaire écrit par `definir_reservee`.

Valeur libre **sauf** pour les clés que le code consomme et dont les valeurs admises sont
connues (`_VALIDATEURS`) : celles-là sont validées **à l'écriture** (`422`). Accepter un
pourcentage de frais négatif — qui se retrancherait du devis au lieu de s'y ajouter — c'est
laisser croire à un réglage qui n'a pas l'effet attendu.

Un **secret d'intégration** réglé par un administrateur (la clé API du fournisseur d'IA) est
en **écriture seule** : chiffré au repos (`core/chiffrement.py`, NFR-02), il n'est jamais
restitué en clair — ni par l'API, ni par le journal d'audit, ni par les logs. Seul son
aperçu s'affiche, au format de la Console du fournisseur (`chiffrement.apercu`). Son clair
ne se relit que par son accesseur (`cle_api_ia`), pour l'appel sortant qui en a besoin.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, Final

from sqlalchemy import not_, or_, select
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
    DELAI_VALIDITE_PROPOSITION_JOURS_DEFAUT,
    DUREE_RECETTE_FINALE_SEMAINES_DEFAUT,
    DUREE_RECETTE_INTERMEDIAIRE_SEMAINES_DEFAUT,
    PRIX_JEH_MAXIMUM,
)
from app.core.db import conflit_si_doublon
from app.core.errors import champ_refuse, conflict, invalid_request, not_found
from app.integrations.ia.base import ModeleDisponible
from app.models import Parametre
from app.schemas.etude_json.v7 import (
    MESSAGE_PLAGE_ACOMPTE,
    POURCENTAGE_ACOMPTE_MAXIMUM,
    POURCENTAGE_ACOMPTE_MINIMUM,
    pourcentage_acompte_admis,
    prix_jeh_admis,
)
from app.services import audit

logger = logging.getLogger(__name__)

#: Seuil de fraîcheur du JSON d'étude, en heures (MET-08) — lu par
#: `services/etudes_json.py::seuil_fraicheur_secondes`, repli sur 24 h s'il est absent.
CLE_SEUIL_FRAICHEUR_HEURES: Final[str] = "seuil.fraicheur_heures"

#: Pourcentages par défaut des frais de gestion et de l'éco-participation (ADM-04, §5.4.4),
#: **du montant total** de l'étude, frais compris : 15 pour 15 %. Les frais sont des
#: **montants** en euros, portés par la transaction HubSpot ; ces pourcentages sont la règle
#: d'un frais sans règle enregistrée que la transaction ne porte pas, appliquée d'elle-même à
#: l'import du phasage et pré-remplie dans la saisie de la carte (décision §15.39). Lus par
#: `pourcentage_frais_gestion_defaut` et `pourcentage_eco_participation_defaut`, avec repli sur
#: les valeurs usuelles ci-dessous — que le seed pose pour qu'elles soient visibles.
CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT: Final[str] = "pourcentage.frais_gestion_defaut"
CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT: Final[str] = "pourcentage.eco_participation_defaut"
POURCENTAGE_FRAIS_GESTION_DEFAUT: Final[float] = 15.0
POURCENTAGE_ECO_PARTICIPATION_DEFAUT: Final[float] = 3.0

#: Prix unitaire du JEH par défaut, en euros (ADM-04, PHA-04) : celui d'une phase dont le
#: phasage ne donne pas le prix — la colonne est souvent vide. Strictement positif, au centime,
#: au plus `PRIX_JEH_MAXIMUM` (`prix_jeh_valide`). Lu par `prix_jeh_defaut` au moment où
#: l'analyse établit son complément, repli sur 450 € : la médiane des prix unitaires des lignes
#: de produit de phase du portail depuis 09/2025. L'analyse dit à l'écran quelles phases l'ont
#: reçu (`phasage_resultat.prix_par_defaut`).
CLE_PRIX_JEH_DEFAUT: Final[str] = "montant.prix_jeh_defaut"
PRIX_JEH_DEFAUT: Final[float] = 450.0

#: Durées de la recette d'un livrable, en semaines (ADM-04, GEN-13, décision du 2026-10-20) :
#: celle d'un livrable **intermédiaire**, 1 semaine, et celle d'un livrable **final** — rattaché à
#: la dernière phase non optionnelle de l'étude —, 2 semaines. Lues par
#: `duree_recette_intermediaire_semaines` et `duree_recette_finale_semaines`, avec les replis
#: de `core/constants.py` (`DUREE_RECETTE_*_SEMAINES_DEFAUT`, réexportés ici).
#: Elles remplacent la durée unique `duree_recette_semaines` (migration `0031`).
CLE_DUREE_RECETTE_INTERMEDIAIRE_SEMAINES: Final[str] = "duree_recette_intermediaire_semaines"
CLE_DUREE_RECETTE_FINALE_SEMAINES: Final[str] = "duree_recette_finale_semaines"
#: Bornes d'une durée de recette : une semaine au moins, un an au plus.
DUREE_RECETTE_SEMAINES_MAX: Final[int] = 52

#: Délai de validité d'une proposition commerciale, en jours depuis sa génération (ADM-04) — lu
#: par `delai_validite_proposition_jours`, repli sur 30 jours
#: (`core/constants.py::DELAI_VALIDITE_PROPOSITION_JOURS_DEFAUT`, réexporté ici). La balise
#: `etude.date_validite_proposition` imprime la date de génération plus ce délai.
CLE_DELAI_VALIDITE_PROPOSITION_JOURS: Final[str] = "delai_validite_proposition_jours"
#: Bornes du délai de validité : un jour au moins, un an au plus.
DELAI_VALIDITE_PROPOSITION_JOURS_MAX: Final[int] = 365

#: Pourcentage d'acompte proposé par défaut à la génération d'une PC, CE ou BC (ADM-04, GEN-18),
#: du montant total hors taxe de l'étude, frais compris : 30 pour 30 %. Toujours proposé actif,
#: de 1 à 99, au centième (`pourcentage_acompte_valide`). Lu par `pourcentage_acompte_defaut`,
#: repli sur 30 %.
CLE_POURCENTAGE_ACOMPTE_DEFAUT: Final[str] = "pourcentage.acompte_defaut"
POURCENTAGE_ACOMPTE_DEFAUT: Final[float] = 30.0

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

#: Modèle du fournisseur d'IA (ADM-04, INT-09) — lu par `modele_ia`, repli sur
#: `MODELE_IA_DEFAUT` s'il est absent.
CLE_IA_MODELE: Final[str] = "ia.modele"

#: Modèle utilisé à défaut de réglage. Le seed le pose pour qu'il soit visible et modifiable
#: sans en changer l'effet (`seeds/seed.py`).
MODELE_IA_DEFAUT: Final[str] = "claude-sonnet-5-5"

#: Profondeur de réflexion du fournisseur d'IA (ADM-04) — lue par `effort_ia`, repli sur
#: `EFFORT_IA_DEFAUT` s'il est absent. Plus l'effort est bas, plus l'analyse est rapide.
CLE_IA_EFFORT: Final[str] = "ia.effort"

#: Niveaux admis, du plus rapide au plus approfondi — ceux de `output_config.effort` chez
#: Anthropic que **tout** modèle proposé accepte (réflexion adaptative). `xhigh` et `max`
#: existent aussi, mais pas sur tous les modèles : réglés sur l'un d'eux, toutes les analyses
#: échoueraient en `http_400`, et une extraction n'en a pas l'usage.
EFFORTS_IA: Final[tuple[str, ...]] = ("low", "medium", "high")

#: Effort à défaut de réglage : `low`, choix de Lino du 2026-10-27 — au banc, une extraction
#: équivalente à celle d'Opus 5 en `medium`, deux fois plus vite (`INTEGRATIONS.md` §6.2).
EFFORT_IA_DEFAUT: Final[str] = "low"

#: Adresse de signature du président (ADM-04, SIG-02) : `{"active": bool, "email": str | None}`.
#: Cochée, la demande de signature du président part à cette adresse, toujours la même, au lieu
#: de celle que l'annuaire ETIC Members lui donne ; il reste le signataire, sous son nom. Décochée,
#: l'adresse est gardée pour la prochaine fois. Lue par `adresse_signature_president`.
CLE_SIGNATURE_ADRESSE_PRESIDENT: Final[str] = "signature.adresse_president"

#: Validité d'une demande de signature, en jours depuis son envoi ou sa dernière relance, quand le
#: prestataire ne donne pas l'échéance (ADM-04, INT-12) — celle de son compte. Lue par
#: `validite_signature_jours`, repli sur 30. Sert l'échéance du rappel d'expiration.
CLE_SIGNATURE_VALIDITE_JOURS: Final[str] = "signature.validite_jours"
SIGNATURE_VALIDITE_JOURS_DEFAUT: Final[int] = 30
SIGNATURE_VALIDITE_JOURS_MAX: Final[int] = 365

#: Jours avant l'échéance d'une demande de signature où son rappel est posté dans le canal
#: d'étude (ADM-04, INT-12). Lu par `rappel_expiration_jours`, repli sur 5.
CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS: Final[str] = "signature.rappel_expiration_jours"
SIGNATURE_RAPPEL_EXPIRATION_JOURS_DEFAUT: Final[int] = 5
SIGNATURE_RAPPEL_EXPIRATION_JOURS_MAX: Final[int] = 30

#: Canal Slack des **alertes** (ADM-04, INT-13) : identifiant d'un canal (`C…`, `G…`) où ETIC Docs
#: signale les erreurs à corriger, ou chaîne vide — pas d'alerte. Lu par `canal_alertes_slack`.
CLE_SLACK_CANAL_ALERTES: Final[str] = "slack.canal_alertes"
_MOTIF_CANAL_SLACK: Final[re.Pattern[str]] = re.compile(r"\A[CG][A-Z0-9]{6,20}\Z")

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
_CLES_SECRETES: Final[frozenset[str]] = frozenset({CLE_IA_CLE_API})

#: Préfixe de type d'un secret (`sk-ant-api03-`, `sk-ant-admin01-`…), gardé tel quel dans
#: son aperçu, comme le fait la Console du fournisseur (`chiffrement.apercu`).
_PREFIXES_TYPE: Final[dict[str, re.Pattern[str]]] = {
    CLE_IA_CLE_API: re.compile(r"\Ask-ant-[a-z]+\d*-"),
}

#: Préfixes réservés → message du refus `400` opposé aux routes génériques. Rempli à l'import
#: par chaque module propriétaire (`reserver_prefixe`), comme `_VALIDATEURS` l'est ici.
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


def seuil_heures_valide(valeur: Any) -> bool:
    """Nombre d'heures strictement positif et fini — `True` n'est pas un nombre ici."""
    return (
        isinstance(valeur, (int, float))
        and not isinstance(valeur, bool)
        and math.isfinite(valeur)
        and valeur > 0
    )


def _valider_seuil_fraicheur(cle: str, valeur: Any) -> None:
    if not seuil_heures_valide(valeur):
        raise champ_refuse(
            "valeur",
            "Le seuil de fraîcheur est un nombre d'heures strictement positif (ex. 24).",
            type_=_VALEUR_NON_ADMISE,
            cle=cle,
        )


def pourcentage_valide(valeur: Any) -> bool:
    """Pourcentage fini, de 0 inclus à 100 exclu. `True` n'est pas un nombre ici.

    100 % est exclu : des frais égaux au montant total ne laisseraient rien aux phases, et
    le calcul du montant (`coherence_json.montants_frais`) n'aurait pas de solution.
    """
    return (
        isinstance(valeur, (int, float))
        and not isinstance(valeur, bool)
        and math.isfinite(valeur)
        and 0 <= valeur < 100
    )


def _valider_pourcentage(cle: str, valeur: Any) -> None:
    """Un pourcentage hors de `[0, 100[` est refusé (ADM-04) : des frais négatifs allégeraient
    le devis, et 100 % n'a pas de sens. Zéro reste un réglage licite — pas de frais par défaut.
    """
    if not pourcentage_valide(valeur):
        raise champ_refuse(
            "valeur",
            "Ce pourcentage se règle de 0 à moins de 100 : 15 pour 15 %.",
            type_=_VALEUR_NON_ADMISE,
            cle=cle,
            minimum=0,
            maximum_exclu=100,
        )


def pourcentage_acompte_valide(valeur: Any) -> bool:
    """Pourcentage (`pourcentage_valide`) dans la plage unique de l'acompte, de 1 à 99 inclus, au
    centième (`schemas/etude_json/v7.py::pourcentage_acompte_admis`, GEN-18)."""
    return pourcentage_valide(valeur) and pourcentage_acompte_admis(valeur)


def _valider_pourcentage_acompte(cle: str, valeur: Any) -> None:
    """L'acompte par défaut est proposé **actif** (GEN-18) : hors de la plage de l'acompte, la
    fenêtre d'acompte refuserait ce qu'elle propose."""
    if not pourcentage_acompte_valide(valeur):
        raise champ_refuse(
            "valeur",
            MESSAGE_PLAGE_ACOMPTE,
            type_=_VALEUR_NON_ADMISE,
            cle=cle,
            minimum=POURCENTAGE_ACOMPTE_MINIMUM,
            maximum=POURCENTAGE_ACOMPTE_MAXIMUM,
        )


def prix_jeh_valide(valeur: Any) -> bool:
    """Prix du JEH en euros (`schemas/etude_json/v7.py::prix_jeh_admis`) : strictement positif,
    au centime, au plus `PRIX_JEH_MAXIMUM`. `True` n'est pas un nombre ici."""
    return (
        isinstance(valeur, (int, float))
        and not isinstance(valeur, bool)
        and math.isfinite(valeur)
        and prix_jeh_admis(valeur)
    )


def _valider_prix_jeh(cle: str, valeur: Any) -> None:
    """Un prix nul ferait des phases gratuites sans le dire : une phase offerte se marque
    offerte (GEN-16). Au-delà du maximum, c'est une faute de frappe, pas un prix."""
    if not prix_jeh_valide(valeur):
        raise champ_refuse(
            "valeur",
            f"Le prix du JEH est un montant en euros, au centime, de plus de 0 à "
            f"{PRIX_JEH_MAXIMUM:g} : 450 pour 450 €.",
            type_=_VALEUR_NON_ADMISE,
            cle=cle,
            minimum_exclu=0,
            maximum=PRIX_JEH_MAXIMUM,
        )


def _entier_entre(valeur: Any, maximum: int) -> bool:
    """Nombre entier de 1 à `maximum`. `True` n'en est pas un."""
    return isinstance(valeur, int) and not isinstance(valeur, bool) and 1 <= valeur <= maximum


def duree_recette_valide(valeur: Any) -> bool:
    """Nombre entier de semaines, de 1 à `DUREE_RECETTE_SEMAINES_MAX`."""
    return _entier_entre(valeur, DUREE_RECETTE_SEMAINES_MAX)


def _valider_duree_recette(cle: str, valeur: Any) -> None:
    """Une recette se compte en semaines entières (GEN-13) : l'échéancier en dessine les cases."""
    if not duree_recette_valide(valeur):
        raise champ_refuse(
            "valeur",
            f"La durée de recette est un nombre entier de semaines, de 1 à "
            f"{DUREE_RECETTE_SEMAINES_MAX} : 2 pour 2 semaines.",
            type_=_VALEUR_NON_ADMISE,
            cle=cle,
            minimum=1,
            maximum=DUREE_RECETTE_SEMAINES_MAX,
        )


def delai_validite_valide(valeur: Any) -> bool:
    """Nombre entier de jours, de 1 à `DELAI_VALIDITE_PROPOSITION_JOURS_MAX`."""
    return _entier_entre(valeur, DELAI_VALIDITE_PROPOSITION_JOURS_MAX)


def _valider_delai_validite(cle: str, valeur: Any) -> None:
    """Une proposition est valable un nombre entier de jours : sa date de validité est une date."""
    if not delai_validite_valide(valeur):
        raise champ_refuse(
            "valeur",
            f"Le délai de validité est un nombre entier de jours, de 1 à "
            f"{DELAI_VALIDITE_PROPOSITION_JOURS_MAX} : 30 pour 30 jours.",
            type_=_VALEUR_NON_ADMISE,
            cle=cle,
            minimum=1,
            maximum=DELAI_VALIDITE_PROPOSITION_JOURS_MAX,
        )


def validite_signature_valide(valeur: Any) -> bool:
    """Nombre entier de jours, de 1 à `SIGNATURE_VALIDITE_JOURS_MAX`."""
    return _entier_entre(valeur, SIGNATURE_VALIDITE_JOURS_MAX)


def rappel_expiration_valide(valeur: Any) -> bool:
    """Nombre entier de jours, de 1 à `SIGNATURE_RAPPEL_EXPIRATION_JOURS_MAX`."""
    return _entier_entre(valeur, SIGNATURE_RAPPEL_EXPIRATION_JOURS_MAX)


def _validateur_jours(
    valide: Callable[[Any], bool], maximum: int, quoi: str, exemple: int
) -> Callable[[str, Any], None]:
    def _valider(cle: str, valeur: Any) -> None:
        if not valide(valeur):
            raise champ_refuse(
                "valeur",
                f"{quoi} est un nombre entier de jours, de 1 à {maximum} : {exemple} pour "
                f"{exemple} jours.",
                type_=_VALEUR_NON_ADMISE,
                cle=cle,
                minimum=1,
                maximum=maximum,
            )

    return _valider


def canal_slack_valide(valeur: Any) -> bool:
    """Identifiant de canal Slack (`C0123ABCD`), ou chaîne vide : pas de canal."""
    return isinstance(valeur, str) and (valeur == "" or bool(_MOTIF_CANAL_SLACK.match(valeur)))


def _valider_canal_slack(cle: str, valeur: Any) -> None:
    """Un nom de canal (`#alertes`) ne suffit pas : l'app poste par l'identifiant."""
    if not canal_slack_valide(valeur):
        raise champ_refuse(
            "valeur",
            "L'identifiant d'un canal Slack commence par C ou G, suivi de lettres majuscules et de "
            "chiffres (C0123ABCD) — dans Slack, détails du canal, en bas. Vide : aucune alerte.",
            type_=_VALEUR_NON_ADMISE,
            cle=cle,
        )


#: Bornes d'une clé API : assez longue pour en être une, assez courte pour qu'un fichier collé
#: par mégarde dans le champ soit refusé plutôt que chiffré et stocké.
_LONGUEUR_MIN_CLE_API: Final[int] = 16
_LONGUEUR_MAX_CLE_API: Final[int] = 500


def _valider_cle_api(cle: str, valeur: Any) -> None:
    """Une clé API est une chaîne, jamais l'aperçu que l'écran vient d'afficher.

    Le champ étant en écriture seule, l'écran renvoie un aperçu là où il afficherait une
    valeur : l'accepter effacerait la clé enregistrée par sa propre représentation. Ses points
    de suspension, qu'aucune clé ne porte, le trahissent. Le refus ne cite **jamais** la
    valeur soumise, qui finirait dans les `details` de la réponse.
    """
    if (
        not isinstance(valeur, str)
        or not (_LONGUEUR_MIN_CLE_API <= len(valeur.strip()) <= _LONGUEUR_MAX_CLE_API)
        or SUITE_APERCU in valeur
    ):
        raise champ_refuse(
            "valeur",
            "La clé API se saisit en entier, telle que le fournisseur l'a délivrée.",
            type_=_VALEUR_NON_ADMISE,
            cle=cle,
        )


#: Forme d'un nom de modèle : celle des identifiants du fournisseur (`claude-opus-5`).
_MOTIF_MODELE_IA: Final[re.Pattern[str]] = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]{0,99}\Z")


def modele_ia_valide(valeur: Any) -> bool:
    """Identifiant de modèle plausible — ni vide, ni phrase, ni espace parasite."""
    return isinstance(valeur, str) and bool(_MOTIF_MODELE_IA.match(valeur))


def _valider_modele_ia(cle: str, valeur: Any) -> None:
    if not modele_ia_valide(valeur):
        raise champ_refuse(
            "valeur",
            f"Le modèle se désigne par son identifiant, sans espace (ex. {MODELE_IA_DEFAUT}).",
            type_=_VALEUR_NON_ADMISE,
            cle=cle,
        )


def effort_ia_valide(valeur: Any) -> bool:
    """Un des niveaux d'effort admis (`EFFORTS_IA`)."""
    return valeur in EFFORTS_IA


def _valider_effort_ia(cle: str, valeur: Any) -> None:
    if not effort_ia_valide(valeur):
        raise champ_refuse(
            "valeur",
            f"L'effort est l'un des niveaux {', '.join(EFFORTS_IA)}.",
            type_=_VALEUR_NON_ADMISE,
            cle=cle,
        )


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


def _valider_adresse_president(cle: str, valeur: Any) -> None:
    if not adresse_president_valide(valeur):
        raise champ_refuse(
            "valeur",
            "L'adresse de signature du président est une adresse e-mail valide "
            "(ex. signature@etic-insa.com), obligatoire quand elle est activée.",
            type_=_VALEUR_NON_ADMISE,
            cle=cle,
        )


#: Clés consommées par le code, avec la validation de leur valeur. Toute autre clé reste libre
#: (ADM-04 : « extensible au fil du développement »).
_VALIDATEURS: Final[dict[str, Callable[[str, Any], None]]] = {
    CLE_SEUIL_FRAICHEUR_HEURES: _valider_seuil_fraicheur,
    CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT: _valider_pourcentage,
    CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT: _valider_pourcentage,
    CLE_POURCENTAGE_ACOMPTE_DEFAUT: _valider_pourcentage_acompte,
    CLE_PRIX_JEH_DEFAUT: _valider_prix_jeh,
    CLE_DUREE_RECETTE_INTERMEDIAIRE_SEMAINES: _valider_duree_recette,
    CLE_DUREE_RECETTE_FINALE_SEMAINES: _valider_duree_recette,
    CLE_DELAI_VALIDITE_PROPOSITION_JOURS: _valider_delai_validite,
    CLE_IA_CLE_API: _valider_cle_api,
    CLE_IA_MODELE: _valider_modele_ia,
    CLE_IA_EFFORT: _valider_effort_ia,
    CLE_SIGNATURE_ADRESSE_PRESIDENT: _valider_adresse_president,
    CLE_SIGNATURE_VALIDITE_JOURS: _validateur_jours(
        validite_signature_valide,
        SIGNATURE_VALIDITE_JOURS_MAX,
        "La validité d'une demande de signature",
        SIGNATURE_VALIDITE_JOURS_DEFAUT,
    ),
    CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS: _validateur_jours(
        rappel_expiration_valide,
        SIGNATURE_RAPPEL_EXPIRATION_JOURS_MAX,
        "Le rappel avant expiration",
        SIGNATURE_RAPPEL_EXPIRATION_JOURS_DEFAUT,
    ),
    CLE_SLACK_CANAL_ALERTES: _valider_canal_slack,
}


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
    """Les paramètres de la page générique, triés par clé — sans les clés réservées."""
    requete = select(Parametre).order_by(Parametre.cle)
    if _PREFIXES_RESERVES:
        requete = requete.where(
            not_(
                or_(
                    *(
                        Parametre.cle.startswith(prefixe, autoescape=True)
                        for prefixe in _PREFIXES_RESERVES
                    )
                )
            )
        )
    return db.execute(requete).scalars().all()


def _refuser_cle_reservee(cle: str) -> None:
    """Une clé réservée ne s'écrit pas par les routes génériques (`400`)."""
    prefixe = _prefixe_reserve(cle)
    if prefixe is not None:
        raise invalid_request(_PREFIXES_RESERVES[prefixe], cle=cle)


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


def _reglage(db: Session, cle: str, lus: Lus) -> Any:
    return valeur(db, cle) if lus is None else lus.get(cle)


def _reel_regle(
    db: Session,
    cle: str,
    repli: float,
    lus: Lus = None,
    *,
    admis: Callable[[Any], bool] = pourcentage_valide,
) -> float:
    """Réglage réel de `cle` — un pourcentage par défaut, un prix —, ou `repli` s'il n'est pas
    réglé.

    Une valeur non admise (`admis`, la règle que valide l'écriture) est refusée à l'écriture ;
    il ne peut en subsister qu'une écrite hors API. Elle est ignorée et journalisée plutôt
    qu'appliquée à un devis.
    """
    reglage = _reglage(db, cle, lus)
    if reglage is None:
        return repli
    if not admis(reglage):
        logger.warning("réglage réel non admis, repli", extra={"cle": cle})
        return repli
    return float(reglage)


def pourcentage_frais_gestion_defaut(db: Session, *, lus: Lus = None) -> float:
    """Frais de gestion par défaut, en % du montant total, frais compris (15.0 = 15 %) : la
    règle des frais de gestion sans règle enregistrée ni montant dans HubSpot — §15.39."""
    return _reel_regle(
        db, CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT, POURCENTAGE_FRAIS_GESTION_DEFAUT, lus
    )


def pourcentage_eco_participation_defaut(db: Session, *, lus: Lus = None) -> float:
    """Éco-participation par défaut, en % du montant total, frais compris (3.0 = 3 %) : la
    règle de l'éco-participation sans règle enregistrée ni montant dans HubSpot — §15.39."""
    return _reel_regle(
        db, CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT, POURCENTAGE_ECO_PARTICIPATION_DEFAUT, lus
    )


def pourcentage_acompte_defaut(db: Session, *, lus: Lus = None) -> float:
    """Acompte proposé par défaut, en % du montant total HT de l'étude (30.0 = 30 %) — GEN-18 :
    de 1 à 99, au centième (`pourcentage_acompte_valide`)."""
    return _reel_regle(
        db,
        CLE_POURCENTAGE_ACOMPTE_DEFAUT,
        POURCENTAGE_ACOMPTE_DEFAUT,
        lus,
        admis=pourcentage_acompte_valide,
    )


def prix_jeh_defaut(db: Session, *, lus: Lus = None) -> float:
    """Prix du JEH par défaut, en euros (450.0 = 450 €) — celui d'une phase dont le phasage ne
    donne pas le prix (PHA-04) : strictement positif, au centime (`prix_jeh_valide`)."""
    return _reel_regle(db, CLE_PRIX_JEH_DEFAUT, PRIX_JEH_DEFAUT, lus, admis=prix_jeh_valide)


def _entier_regle(
    db: Session, cle: str, defaut: int, valide: Callable[[Any], bool], lus: Lus = None
) -> int:
    """Un réglage entier, ou `defaut`. Une valeur non admise, écrite hors API, est ignorée et
    journalisée, comme un pourcentage."""
    reglage = _reglage(db, cle, lus)
    if reglage is None:
        return defaut
    if not valide(reglage):
        logger.warning("réglage entier non admis, repli", extra={"cle": cle})
        return defaut
    return int(reglage)


def duree_recette_intermediaire_semaines(db: Session, *, lus: Lus = None) -> int:
    """Durée de la recette d'un livrable intermédiaire, en semaines (GEN-13), repli sur 1."""
    return _entier_regle(
        db,
        CLE_DUREE_RECETTE_INTERMEDIAIRE_SEMAINES,
        DUREE_RECETTE_INTERMEDIAIRE_SEMAINES_DEFAUT,
        duree_recette_valide,
        lus,
    )


def duree_recette_finale_semaines(db: Session, *, lus: Lus = None) -> int:
    """Durée de la recette d'un livrable final, en semaines (GEN-13), repli sur 2."""
    return _entier_regle(
        db,
        CLE_DUREE_RECETTE_FINALE_SEMAINES,
        DUREE_RECETTE_FINALE_SEMAINES_DEFAUT,
        duree_recette_valide,
        lus,
    )


def delai_validite_proposition_jours(db: Session, *, lus: Lus = None) -> int:
    """Délai de validité d'une proposition commerciale, en jours, repli sur 30."""
    return _entier_regle(
        db,
        CLE_DELAI_VALIDITE_PROPOSITION_JOURS,
        DELAI_VALIDITE_PROPOSITION_JOURS_DEFAUT,
        delai_validite_valide,
        lus,
    )


def validite_signature_jours(db: Session, *, lus: Lus = None) -> int:
    """Validité d'une demande de signature, en jours, repli sur 30 (INT-12)."""
    return _entier_regle(
        db,
        CLE_SIGNATURE_VALIDITE_JOURS,
        SIGNATURE_VALIDITE_JOURS_DEFAUT,
        validite_signature_valide,
        lus,
    )


def rappel_expiration_jours(db: Session, *, lus: Lus = None) -> int:
    """Jours avant l'échéance où le rappel d'expiration est posté, repli sur 5 (INT-12)."""
    return _entier_regle(
        db,
        CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS,
        SIGNATURE_RAPPEL_EXPIRATION_JOURS_DEFAUT,
        rappel_expiration_valide,
        lus,
    )


def canal_alertes_slack(db: Session) -> str | None:
    """Canal Slack des alertes (INT-13), ou `None` : vide, absent ou inexploitable."""
    reglage = valeur(db, CLE_SLACK_CANAL_ALERTES)
    if reglage is None or reglage == "":
        return None
    if not canal_slack_valide(reglage):
        logger.warning(
            "canal Slack des alertes inexploitable", extra={"cle": CLE_SLACK_CANAL_ALERTES}
        )
        return None
    return str(reglage)


def modele_ia(db: Session) -> str:
    """Modèle du fournisseur d'IA à utiliser (INT-09), avec repli sur `MODELE_IA_DEFAUT`."""
    reglage = valeur(db, CLE_IA_MODELE)
    if reglage is None:
        return MODELE_IA_DEFAUT
    if not modele_ia_valide(reglage):
        logger.warning(
            "modèle d'IA inexploitable, repli sur le défaut", extra={"cle": CLE_IA_MODELE}
        )
        return MODELE_IA_DEFAUT
    return str(reglage)


def effort_ia(db: Session) -> str:
    """Effort du fournisseur d'IA à demander (ADM-04), avec repli sur `EFFORT_IA_DEFAUT`."""
    reglage = valeur(db, CLE_IA_EFFORT)
    if reglage is None:
        return EFFORT_IA_DEFAUT
    if not effort_ia_valide(reglage):
        logger.warning(
            "effort d'IA inexploitable, repli sur le défaut", extra={"cle": CLE_IA_EFFORT}
        )
        return EFFORT_IA_DEFAUT
    return str(reglage)


def adresse_signature_president(db: Session) -> str | None:
    """Adresse fixe à laquelle part la demande de signature du président (SIG-02), ou `None` :
    case décochée ou réglage absent, c'est celle de l'annuaire. Une valeur non admise, écrite hors
    API, est ignorée et journalisée."""
    reglage = valeur(db, CLE_SIGNATURE_ADRESSE_PRESIDENT)
    if reglage is None:
        return None
    if not adresse_president_valide(reglage):
        logger.warning(
            "adresse de signature du président inexploitable, ignorée",
            extra={"cle": CLE_SIGNATURE_ADRESSE_PRESIDENT},
        )
        return None
    return reglage["email"] if reglage["active"] else None


def modeles_ia_disponibles(db: Session) -> list[ModeleDisponible]:
    """Modèles proposés au réglage `ia.modele`, lus chez le fournisseur avec la clé enregistrée.

    Sans clé, le même refus que l'analyse (`cle_api_ia`). L'import du SDK est fait ici, comme
    dans `analyse_phasage.fournisseur_ia` : lister les paramètres ne doit pas le tirer.
    """
    from app.integrations.ia import claude

    return claude.lister_modeles(cle_api_ia(db))


def cle_api_ia(db: Session) -> str:
    """Clé API du fournisseur d'IA **en clair**, pour l'appel sortant qui en a besoin (INT-09).

    Le seul point du code qui déchiffre le secret. Absente ou illisible — secret
    d'infrastructure changé, ligne altérée —, l'action est refusée avec le message qui dit
    quoi faire : l'enregistrer de nouveau. Jamais de clé vide passée au fournisseur.
    """
    parametre = obtenir(
        db,
        CLE_IA_CLE_API,
        message="La clé API du fournisseur d'IA n'est pas enregistrée : "
        "un administrateur doit la renseigner dans les paramètres.",
    )
    clair = dechiffrer_enveloppe(parametre.valeur, chiffreur=_CHIFFREUR, lie_a=CLE_IA_CLE_API)
    if clair is None:
        logger.warning("clé API du fournisseur d'IA illisible", extra={"cle": CLE_IA_CLE_API})
        raise not_found(
            "La clé API du fournisseur d'IA est illisible : "
            "un administrateur doit l'enregistrer de nouveau dans les paramètres.",
            cle=CLE_IA_CLE_API,
        )
    return clair


def _valeur_a_stocker(cle: str, valeur: Any) -> Any:
    """Clé bien formée (`400`), valeur admise pour une clé connue (`422`), puis valeur **telle
    qu'elle doit être persistée** : chiffrée et liée à sa clé pour un secret (NFR-02)."""
    _valider_cle(cle)
    validateur = _VALIDATEURS.get(cle)
    if validateur is not None:
        validateur(cle, valeur)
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
    l'endroit unique par lequel `creer` et `definir` passent : une rotation de clé ne doit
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


def creer(
    db: Session,
    *,
    cle: str,
    valeur: Any,
    principal: Principal,
    request: Any = None,
) -> Parametre:
    """Crée un paramètre **qui n'existe pas encore** — `409` sinon, sans rien écraser (ADM-04).

    Pendant strict de `definir` pour l'écran de création : deux administrateurs créant la même
    clé en même temps ne doivent pas s'écraser l'un l'autre. Le contrôle préalable donne un
    message précis ; la clé primaire tranche la course que ce contrôle laisse passer.
    Journalisé comme une écriture de paramètre (`parametre.modification`, `creation: true`).
    """
    _refuser_cle_reservee(cle)
    a_stocker = _valeur_a_stocker(cle, valeur)
    if db.get(Parametre, cle) is not None:
        raise conflict("Un paramètre porte déjà cette clé.", cle=cle)

    parametre = Parametre(cle=cle, valeur=a_stocker)
    db.add(parametre)
    with conflit_si_doublon("Un paramètre porte déjà cette clé.", cle=cle):
        db.flush()

    _journaliser(
        db, principal, cle=cle, creation=True, ancienne=None, valeur=a_stocker, request=request
    )
    return parametre


def definir(
    db: Session,
    *,
    cle: str,
    valeur: Any,
    principal: Principal,
    request: Any = None,
) -> Parametre:
    """Crée ou met à jour un paramètre, et journalise le changement.

    L'audit conserve l'ancienne et la nouvelle valeur (rédigées par `audit.rediger`) : un
    paramètre modifie le comportement du système, savoir qui l'a changé et depuis quoi est
    ce qui rend un incident diagnosticable.

    Une clé de `_VALIDATEURS` dont la valeur n'est pas admise est refusée en `422` **avant**
    toute écriture : ni ligne, ni entrée d'audit. Un secret est chiffré au même moment : la
    valeur en clair ne traverse jamais la ligne ni le journal (NFR-02).

    Une clé réservée est refusée (`400`) : son propriétaire l'écrit par `definir_reservee`.
    """
    _refuser_cle_reservee(cle)
    return _ecrire(db, cle=cle, valeur=valeur, principal=principal, request=request)


def definir_reservee(
    db: Session,
    *,
    cle: str,
    valeur: Any,
    principal: Principal,
    request: Any = None,
) -> Parametre:
    """`definir` pour le module propriétaire d'un préfixe réservé, qui a validé la valeur.

    Une clé hors de tout préfixe réservé est une erreur de programmation, pas une saisie : elle
    lève `ValueError` plutôt que de laisser une coquille contourner la réservation.
    """
    _exiger_reservee(cle)
    return _ecrire(db, cle=cle, valeur=valeur, principal=principal, request=request)


def _exiger_reservee(cle: str) -> None:
    if _prefixe_reserve(cle) is None:
        raise ValueError(f"« {cle} » n'est couverte par aucun préfixe réservé.")


def supprimer_reservee(db: Session, *, cle: str, principal: Principal, request: Any = None) -> None:
    """Supprime le réglage d'une clé réservée, que son propriétaire ramène ainsi à son défaut.

    Journalisée comme une écriture (`valeur_apres: null`) ; une clé déjà absente ne laisse ni
    écriture ni entrée d'audit.
    """
    _exiger_reservee(cle)
    parametre = db.get(Parametre, cle)
    if parametre is None:
        return
    ancienne = parametre.valeur
    db.delete(parametre)
    db.flush()
    _journaliser(
        db, principal, cle=cle, creation=False, ancienne=ancienne, valeur=None, request=request
    )


def _ecrire(db: Session, *, cle: str, valeur: Any, principal: Principal, request: Any) -> Parametre:
    """Écriture commune de `definir` et `definir_reservee`, audit compris."""
    a_stocker = _valeur_a_stocker(cle, valeur)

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
