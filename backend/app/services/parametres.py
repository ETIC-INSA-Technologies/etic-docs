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
restitué en clair — ni par l'API, ni par le journal d'audit, ni par les logs. Seuls ses
premiers caractères s'affichent. Son clair ne se relit que par son accesseur (`cle_api_ia`),
pour l'appel sortant qui en a besoin.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Callable, Sequence
from typing import Any, Final

from sqlalchemy import not_, or_, select
from sqlalchemy.orm import Session

from app.auth.deps import Principal
from app.core.chiffrement import Chiffreur, dechiffrer_enveloppe, enveloppe, est_enveloppe
from app.core.db import conflit_si_doublon
from app.core.errors import champ_refuse, conflict, invalid_request, not_found
from app.integrations.ia.base import ModeleDisponible
from app.models import Parametre
from app.services import audit

logger = logging.getLogger(__name__)

#: Seuil de fraîcheur du JSON d'étude, en heures (MET-08) — lu par
#: `services/etudes_json.py::seuil_fraicheur_secondes`, repli sur 24 h s'il est absent.
CLE_SEUIL_FRAICHEUR_HEURES: Final[str] = "seuil.fraicheur_heures"

#: Pourcentages par défaut des frais de gestion et de l'éco-participation (ADM-04, §5.4.4),
#: **du prix total signé** de l'étude, frais compris : 15 pour 15 %. Le JSON d'étude porte, lui,
#: des **montants** en euros, que ces pourcentages servent à calculer quand ni la carte ni la
#: transaction HubSpot n'en fixent un (décision §15.8, amendée le 2026-10-04). Lus par
#: `pourcentage_frais_gestion_defaut` et `pourcentage_eco_participation_defaut`, avec repli sur
#: les valeurs usuelles ci-dessous — que le seed pose pour qu'elles soient visibles.
CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT: Final[str] = "pourcentage.frais_gestion_defaut"
CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT: Final[str] = "pourcentage.eco_participation_defaut"
POURCENTAGE_FRAIS_GESTION_DEFAUT: Final[float] = 15.0
POURCENTAGE_ECO_PARTICIPATION_DEFAUT: Final[float] = 3.0

#: Clé API du fournisseur d'IA (ADM-04, INT-09) : **secret**, chiffré au repos, en écriture
#: seule (NFR-02). Lue par `cle_api_ia`, jamais par `valeur`.
CLE_IA_CLE_API: Final[str] = "ia.cle_api"

#: Modèle du fournisseur d'IA (ADM-04, INT-09) — lu par `modele_ia`, repli sur
#: `MODELE_IA_DEFAUT` s'il est absent.
CLE_IA_MODELE: Final[str] = "ia.modele"

#: Modèle utilisé à défaut de réglage. Le seed le pose pour qu'il soit visible et modifiable
#: sans en changer l'effet (`seeds/seed.py`).
MODELE_IA_DEFAUT: Final[str] = "claude-opus-5"

#: Contexte HKDF des secrets d'intégration : **distinct** de celui des jetons de session
#: (`auth/session.py`), pour que la même clé d'infrastructure donne deux clés de chiffrement.
_CONTEXTE_SECRETS: Final[bytes] = b"eticdocs/parametres/secrets/v1"
_CHIFFREUR: Final[Chiffreur] = Chiffreur(contexte=_CONTEXTE_SECRETS, prefixe="v1.")

#: Clés dont la valeur est un secret : chiffrée à l'écriture, liée à sa clé, jamais restituée.
_CLES_SECRETES: Final[frozenset[str]] = frozenset({CLE_IA_CLE_API})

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

    100 % est exclu : des frais égaux au prix total signé ne laisseraient rien aux phases, et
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


#: Bornes d'une clé API : assez longue pour en être une, assez courte pour qu'un fichier collé
#: par mégarde dans le champ soit refusé plutôt que chiffré et stocké.
_LONGUEUR_MIN_CLE_API: Final[int] = 16
_LONGUEUR_MAX_CLE_API: Final[int] = 500


def _valider_cle_api(cle: str, valeur: Any) -> None:
    """Une clé API est une chaîne, jamais l'aperçu que l'écran vient d'afficher.

    Le champ étant en écriture seule, l'écran renvoie un aperçu là où il afficherait une
    valeur : l'accepter effacerait la clé enregistrée par sa propre représentation. Le refus
    ne cite **jamais** la valeur soumise, qui finirait dans les `details` de la réponse.
    """
    if not isinstance(valeur, str) or not (
        _LONGUEUR_MIN_CLE_API <= len(valeur.strip()) <= _LONGUEUR_MAX_CLE_API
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


#: Clés consommées par le code, avec la validation de leur valeur. Toute autre clé reste libre
#: (ADM-04 : « extensible au fil du développement »).
_VALIDATEURS: Final[dict[str, Callable[[str, Any], None]]] = {
    CLE_SEUIL_FRAICHEUR_HEURES: _valider_seuil_fraicheur,
    CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT: _valider_pourcentage,
    CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT: _valider_pourcentage,
    CLE_IA_CLE_API: _valider_cle_api,
    CLE_IA_MODELE: _valider_modele_ia,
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


# --- Accès typés des paramètres que le code consomme (ADM-04) -------------------------------


def _pourcentage_defaut(db: Session, cle: str, repli: float) -> float:
    """Pourcentage réglé pour `cle`, ou `repli` s'il n'est pas réglé.

    Une valeur non admise est refusée à l'écriture ; il ne peut en subsister qu'une écrite
    hors API. Elle est ignorée et journalisée plutôt qu'appliquée à un devis.
    """
    reglage = valeur(db, cle)
    if reglage is None:
        return repli
    if not pourcentage_valide(reglage):
        logger.warning("pourcentage par défaut non admis, repli", extra={"cle": cle})
        return repli
    return float(reglage)


def pourcentage_frais_gestion_defaut(db: Session) -> float:
    """Frais de gestion par défaut, en % du prix total signé (15.0 = 15 %) — §5.4.4."""
    return _pourcentage_defaut(
        db, CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT, POURCENTAGE_FRAIS_GESTION_DEFAUT
    )


def pourcentage_eco_participation_defaut(db: Session) -> float:
    """Éco-participation par défaut, en % du prix total signé (3.0 = 3 %) — §5.4.4."""
    return _pourcentage_defaut(
        db, CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT, POURCENTAGE_ECO_PARTICIPATION_DEFAUT
    )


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
        return enveloppe(str(valeur).strip(), chiffreur=_CHIFFREUR, lie_a=cle)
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
    if _prefixe_reserve(cle) is None:
        raise ValueError(f"« {cle} » n'est couverte par aucun préfixe réservé.")
    return _ecrire(db, cle=cle, valeur=valeur, principal=principal, request=request)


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
