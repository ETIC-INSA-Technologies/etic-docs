"""Paramètres applicatifs persistés — ADM-04 (`DATABASE.md` §4.8).

Table à clé naturelle, valeur JSON libre : « extensible au fil du développement » (ADM-04)
signifie qu'ajouter un paramètre ne doit demander ni migration ni changement de contrat.

Le critère d'acceptation d'ADM-04 est explicite — « valeur relue après redémarrage de
l'application » : la valeur vit en base, jamais dans un cache mémoire du processus.

Valeur libre **sauf** pour les clés que le code consomme et dont les valeurs admises sont
connues (`_VALIDATEURS`) : celles-là sont validées **à l'écriture** (`422`). Accepter des frais
de gestion négatifs — qui se retrancheraient du devis au lieu de s'y ajouter — c'est laisser
croire à un réglage qui n'a pas l'effet attendu.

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

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import Principal
from app.core.chiffrement import Chiffreur, dechiffrer_enveloppe, enveloppe, est_enveloppe
from app.core.db import conflit_si_doublon
from app.core.errors import champ_refuse, conflict, invalid_request, not_found
from app.models import Parametre
from app.services import audit

logger = logging.getLogger(__name__)

#: Seuil de fraîcheur du JSON d'étude, en heures (MET-08) — lu par
#: `services/etudes_json.py::seuil_fraicheur_secondes`, repli sur 24 h s'il est absent.
CLE_SEUIL_FRAICHEUR_HEURES: Final[str] = "seuil.fraicheur_heures"

#: Montants par défaut de frais de gestion et d'éco-participation (ADM-04, §5.4.4) — appliqués
#: quand la transaction HubSpot ne porte pas la propriété. **Euros**, comme le bloc
#: `transaction` du JSON d'étude : 200 pour 200 €. Les frais sont négociés au cas par cas et
#: ne sont **jamais** des taux (décision §15.8, amendée le 2026-09-23). Lus par
#: `montant_frais_gestion_defaut` et `montant_eco_participation_defaut`, sans valeur inventée
#: quand la clé manque.
CLE_MONTANT_FRAIS_GESTION_DEFAUT: Final[str] = "montant.frais_gestion_defaut"
CLE_MONTANT_ECO_PARTICIPATION_DEFAUT: Final[str] = "montant.eco_participation_defaut"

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

#: Clés en `snake_case`, éventuellement pointées (`montant.frais_gestion_defaut`). Pour que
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


def montant_valide(valeur: Any) -> bool:
    """Montant en euros, fini et positif ou nul. `True` n'est pas un nombre ici."""
    return (
        isinstance(valeur, (int, float))
        and not isinstance(valeur, bool)
        and math.isfinite(valeur)
        and valeur >= 0
    )


def _valider_montant(cle: str, valeur: Any) -> None:
    """Un montant négatif est refusé (ADM-04) : des frais négatifs allégeraient le devis.

    Pas de borne haute : les frais sont **négociés au cas par cas** (décision §15.8, amendée
    le 2026-09-23), et aucun plafond ne se déduit d'une étude à l'autre. Zéro reste un réglage
    licite — une étude sans frais de gestion.

    `null` **efface** le réglage : retour à « aucun montant par défaut », que les accesseurs
    lisent comme une clé jamais réglée. Ce n'est pas zéro : sans montant, la génération refuse
    la donnée manquante ; à zéro, elle appliquerait zéro euro sans rien dire.
    """
    if valeur is None:
        return
    if not montant_valide(valeur):
        raise champ_refuse(
            "valeur",
            "Ce montant se règle en euros, positif ou nul : 200 pour 200 €.",
            type_=_VALEUR_NON_ADMISE,
            cle=cle,
            minimum=0,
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
    CLE_MONTANT_FRAIS_GESTION_DEFAUT: _valider_montant,
    CLE_MONTANT_ECO_PARTICIPATION_DEFAUT: _valider_montant,
    CLE_IA_CLE_API: _valider_cle_api,
    CLE_IA_MODELE: _valider_modele_ia,
}


def lister(db: Session) -> Sequence[Parametre]:
    """Tous les paramètres, triés par clé."""
    return db.execute(select(Parametre).order_by(Parametre.cle)).scalars().all()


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


def _montant_defaut(db: Session, cle: str) -> float | None:
    """Montant réglé pour `cle`, ou `None` : ni valeur inventée, ni traitement interrompu.

    Une valeur non admise est refusée à l'écriture ; il ne peut en subsister qu'une écrite
    hors API. Elle est ignorée et journalisée plutôt qu'appliquée à un devis.
    """
    reglage = valeur(db, cle)
    if reglage is None:
        return None
    if not montant_valide(reglage):
        logger.warning("montant par défaut non admis, ignoré", extra={"cle": cle})
        return None
    return float(reglage)


def montant_frais_gestion_defaut(db: Session) -> float | None:
    """Montant de frais de gestion par défaut, en euros (200.0 = 200 €), ou `None` (§5.4.4).

    S'applique quand la transaction HubSpot ne porte pas la propriété. `None` — clé jamais
    réglée — laisse le montant vide dans le JSON d'étude : c'est à la génération de refuser une
    donnée manquante, pas à ce service d'inventer des frais.
    """
    return _montant_defaut(db, CLE_MONTANT_FRAIS_GESTION_DEFAUT)


def montant_eco_participation_defaut(db: Session) -> float | None:
    """Montant d'éco-participation par défaut, en euros (5.0 = 5 €), ou `None` (§5.4.4)."""
    return _montant_defaut(db, CLE_MONTANT_ECO_PARTICIPATION_DEFAUT)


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
    """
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
