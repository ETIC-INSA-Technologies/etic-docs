"""Machine à états des statuts de document — DATA-03, INT-06 (`DATABASE.md` §6).

Répartition des responsabilités, volontaire et stricte :

- **la base garantit le domaine de valeurs** (`CHECK (statut IN (...))` sur `documents`) ;
- **l'application garantit les transitions** — c'est ce module, et lui seul ;
- la base lie aussi le statut `signe` à sa date (`ck_documents_signe_le`), que pose `signe_le`.

```
brouillon ──► envoye ──► signe              (voie manuelle, TRANSITIONS)
brouillon ──► envoye ──► signe | brouillon  (voie de la signature, TRANSITIONS_SIGNATURE)
```

Deux voies, deux tables, **une seule écriture** (`appliquer`). **La voie manuelle**
(`PATCH /documents/{id}/statut`) : toute transition non listée dans `TRANSITIONS` est **rejetée**
(`invalid_status_transition`, 409), et il n'existe pas de retour arrière — un document signé ne
redevient pas un brouillon, sans quoi le statut cesserait d'être une preuve de l'état
contractuel réel (INT-06). **La voie automatique** du service de signature
(`TRANSITIONS_SIGNATURE`) : l'envoi fait passer le brouillon à `envoye` ; le document envoyé
passe à `signe` quand le prestataire le dit, ou revient en `brouillon` sur un refus, une
expiration ou une annulation. Ce retour n'est ouvert qu'à elle : à la main, un document envoyé
ne redevient pas brouillon. Tant qu'un dossier de signature est ouvert, la voie manuelle est
fermée au document (`documents.changer_statut`, `409 signature_en_cours` ;
`transitions_possibles(..., en_signature=True)` est vide).

**Extension sans refonte** — les statuts sont extensibles (DATA-03). Ajouter un statut tient en
trois gestes, aucun n'étant une refonte :

1. ajouter la valeur à `STATUTS_DOCUMENT` (`core/constants.py`) ;
2. migrer le `CHECK` de `documents.statut` (`DATABASE.md` §6) ;
3. ajouter **une ligne** à `TRANSITIONS` ci-dessous, et l'origine correspondante dans les
   ensembles d'arrivée des autres statuts si le nouveau statut est atteignable.

Le garde-fou `_verifier_coherence_du_module()` refuse le démarrage si l'un des trois est
oublié : une machine à états désynchronisée du `CHECK` produirait des 500 en production.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Final, Literal

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.constants import STATUTS_DOCUMENT
from app.core.errors import CODE_INVALID_STATUS_TRANSITION, AppError, invalid_request
from app.core.horloge import date_a_paris, maintenant
from app.core.libelles import STATUTS_DOCUMENT as STATUTS_DOCUMENT_LIBELLES
from app.models import Document

STATUT_BROUILLON: Final[str] = "brouillon"
STATUT_ENVOYE: Final[str] = "envoye"
STATUT_SIGNE: Final[str] = "signe"

#: Statut d'un document nouvellement créé par ETIC Docs.
#:
#: Il ne sert **pas** de repli à l'import : le statut d'un document importé est choisi
#: obligatoirement par l'utilisateur, sans présélection (ADM-02, §8.2).
STATUT_INITIAL: Final[str] = STATUT_BROUILLON

#: LA table des transitions autorisées : statut courant → statuts d'arrivée admissibles.
#: Un ensemble vide signifie « état terminal ».
TRANSITIONS: Final[dict[str, frozenset[str]]] = {
    STATUT_BROUILLON: frozenset({STATUT_ENVOYE}),
    STATUT_ENVOYE: frozenset({STATUT_SIGNE}),
    STATUT_SIGNE: frozenset(),
}

#: Transitions de la **voie automatique**, réservées au service de signature : l'envoi d'un
#: brouillon ; puis le document envoyé est signé, ou revient en brouillon (refus, expiration,
#: annulation). Un statut absent n'a aucune transition automatique.
TRANSITIONS_SIGNATURE: Final[dict[str, frozenset[str]]] = {
    STATUT_BROUILLON: frozenset({STATUT_ENVOYE}),
    STATUT_ENVOYE: frozenset({STATUT_SIGNE, STATUT_BROUILLON}),
}

#: Voie d'une transition : `manuelle` (`PATCH /documents/{id}/statut`) ou `signature` (service
#: de signature électronique).
Voie = Literal["manuelle", "signature"]
VOIE_MANUELLE: Final[Voie] = "manuelle"
VOIE_SIGNATURE: Final[Voie] = "signature"
_TABLES: Final[dict[Voie, dict[str, frozenset[str]]]] = {
    VOIE_MANUELLE: TRANSITIONS,
    VOIE_SIGNATURE: TRANSITIONS_SIGNATURE,
}


def _verifier_coherence_du_module() -> None:
    """La machine à états couvre exactement le domaine de valeurs de la base."""
    connus = set(STATUTS_DOCUMENT)
    if set(TRANSITIONS) != connus:
        raise RuntimeError(
            "DATA-03 : la machine à états ne couvre pas exactement STATUTS_DOCUMENT — "
            f"attendu {sorted(connus)}, obtenu {sorted(TRANSITIONS)}. Voir DATABASE.md §6."
        )
    for depuis, arrivees in (*TRANSITIONS.items(), *TRANSITIONS_SIGNATURE.items()):
        if depuis not in connus:
            raise RuntimeError(f"DATA-03 : statut de départ « {depuis} » absent du CHECK.")
        inconnues = arrivees - connus
        if inconnues:
            raise RuntimeError(
                f"DATA-03 : transitions depuis « {depuis} » vers des statuts absents du "
                f"CHECK de la base : {sorted(inconnues)}."
            )
    if set(STATUTS_DOCUMENT_LIBELLES) != connus:
        raise RuntimeError("DATA-03 : les libellés d'affichage ne couvrent pas tous les statuts.")


_verifier_coherence_du_module()


def statut_connu(statut: object) -> bool:
    """Vrai si `statut` appartient au domaine de valeurs de la base."""
    return isinstance(statut, str) and statut in TRANSITIONS


def statut_initial() -> str:
    """Statut d'un document créé par ETIC Docs (`brouillon`)."""
    return STATUT_INITIAL


def signe_le(statut: str, horodatage: datetime | None = None) -> date | None:
    """Date de signature d'un document qui **arrive** au statut `statut` (§15.16) : `None`
    hors `signe`.

    - `horodatage` donné — celui du fournisseur de signature (`DossierSignature.horodatage`),
      voie automatique : la date **réelle**, date civile à Paris de cet instant ;
    - sinon — voie manuelle (`PATCH /documents/{id}/statut`) : la date du jour (UTC),
      **présumée**, celle où ETIC Docs apprend la signature, pas celle que porte le document.

    L'import d'un document déjà signé ne passe pas par ici : sa date est saisie
    (`services/documents.py::_verifier_signe_le`).

    Le service de signature passe l'instant de la dernière signature
    (`services/signature/suivi.py::horodatage_signature`, SIG-06).
    """
    if statut != STATUT_SIGNE:
        return None
    return maintenant().date() if horodatage is None else date_a_paris(horodatage)


def transitions_possibles(depuis: str, *, en_signature: bool) -> tuple[str, ...]:
    """Statuts atteignables **à la main** depuis `depuis`, triés — vide si l'état est terminal,
    ou si le document est en cours de signature électronique (`en_signature`, SIG-10)."""
    exiger_statut_connu(depuis, champ="statut")
    return () if en_signature else tuple(sorted(TRANSITIONS[depuis]))


def transition_autorisee(*, depuis: str, vers: str, voie: Voie) -> bool:
    """Vrai si la voie `voie` admet `depuis` → `vers`. Ne lève pas : le service de signature, qui
    applique un statut relu chez le prestataire, constate qu'une transition n'a plus lieu d'être
    (document déjà revenu) sans en faire une erreur (`services/signature/suivi.py::clore`)."""
    return vers in _TABLES[voie].get(depuis, frozenset())


def appliquer(
    db: Session,
    *,
    document_id: int,
    depuis: str,
    vers: str,
    voie: Voie,
    horodatage: datetime | None = None,
) -> bool:
    """**La** écriture d'une transition de statut, pour les deux voies.

    La transition est vérifiée dans la table de sa voie — voie manuelle : `verifier_transition`
    (400, 409) ; voie de la signature : `refus_transition` (409) —, puis écrite par une mise à
    jour **conditionnelle** (`UPDATE … WHERE id = :id AND statut = :depuis`), avec la date de
    signature (`signe_le`, `horodatage` du prestataire s'il est donné).

    Rend `False` si aucune ligne n'a changé : le statut n'est plus `depuis` (requête concurrente).
    L'appelant refuse alors avec son propre message ; rien n'est écrit.
    """
    if voie == VOIE_MANUELLE:
        verifier_transition(depuis=depuis, vers=vers)
    elif not transition_autorisee(depuis=depuis, vers=vers, voie=voie):
        raise refus_transition(depuis=depuis, vers=vers)
    resultat = db.execute(
        update(Document)
        .where(Document.id == document_id, Document.statut == depuis)
        .values(statut=vers, signe_le=signe_le(vers, horodatage))
    )
    return resultat.rowcount == 1  # type: ignore[attr-defined]


def exiger_statut_connu(statut: object, *, champ: str = "statut") -> str:
    """Un statut hors domaine est une donnée invalide (400), pas un conflit d'état.

    Utilisée aussi pour valider un **filtre** de recherche : une faute de frappe doit être
    signalée, pas silencieusement transformée en « aucun résultat ».
    """
    if not statut_connu(statut):
        raise invalid_request(
            f"Statut de document inconnu : « {statut} ».",
            **{champ: statut, "statuts_attendus": list(STATUTS_DOCUMENT)},
        )
    return str(statut)


def verifier_transition(*, depuis: str, vers: str) -> str:
    """Autorise la transition `depuis` → `vers`, ou lève (DATA-03).

    - statut hors domaine → 400 (donnée invalide) ;
    - transition non listée → `AppError("invalid_status_transition", 409)`.

    Une transition « sur place » (`depuis == vers`) est **rejetée** : elle n'apparaît pas
    dans `TRANSITIONS`, et l'accepter en silence produirait une entrée d'audit
    `document.statut` sans changement réel (NFR-04).

    Retourne le statut d'arrivée, pour que l'appelant écrive
    `document.statut = verifier_transition(...)` — la vérification ne peut alors pas être
    oubliée en chemin.
    """
    origine = exiger_statut_connu(depuis, champ="statut_actuel")
    arrivee = exiger_statut_connu(vers, champ="statut_demande")

    if arrivee not in transitions_possibles(origine, en_signature=False):
        raise refus_transition(depuis=origine, vers=arrivee)
    return arrivee


def refus_transition(*, depuis: str, vers: str, prefixe: str = "") -> AppError:
    """`invalid_status_transition` (409) de `depuis` vers `vers`, statuts supposés connus.

    Exposée pour le cas où la transition, admissible à la lecture, ne l'est plus à l'écriture
    parce qu'une requête concurrente a changé le statut entre-temps (`documents.changer_statut`) :
    même code et mêmes détails, calculés sur le statut **réel**.
    """
    possibles = list(transitions_possibles(depuis, en_signature=False))
    detail = (
        f"depuis « {STATUTS_DOCUMENT_LIBELLES[depuis]} », seul(s) « "
        + " », « ".join(STATUTS_DOCUMENT_LIBELLES[s] for s in possibles)
        + " » est/sont possible(s)."
        if possibles
        else f"« {STATUTS_DOCUMENT_LIBELLES[depuis]} » est un état final."
    )
    return AppError(
        CODE_INVALID_STATUS_TRANSITION,
        f"{prefixe}Transition de statut refusée : « {STATUTS_DOCUMENT_LIBELLES[depuis]} » → "
        f"« {STATUTS_DOCUMENT_LIBELLES[vers]} » — {detail}",
        409,
        details={
            "statut_actuel": depuis,
            "statut_demande": vers,
            "transitions_possibles": possibles,
        },
    )
