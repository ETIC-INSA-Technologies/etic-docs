"""Machine à états des statuts de document — DATA-03, INT-06 (`DATABASE.md` §6).

Répartition des responsabilités, volontaire et stricte :

- **la base garantit le domaine de valeurs** (`CHECK (statut IN (...))` sur `documents`) ;
- **l'application garantit les transitions** — c'est ce module, et lui seul.

```
brouillon ──► envoye ──► signe
```

Toute transition non listée dans `TRANSITIONS` est **rejetée** (`invalid_status_transition`,
409). Il n'existe pas de retour arrière : un document signé ne redevient pas un brouillon,
sans quoi le statut cesserait d'être une preuve de l'état contractuel réel (INT-06).

**Extension sans refonte** — le point ouvert §15.3 du cahier (statut des documents importés,
ADM-02) ajoutera vraisemblablement un statut `importe`. La procédure tient en trois gestes,
aucun n'étant une refonte :

1. ajouter la valeur à `STATUTS_DOCUMENT` (`core/constants.py`) ;
2. migrer le `CHECK` de `documents.statut` (`DATABASE.md` §6) ;
3. ajouter **une ligne** à `TRANSITIONS` ci-dessous, et l'origine correspondante dans les
   ensembles d'arrivée des autres statuts si le nouveau statut est atteignable.

Le garde-fou `_verifier_coherence_du_module()` refuse le démarrage si l'un des trois est
oublié : une machine à états désynchronisée du `CHECK` produirait des 500 en production.
"""

from __future__ import annotations

from typing import Final

from app.core.constants import STATUTS_DOCUMENT
from app.core.errors import CODE_INVALID_STATUS_TRANSITION, AppError, invalid_request

STATUT_BROUILLON: Final[str] = "brouillon"
STATUT_ENVOYE: Final[str] = "envoye"
STATUT_SIGNE: Final[str] = "signe"

#: Statut d'un document nouvellement créé par ETIC Docs, et repli du statut à l'import.
#:
#: Le statut « métier » des documents **importés** reste ouvert (§15.3, statut dédié `importe`
#: ou réutilisation de `brouillon`/`signe` selon la nature déclarée). Il est **paramétrable**
#: — `services/documents.py::CLE_STATUT_IMPORT` — plutôt que bloquant : l'import fonctionne,
#: et le jour où la question est tranchée, la décision remplace le paramètre.
STATUT_INITIAL: Final[str] = STATUT_BROUILLON

#: LA table des transitions autorisées : statut courant → statuts d'arrivée admissibles.
#: Un ensemble vide signifie « état terminal ».
TRANSITIONS: Final[dict[str, frozenset[str]]] = {
    STATUT_BROUILLON: frozenset({STATUT_ENVOYE}),
    STATUT_ENVOYE: frozenset({STATUT_SIGNE}),
    STATUT_SIGNE: frozenset(),
}

#: Libellés accentués pour l'affichage. Les valeurs **stockées** restent en ASCII sans
#: accent (`DATABASE.md` §2) ; l'accentuation est une affaire de présentation.
LIBELLES_STATUT: Final[dict[str, str]] = {
    STATUT_BROUILLON: "brouillon",
    STATUT_ENVOYE: "envoyé",
    STATUT_SIGNE: "signé",
}


def _verifier_coherence_du_module() -> None:
    """La machine à états couvre exactement le domaine de valeurs de la base."""
    connus = set(STATUTS_DOCUMENT)
    if set(TRANSITIONS) != connus:
        raise RuntimeError(
            "DATA-03 : la machine à états ne couvre pas exactement STATUTS_DOCUMENT — "
            f"attendu {sorted(connus)}, obtenu {sorted(TRANSITIONS)}. Voir DATABASE.md §6."
        )
    for depuis, arrivees in TRANSITIONS.items():
        inconnues = arrivees - connus
        if inconnues:
            raise RuntimeError(
                f"DATA-03 : transitions depuis « {depuis} » vers des statuts absents du "
                f"CHECK de la base : {sorted(inconnues)}."
            )
    if set(LIBELLES_STATUT) != connus:
        raise RuntimeError("DATA-03 : les libellés d'affichage ne couvrent pas tous les statuts.")


_verifier_coherence_du_module()


def statut_connu(statut: object) -> bool:
    """Vrai si `statut` appartient au domaine de valeurs de la base."""
    return isinstance(statut, str) and statut in TRANSITIONS


def statut_initial() -> str:
    """Statut d'un document créé par ETIC Docs (`brouillon`)."""
    return STATUT_INITIAL


def transitions_possibles(depuis: str) -> tuple[str, ...]:
    """Statuts atteignables depuis `depuis`, triés — vide si l'état est terminal."""
    exiger_statut_connu(depuis, champ="statut")
    return tuple(sorted(TRANSITIONS[depuis]))


def transition_autorisee(*, depuis: str, vers: str) -> bool:
    """Vrai si la transition `depuis` → `vers` est admissible. Ne lève pas."""
    return statut_connu(depuis) and statut_connu(vers) and vers in TRANSITIONS[depuis]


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

    if arrivee not in TRANSITIONS[origine]:
        raise refus_transition(depuis=origine, vers=arrivee)
    return arrivee


def refus_transition(*, depuis: str, vers: str, prefixe: str = "") -> AppError:
    """`invalid_status_transition` (409) de `depuis` vers `vers`, statuts supposés connus.

    Exposée pour le cas où la transition, admissible à la lecture, ne l'est plus à l'écriture
    parce qu'une requête concurrente a changé le statut entre-temps (`documents.changer_statut`) :
    même code et mêmes détails, calculés sur le statut **réel**.
    """
    possibles = sorted(TRANSITIONS[depuis])
    detail = (
        f"depuis « {LIBELLES_STATUT[depuis]} », seul(s) « "
        + " », « ".join(LIBELLES_STATUT[s] for s in possibles)
        + " » est/sont possible(s)."
        if possibles
        else f"« {LIBELLES_STATUT[depuis]} » est un état final."
    )
    return AppError(
        CODE_INVALID_STATUS_TRANSITION,
        f"{prefixe}Transition de statut refusée : « {LIBELLES_STATUT[depuis]} » → "
        f"« {LIBELLES_STATUT[vers]} » — {detail}",
        409,
        details={
            "statut_actuel": depuis,
            "statut_demande": vers,
            "transitions_possibles": possibles,
        },
    )
