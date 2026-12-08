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
- une consommation de jetons et un nom de modèle à journaliser (PHA-07) ;
- la **mise à jour** d'une fiche de l'étude (PHA-09) : une demande qui en porte une rend le
  résultat programmé complété de la fiche, comme le fournisseur réel suit son introduction
  (`fusion_avec_fiche`) — un test programme ce que le document écrit, sans redire la fiche.
"""

from __future__ import annotations

import inspect
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any, Final

from pydantic import BaseModel, ValidationError

from app.core import libelles
from app.integrations.base import IntegrationError
from app.integrations.ia.base import DemandeAnalyse, ReponseRejeteeError, ResultatAnalyse
from app.schemas.extraction_convention_cadre import ExtractionConventionCadre
from app.schemas.extraction_phasage import (
    ElementClientExtrait,
    ExtractionPhasage,
    LivrableExtrait,
    PhaseExtraite,
    ResultatExtraction,
)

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

        brut = reponse.model_dump()
        fusion = _FUSIONS_AVEC_FICHE.get(demande.schema)
        if demande.fiche_etude is not None and fusion is not None:
            brut = fusion(brut, demande.fiche_etude.model_dump())
        try:
            # Revalidation contre le schéma **de la demande**, et non contre le type de
            # l'objet programmé : c'est ce que fait le fournisseur réel de la réponse reçue.
            resultat = demande.schema.model_validate(brut)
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
        self,
        code: str = "indisponible",
        message: str = "Fournisseur d'IA indisponible.",
        *,
        status: int | None = None,
        message_amont: str | None = None,
    ) -> None:
        """Programme une défaillance — ce qui mène l'analyse à `echouee`, relançable (PHA-03)."""
        self._reponses.append(
            IntegrationError(NOM_FOURNISSEUR, code, message, status, message_amont=message_amont)
        )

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
        document, le contexte et le résultat précédent, et rien d'autre (NFR-05).
        """
        return tuple(self._appels)

    def reinitialiser(self) -> None:
        """Vide la file et l'historique entre deux tests (`ARCHITECTURE.md` §11)."""
        self._reponses.clear()
        self._appels.clear()
        self._pendant.clear()


def _champs_hors_cle(modele: type[BaseModel], cle: str) -> tuple[str, ...]:
    """Champs d'une phase, d'un livrable ou d'un élément client que la fusion reprend de la
    fiche quand le « document » ne les donne pas : ceux du schéma d'extraction, hors la `cle`
    qui reconnaît l'élément. Seul un champ nul est repris (`_completer`) : le titre d'une phase,
    le nom d'un élément et les marques offerte et optionnelle, jamais nuls, restent ceux du
    document."""
    return tuple(champ for champ in modele.model_fields if champ != cle)


#: Listes que la fusion complète : la clé qui reconnaît un élément, et ses champs repris.
_LISTES: Final[tuple[tuple[str, str, tuple[str, ...]], ...]] = (
    ("phases", "numero", _champs_hors_cle(PhaseExtraite, "numero")),
    ("livrables", "nom", _champs_hors_cle(LivrableExtrait, "nom")),
    ("elements_client", "nom", _champs_hors_cle(ElementClientExtrait, "nom")),
)


def _completer(element: dict[str, Any], connu: dict[str, Any], champs: tuple[str, ...]) -> None:
    for champ in champs:
        if champ in element and element[champ] in (None, []) and champ in connu:
            element[champ] = connu[champ]


def fusion_avec_fiche(resultat: dict[str, Any], fiche: dict[str, Any]) -> dict[str, Any]:
    """Ce que rendrait un fournisseur qui suit l'introduction de la fiche de l'étude (PHA-09),
    rejoué de façon **déterministe** : le résultat programmé dit ce que le « document » écrit,
    et ce qu'il ne dit pas est repris de la fiche.

    - Synthèse, acompte, type de client : un champ nul du document prend celui de la fiche.
    - Phases : la liste du document fait foi ; vide, celle de la fiche est reprise. Une phase
      du document reprend de la phase de la fiche au même numéro les champs qu'il laisse nuls.
    - Livrables, éléments client : de même, reconnus à leur nom.
    - Les manques que la fiche lève sont retirés : la validation du schéma recalcule le reste.
    """
    fusion = dict(resultat)
    synthese = dict(fusion["synthese"])
    _completer(synthese, fiche["synthese"], tuple(synthese))
    fusion["synthese"] = synthese
    for bloc in ("acompte", "type_client"):
        if fusion.get(bloc) is None:
            fusion[bloc] = fiche.get(bloc)

    for liste, cle, champs in _LISTES:
        if not fusion[liste]:
            fusion[liste] = [dict(element) for element in fiche[liste]]
            continue
        connus = {element[cle]: element for element in fiche[liste]}
        elements = []
        for element in fusion[liste]:
            element = dict(element)
            if (connu := connus.get(element[cle])) is not None:
                _completer(element, connu, champs)
            elements.append(element)
        fusion[liste] = elements

    fusion["manques"] = [
        manque for manque in fusion["manques"] if _encore_nul(fusion, manque["champ"])
    ]
    return fusion


def fusion_avec_fiche_cc(resultat: dict[str, Any], fiche: dict[str, Any]) -> dict[str, Any]:
    """Idem pour une convention cadre : la description nulle, les objectifs vides ou le type de
    client nul du document prennent ceux de la fiche, et les manques qu'elle lève sont retirés."""
    fusion = dict(resultat)
    synthese = dict(fusion["synthese"])
    _completer(synthese, fiche["synthese"], tuple(synthese))
    fusion["synthese"] = synthese
    if fusion.get("type_client") is None:
        fusion["type_client"] = fiche.get("type_client")
    fusion["manques"] = [
        manque for manque in fusion["manques"] if _encore_nul(fusion, manque["champ"])
    ]
    return fusion


#: La fusion avec la fiche de l'étude, selon le schéma de la demande — celui que la sorte
#: d'analyse a choisi (`analyse_phasage.sorte_analyse`) ; aucune pour un autre schéma.
_FUSIONS_AVEC_FICHE: Final[
    dict[type[BaseModel], Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]
] = {ExtractionPhasage: fusion_avec_fiche, ExtractionConventionCadre: fusion_avec_fiche_cc}


def _encore_nul(fiche: dict[str, Any], chemin: str) -> bool:
    """Vrai si le champ que désigne ce chemin (`phases[0].description`) reste nul, ou si le
    chemin ne désigne pas un champ connu."""
    valeur: Any = fiche
    for nom, rang in libelles.segments(chemin):
        if not isinstance(valeur, dict) or nom not in valeur:
            return True
        valeur = valeur[nom]
        if rang is not None:
            if not isinstance(valeur, list) or rang >= len(valeur):
                return True
            valeur = valeur[rang]
    return valeur in (None, [])


def _consommation_entree(demande: DemandeAnalyse[Any]) -> int:
    """Consommation d'entrée **déterministe** : fonction de la taille de ce qui est soumis.

    Un nombre plausible et reproductible, pour que la ligne de journal de PHA-07 soit
    exerçable sans réseau — jamais une estimation de coût réel.
    """
    precedent = demande.resultat_precedent.model_dump_json() if demande.resultat_precedent else ""
    fiche = demande.fiche_etude.model_dump_json() if demande.fiche_etude else ""
    soumis = (
        len(demande.document.contenu) + len(demande.contexte or "") + len(precedent) + len(fiche)
    )
    # Toujours strictement positif : un appel qui n'aurait rien consommé n'existe pas, et la
    # ligne de journal de PHA-07 doit rester exerçable même sur un PDF minuscule.
    return 1 + soumis // 4
