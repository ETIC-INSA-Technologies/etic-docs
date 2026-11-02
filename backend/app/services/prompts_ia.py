"""Prompts IA — textes donnés au fournisseur d'IA, réglables par un administrateur (ADM-04).

Un **registre** (`PROMPTS`) déclare chaque texte que l'application envoie à une IA : l'analyse
qui l'emploie, le champ de `Consignes` qu'il remplit, ce qu'il est, et son texte par défaut,
celui du code (`integrations/ia/prompt.py`). Une analyse s'y inscrit par `_textes`, et lit ses
consignes en vigueur par `consignes` ; l'admin les affiche toutes, sans rien connaître de chacune.

- **stockage** dans `parametres`, une clé par texte (`ia.prompt.<analyse>.<champ>`) — aucune
  migration. Une clé absente vaut le défaut : sans réglage, rien ne change, et une
  **réinitialisation** supprime la ligne plutôt que d'y recopier le défaut, pour qu'un défaut
  amélioré dans le code s'applique de lui-même aux textes que personne n'a modifiés ;
- **clés réservées** : le préfixe `ia.prompt.` appartient à ce module
  (`parametres.reserver_prefixe`) — la page générique des paramètres ne les liste ni ne les écrit ;
- **lecture à chaque analyse** (`consignes`), en une requête : aucune mise en vigueur à
  orchestrer, une modification vaut pour la prochaine analyse lancée ;
- **journalisation** de chaque écriture et réinitialisation (`parametre.modification`), avec
  l'ancien et le nouveau texte : un prompt change le comportement de l'IA, savoir qui l'a
  changé et depuis quoi est ce qui rend une extraction dégradée diagnosticable.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from typing import Any, Final

from sqlalchemy.orm import Session

from app.auth.deps import Principal
from app.core.errors import champ_refuse, not_found
from app.integrations.ia import prompt
from app.integrations.ia.base import Consignes
from app.services import parametres

_PREFIXE: Final[str] = "ia.prompt."
parametres.reserver_prefixe(
    _PREFIXE, message="Ce réglage se modifie dans l'onglet Prompts IA des paramètres."
)

_TYPE_VALEUR_NON_ADMISE: Final[str] = "valeur_non_admise"

ANALYSE_PHASAGE: Final[str] = "phasage"


@dataclass(frozen=True, slots=True)
class PromptIA:
    """Un texte du registre : le champ `champ` des consignes de l'analyse `analyse`. `groupe`
    nomme cette analyse à l'écran."""

    analyse: str
    champ: str
    groupe: str
    libelle: str
    description: str
    defaut: str

    @property
    def cle(self) -> str:
        return cle(self.analyse, self.champ)


@dataclass(frozen=True, slots=True)
class EtatPromptIA(PromptIA):
    """Un texte du registre et sa valeur en vigueur. `modifie` : un réglage remplace le défaut."""

    valeur: str
    modifie: bool


def cle(analyse: str, champ: str) -> str:
    """Clé de réglage d'un texte."""
    return f"{_PREFIXE}{analyse}.{champ}"


def _textes(
    analyse: str, groupe: str, defauts: Consignes, textes: Mapping[str, tuple[str, str]]
) -> tuple[PromptIA, ...]:
    """Les entrées d'une analyse : un texte par champ de `Consignes`, `(libellé, description)`."""
    return tuple(
        PromptIA(analyse, champ, groupe, *textes[champ], getattr(defauts, champ))
        for champ in (f.name for f in fields(Consignes))
    )


#: Le registre, dans l'ordre d'affichage.
PROMPTS: Final[tuple[PromptIA, ...]] = _textes(
    ANALYSE_PHASAGE,
    "Analyse du phasage",
    prompt.CONSIGNES_PHASAGE,
    {
        "systeme": (
            "Prompt système",
            "Règles permanentes de l'extraction : ce que l'IA doit recopier, ce qu'elle ne doit "
            "jamais déduire, et comment déclarer ce qui manque.",
        ),
        "analyse": ("Consigne d'analyse", "Message qui accompagne le PDF du phasage."),
        "introduction_contextes": (
            "Introduction des contextes complémentaires",
            "Précède les contextes rédigés par les membres, quand il y en a. Chaque contexte est "
            "ajouté à la suite, entre les marqueurs <<< et >>>.",
        ),
        "introduction_fiche_precedente": (
            "Introduction de la fiche précédente",
            "Précède le résultat de l'analyse précédente, quand on complète une analyse. La "
            "fiche est ajoutée à la suite, entre les marqueurs <<< et >>>.",
        ),
    },
)

_PAR_CLE: Final[Mapping[str, PromptIA]] = {entree.cle: entree for entree in PROMPTS}


def _etat(entree: PromptIA, regles: Mapping[str, Any]) -> EtatPromptIA:
    """L'entrée et son texte réglé, ou le défaut — aussi pour une valeur illisible, écrite hors
    de ce module. `modifie` dit qu'un réglage existe, même égal au défaut du moment : c'est
    lui qui empêche un défaut amélioré de s'appliquer, et seul `reinitialiser` le retire."""
    reglee = regles.get(entree.cle)
    modifie = isinstance(reglee, str) and bool(reglee.strip())
    valeur = reglee if modifie else entree.defaut
    return EtatPromptIA(**asdict(entree), valeur=valeur, modifie=modifie)


def lister(db: Session) -> list[EtatPromptIA]:
    """Tout le registre, avec la valeur en vigueur de chaque texte."""
    regles = parametres.valeurs(db, _PAR_CLE)
    return [_etat(entree, regles) for entree in PROMPTS]


def consignes(db: Session, analyse: str) -> Consignes:
    """Les consignes en vigueur d'une analyse, lues en une requête."""
    entrees = [entree for entree in PROMPTS if entree.analyse == analyse]
    regles = parametres.valeurs(db, (entree.cle for entree in entrees))
    return Consignes(**{e.champ: _etat(e, regles).valeur for e in entrees})


def _entree(cle_prompt: str) -> PromptIA:
    entree = _PAR_CLE.get(cle_prompt)
    if entree is None:
        raise not_found("Prompt IA introuvable.", cle=cle_prompt)
    return entree


def definir(
    db: Session, *, cle: str, texte: str, principal: Principal, request: Any = None
) -> EtatPromptIA:
    """Remplace un texte. Vide : `422` sur `texte` (la longueur est bornée par le schéma).
    Identique au défaut aux espaces de bord près : le réglage est supprimé, comme par
    `reinitialiser` — le défaut du code reste suivi."""
    entree = _entree(cle)
    if not texte.strip():
        raise champ_refuse(
            "texte", "Le texte ne peut pas être vide.", type_=_TYPE_VALEUR_NON_ADMISE
        )
    if texte.strip() == entree.defaut.strip():
        return reinitialiser(db, cle=cle, principal=principal, request=request)
    parametres.definir_reservee(db, cle=cle, valeur=texte, principal=principal, request=request)
    return _etat(entree, {cle: texte})


def reinitialiser(
    db: Session, *, cle: str, principal: Principal, request: Any = None
) -> EtatPromptIA:
    """Rétablit le texte par défaut en supprimant le réglage."""
    entree = _entree(cle)
    parametres.supprimer_reservee(db, cle=cle, principal=principal, request=request)
    return _etat(entree, {})
