"""Fournisseur d'IA **factice**, en mémoire (INT-08).

Deux rôles, tous deux exigés par le cahier :

1. **Prouver que l'abstraction tient** — si une implémentation complète du `Protocol` s'écrit
   sans tordre l'interface, l'interface n'est pas taillée pour un fournisseur particulier.
2. **Servir de double aux tests** — « la suite de tests s'exécute avec l'implémentation
   factice, sans appel réseau » (INT-08, `ARCHITECTURE.md` §11).

Ce module ne contient **aucun** appel réseau et n'est jamais câblé en production.

**Déterministe, et sans résultat par défaut.** Les réponses sont programmées par le test
(`programmer`, `programmer_panne`) et rendues dans l'ordre. Rien n'est tiré au sort, rien ne
dépend de l'horloge, et une file vide est une **erreur de test** signalée comme telle : un
double qui inventerait une extraction plausible serait exactement le défaut que PHA-02
cherche à écarter, déplacé dans la suite de tests.

Ce qu'il reproduit fidèlement du fournisseur réel, parce que la machine à états de l'analyse
(PHA-03) doit se comporter pareil sur les deux :

- les mêmes refus de demande mal formée (`DemandeAnalyse`, `DocumentAAnalyser`) ;
- la **revalidation du résultat contre le schéma demandé** — un résultat programmé hors
  schéma sort en `ReponseRejeteeError(code="reponse_invalide")`, consommation comprise, comme
  chez Claude ;
- une consommation de jetons et un nom de modèle à journaliser (PHA-07).
"""

from __future__ import annotations

import inspect
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any, Final

from pydantic import ValidationError

from app.integrations.base import IntegrationError
from app.integrations.ia.base import DemandeAnalyse, ReponseRejeteeError, ResultatAnalyse
from app.schemas.extraction_phasage import ResultatExtraction

NOM_FOURNISSEUR: Final[str] = "factice"

#: Modèle annoncé par le double. Un nom qui ne peut pas être confondu avec un vrai modèle :
#: s'il apparaît dans un journal de production, c'est que le mauvais fournisseur est câblé.
MODELE_FACTICE: Final[str] = "factice-1"


class FournisseurIAFactice:
    """Implémentation en mémoire de `FournisseurIA` (INT-08).

    ```python
    fournisseur = FournisseurIAFactice()
    fournisseur.programmer(extraction_attendue)
    resultat = await fournisseur.analyser(demande)
    ```
    """

    nom = NOM_FOURNISSEUR

    def __init__(self) -> None:
        self._reponses: deque[ResultatExtraction | IntegrationError] = deque()
        self._appels: list[DemandeAnalyse[Any]] = []
        self._pendant: deque[Callable[[], Awaitable[None] | None]] = deque()

    # ------------------------------------------------------------------ contrat

    async def analyser[ResultatT: ResultatExtraction](
        self, demande: DemandeAnalyse[ResultatT]
    ) -> ResultatAnalyse[ResultatT]:
        self._appels.append(demande)
        if self._pendant:
            effet = self._pendant.popleft()()
            if inspect.isawaitable(effet):
                await effet
        if not self._reponses:
            raise IntegrationError(
                NOM_FOURNISSEUR,
                "reponse_non_programmee",
                "Aucune réponse programmée : le test doit dire ce que l'IA est censée rendre.",
            )

        reponse = self._reponses.popleft()
        if isinstance(reponse, IntegrationError):
            raise reponse

        try:
            # Revalidation contre le schéma **de la demande**, et non contre le type de
            # l'objet programmé : c'est ce que fait le fournisseur réel de la réponse reçue.
            resultat = demande.schema.model_validate(reponse.model_dump())
        except ValidationError as exc:
            raise ReponseRejeteeError(
                NOM_FOURNISSEUR,
                "reponse_invalide",
                f"Réponse non conforme au schéma attendu ({exc.error_count()} écart(s)).",
                modele=MODELE_FACTICE,
                consommation_entree=_consommation_entree(demande),
            ) from exc

        return ResultatAnalyse(
            resultat=resultat,
            modele=MODELE_FACTICE,
            consommation_entree=_consommation_entree(demande),
            consommation_sortie=len(resultat.model_dump_json()) // 4,
        )

    # ------------------------------------------------------------------ pilotage des tests

    def programmer(self, *resultats: ResultatExtraction) -> None:
        """Programme les réponses rendues, dans l'ordre, par les prochains appels."""
        self._reponses.extend(resultats)

    def programmer_panne(
        self, code: str = "indisponible", message: str = "Fournisseur d'IA indisponible."
    ) -> None:
        """Programme une défaillance — ce qui mène l'analyse à `echouee`, relançable (PHA-03)."""
        self._reponses.append(IntegrationError(NOM_FOURNISSEUR, code, message))

    def programmer_rejet(
        self, *, code: str = "reponse_tronquee", consommation_entree: int, consommation_sortie: int
    ) -> None:
        """Programme une réponse **facturée** puis rejetée — tronquée, refusée (PHA-07)."""
        self._reponses.append(
            ReponseRejeteeError(
                NOM_FOURNISSEUR,
                code,
                f"Réponse rejetée ({code}).",
                modele=MODELE_FACTICE,
                consommation_entree=consommation_entree,
                consommation_sortie=consommation_sortie,
            )
        )

    def pendant_l_appel(self, effet: Callable[[], Awaitable[None] | None]) -> None:
        """Programme un effet exécuté **pendant** le prochain appel, avant sa réponse.

        C'est ce qui rend observable une action concurrente d'un appel en vol — un abandon,
        une reprise de zéro (PHA-03, PHA-05) : sous le client de test, la tâche de fond
        s'exécute d'une traite, et rien ne peut sinon s'intercaler entre l'envoi de la demande
        et le retour du résultat.
        """
        self._pendant.append(effet)

    @property
    def appels(self) -> tuple[DemandeAnalyse[Any], ...]:
        """Les demandes reçues, dans l'ordre.

        C'est par là qu'un test vérifie **ce qui serait parti chez un fournisseur** : le
        document, les contextes et le résultat précédent, et rien d'autre (NFR-05).
        """
        return tuple(self._appels)

    def reinitialiser(self) -> None:
        """Vide la file et l'historique entre deux tests (`ARCHITECTURE.md` §11)."""
        self._reponses.clear()
        self._appels.clear()
        self._pendant.clear()


def _consommation_entree(demande: DemandeAnalyse[Any]) -> int:
    """Consommation d'entrée **déterministe** : fonction de la taille de ce qui est soumis.

    Un nombre plausible et reproductible, pour que la ligne de journal de PHA-07 soit
    exerçable sans réseau — jamais une estimation de coût réel.
    """
    contextes = sum(len(contexte) for contexte in demande.contextes)
    precedent = demande.resultat_precedent.model_dump_json() if demande.resultat_precedent else ""
    soumis = len(demande.document.contenu) + contextes + len(precedent)
    # Toujours strictement positif : un appel qui n'aurait rien consommé n'existe pas, et la
    # ligne de journal de PHA-07 doit rester exerçable même sur un PDF minuscule.
    return 1 + soumis // 4
