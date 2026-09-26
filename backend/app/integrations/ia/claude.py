"""Fournisseur d'IA **Claude** — API Anthropic, SDK Python officiel (INT-08, INT-09).

Seule implémentation réelle de `FournisseurIA` au Lot 2 (§6.6). Elle fait exactement une
chose : soumettre un PDF et une consigne, et rendre le résultat structuré que le schéma
impose.

**Ce qui sort d'ETIC Docs (NFR-05, INT-09), et rien d'autre** — la requête est construite
ici, et nulle part ailleurs :

1. le PDF du phasage, encodé en base64 dans un bloc `document` ;
2. la consigne d'analyse et le prompt système (`prompt.py`), deux textes constants ;
3. le contexte complémentaire, quand l'utilisateur en a rédigé un (PHA-05) ;
4. le résultat précédent, quand il y en a un — un objet du schéma d'extraction, qui ne peut
   porter ni identifiant de contact ni donnée d'annuaire (`extra="forbid"`) ;
5. le schéma attendu, dérivé du modèle Pydantic.

Aucune donnée HubSpot, aucune donnée de l'annuaire, aucun identifiant d'étude ni de
transaction : `DemandeAnalyse` n'en porte pas, donc il n'y a rien à filtrer ici.
`tests/test_ia_claude.py` relit le corps réellement émis et le vérifie.

**Schéma imposé, puis revérifié (PHA-02).** La sortie structurée (`output_config.format`)
contraint la *forme* de la réponse. Elle ne contraint pas les bornes : le SDK déplace `ge`,
`min_length` et consorts dans la `description` du schéma, où elles ne sont qu'une prière
adressée au modèle. C'est la validation Pydantic **faite ici** qui les fait respecter — et
elle est écrite explicitement, plutôt que déléguée à `messages.parse`, pour deux raisons :
elle est visible dans le code qu'elle protège, et la ligne de journal de PHA-07 est écrite
*avant* elle, donc un appel dont la réponse est rejetée laisse quand même sa trace de coût.

**Timeout et retries (NFR-07).** Le SDK rejoue lui-même les délais dépassés, les erreurs
réseau, les `429` et les `5xx` avec backoff exponentiel et respect de `Retry-After` :
`max_retries` lui est passé depuis `EXTERNAL_MAX_RETRIES`, et aucun second étage de `tenacity`
n'est ajouté — même raison que pour Drive (`integrations/drive.py::_appeler`), où deux étages
de rejeu multiplieraient les tentatives sans rien garantir de plus. Le timeout, lui, **n'est
pas** `EXTERNAL_TIMEOUT_SECONDS` : dix secondes sont le bon ordre de grandeur pour une lecture
CRM, pas pour l'analyse d'un document de plusieurs pages, qui doit aboutir en moins de deux
minutes. D'où `TIMEOUT_ANALYSE_SECONDES`, propre à ce module. Durée maximale d'un appel :
timeout × (1 + retries) — l'analyse tourne en arrière-plan (PHA-03), jamais dans une requête
utilisateur.

**Journalisation (PHA-07, NFR-08).** Chaque appel écrit une ligne portant le modèle servi et
la consommation de jetons — **jamais** le contenu du document, le contexte, le résultat ni la
clé. La clé n'est ni journalisée ni mise en `repr` : elle ne sort de la base que par
`services/parametres.py::cle_api_ia`, le temps d'un appel.

Sources — SDK `anthropic` 1.8.0, consulté le 2026-09-24 (`INTEGRATIONS.md` §6) : blocs
`document` base64 pour les PDF, sortie structurée `output_config.format` de type
`json_schema`, schéma dérivé d'un modèle Pydantic par `anthropic.transform_schema`, réflexion
adaptative `thinking={"type": "adaptive"}`.
"""

from __future__ import annotations

import base64
import logging
from typing import Any, Final

import anthropic
from pydantic import ValidationError

from app.core.logging import get_correlation_id
from app.integrations.base import IntegrationError, max_retries_externe
from app.integrations.ia.base import MIME_PDF, DemandeAnalyse, ResultatAnalyse
from app.integrations.ia.prompt import (
    CONSIGNE_ANALYSE,
    PROMPT_SYSTEME,
    consigne_contexte,
    consigne_resultat_precedent,
)
from app.schemas.extraction_phasage import ResultatExtraction

logger = logging.getLogger(__name__)

#: Nom du fournisseur : `IntegrationError.service` et clé `service=` des logs (NFR-08).
NOM_FOURNISSEUR: Final[str] = "claude"

#: Délai accordé à **une** tentative d'analyse. Le cahier vise une analyse courante en moins
#: de 120 s ; le défaut commun des intégrations (10 s) couperait toutes les analyses.
TIMEOUT_ANALYSE_SECONDES: Final[float] = 120.0

#: Délai d'établissement de connexion : là, le défaut commun est le bon repère — un tiers
#: injoignable doit se voir tout de suite, pas au bout de deux minutes.
_TIMEOUT_CONNEXION_SECONDES: Final[float] = 5.0

#: Taille maximale du PDF transmis. L'encodage base64 multiplie le volume par ~4/3 et la
#: requête entière est plafonnée à 32 Mo par l'API : 20 Mio de PDF laissent la marge du
#: schéma et des consignes. Un fichier plus gros est refusé **avant** l'appel, pour ne pas
#: payer un aller-retour et récolter un `413` illisible.
TAILLE_MAX_PDF_OCTETS: Final[int] = 20 * 1024 * 1024

#: Plafond de la réponse. Une fiche d'extraction complète tient très en deçà ; ce plafond
#: n'est là que pour borner une réponse aberrante. Il reste sous le seuil au-delà duquel le
#: SDK impose le mode flux.
MAX_JETONS_REPONSE: Final[int] = 16_000


class FournisseurIAClaude:
    """Implémentation Claude de `FournisseurIA` (INT-08, INT-09).

    Construite avec la clé et le modèle **lus dans les paramètres** (ADM-04) :

    ```python
    fournisseur = FournisseurIAClaude(
        cle_api=parametres.cle_api_ia(db),  # seul point de déchiffrement (NFR-02)
        modele=parametres.modele_ia(db),
    )
    ```

    `cle_api_ia` refuse l'action avec un message explicite quand aucune clé n'est enregistrée
    (INT-09) : c'est **là** que se traite le cas « sans clé », pas ici. Une clé vide passée
    malgré tout est une erreur de programmation, refusée par le constructeur — et surtout pas
    laissée au SDK, qui se rabattrait silencieusement sur la variable d'environnement
    `ANTHROPIC_API_KEY` du serveur ou sur les identifiants d'un poste de développement.
    """

    nom = NOM_FOURNISSEUR

    def __init__(
        self,
        *,
        cle_api: str,
        modele: str,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        if not cle_api or not cle_api.strip():
            raise ValueError("Le fournisseur Claude exige une clé API non vide.")
        if not modele or not modele.strip():
            raise ValueError("Le fournisseur Claude exige un nom de modèle non vide.")
        self._cle_api = cle_api.strip()
        self.modele = modele.strip()
        self._timeout = TIMEOUT_ANALYSE_SECONDES if timeout is None else float(timeout)
        self._max_retries = max_retries_externe() if max_retries is None else int(max_retries)

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        """Sans la clé : un `repr` par défaut l'aurait affichée dans chaque trace."""
        return f"FournisseurIAClaude(modele={self.modele!r})"

    async def analyser[ResultatT: ResultatExtraction](
        self, demande: DemandeAnalyse[ResultatT]
    ) -> ResultatAnalyse[ResultatT]:
        """Soumet le document et rend le résultat **validé** contre `demande.schema`.

        Lève `IntegrationError(service="claude", …)` sur toute défaillance : délai dépassé,
        erreur réseau, clé refusée, modèle inconnu, réponse tronquée, refus du fournisseur ou
        réponse non conforme au schéma (`reponse_invalide`).
        """
        self._verifier_taille(demande)
        contenu = self._contenu_requete(demande)
        format_attendu = {
            "type": "json_schema",
            "schema": anthropic.transform_schema(demande.schema),
        }

        try:
            async with self._client() as client:
                reponse = await client.messages.create(
                    model=self.modele,
                    max_tokens=MAX_JETONS_REPONSE,
                    system=PROMPT_SYSTEME,
                    messages=[{"role": "user", "content": contenu}],
                    # Réflexion adaptative : le modèle décide de la profondeur de son
                    # raisonnement. Un phasage mal structuré en a besoin.
                    thinking={"type": "adaptive"},
                    output_config={"format": format_attendu},
                )
        except anthropic.APITimeoutError as exc:
            raise self._panne("timeout", "Délai dépassé pendant l'analyse du document.") from exc
        except anthropic.APIConnectionError as exc:
            raise self._panne(
                "network_error", f"Erreur réseau vers le fournisseur : {type(exc).__name__}."
            ) from exc
        except anthropic.AuthenticationError as exc:
            # Distinct de « clé absente », traité dans les paramètres : ici la clé existe et
            # le fournisseur la refuse. Un administrateur doit la vérifier, pas la saisir.
            raise self._panne(
                "cle_api_invalide", "La clé API est refusée par le fournisseur.", 401
            ) from exc
        except anthropic.NotFoundError as exc:
            raise self._panne(
                "modele_inconnu", f"Le modèle « {self.modele} » est inconnu du fournisseur.", 404
            ) from exc
        except anthropic.APIStatusError as exc:
            raise self._panne(
                f"http_{exc.status_code}",
                f"Réponse {exc.status_code} du fournisseur.",
                exc.status_code,
            ) from exc

        # Avant toute exploitation : l'appel a été payé, sa trace de coût est due (PHA-07).
        self._journaliser(reponse)
        return self._resultat(demande, reponse)

    # ------------------------------------------------------------------ construction de l'appel

    def _client(self) -> anthropic.AsyncAnthropic:
        """Construit le client du SDK — un par analyse, fermé aussitôt après.

        Isolé dans sa propre méthode pour la même raison que `DriveClient._construire_service` :
        c'est le point que la suite de tests remplace pour exercer **tout** le code de ce
        module — schéma transmis, corps de la requête, traduction des erreurs — sans qu'aucun
        octet ne sorte (`ARCHITECTURE.md` §11).
        """
        return anthropic.AsyncAnthropic(
            api_key=self._cle_api,
            timeout=anthropic.Timeout(self._timeout, connect=_TIMEOUT_CONNEXION_SECONDES),
            max_retries=self._max_retries,
        )

    def _verifier_taille(self, demande: DemandeAnalyse[Any]) -> None:
        taille = len(demande.document.contenu)
        if taille > TAILLE_MAX_PDF_OCTETS:
            raise self._panne(
                "document_trop_volumineux",
                f"Le document fait {taille} octets, au-delà de la limite du fournisseur.",
                413,
            )

    @staticmethod
    def _contenu_requete(demande: DemandeAnalyse[Any]) -> list[dict[str, Any]]:
        """Les blocs de la requête, dans l'ordre : document, consigne, contexte, brouillon.

        Le document vient **en premier** : c'est la source d'autorité, et la documentation
        Anthropic recommande de placer le bloc `document` avant le texte qui l'accompagne.
        """
        contenu: list[dict[str, Any]] = [
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": MIME_PDF,
                    "data": base64.standard_b64encode(demande.document.contenu).decode("ascii"),
                },
            },
            {"type": "text", "text": CONSIGNE_ANALYSE},
        ]
        if demande.contexte_complementaire:
            contenu.append(
                {"type": "text", "text": consigne_contexte(demande.contexte_complementaire)}
            )
        if demande.resultat_precedent is not None:
            contenu.append(
                {
                    "type": "text",
                    "text": consigne_resultat_precedent(
                        demande.resultat_precedent.model_dump_json()
                    ),
                }
            )
        return contenu

    # ------------------------------------------------------------------ exploitation de la réponse

    def _resultat[ResultatT: ResultatExtraction](
        self, demande: DemandeAnalyse[ResultatT], reponse: Any
    ) -> ResultatAnalyse[ResultatT]:
        """Fin de réponse, puis conformité au schéma — la seconde vérification de PHA-02."""
        if reponse.stop_reason == "max_tokens":
            raise self._panne(
                "reponse_tronquee", "La réponse du fournisseur a été coupée avant la fin."
            )
        if reponse.stop_reason == "refusal":
            raise self._panne("refus_fournisseur", "Le fournisseur a refusé de traiter la demande.")

        texte = next(
            (bloc.text for bloc in reponse.content if getattr(bloc, "type", None) == "text"), None
        )
        if not texte:
            raise self._panne(
                "reponse_invalide", "Le fournisseur n'a rendu aucun résultat exploitable."
            )
        try:
            resultat = demande.schema.model_validate_json(texte)
        except ValidationError as exc:
            # Le détail des écarts reste hors du message : il cite les valeurs reçues, donc
            # potentiellement le contenu du document (NFR-05, NFR-08).
            raise self._panne(
                "reponse_invalide",
                f"Réponse non conforme au schéma attendu ({exc.error_count()} écart(s)).",
            ) from exc

        usage = reponse.usage
        return ResultatAnalyse(
            resultat=resultat,
            modele=str(reponse.model or self.modele),
            consommation_entree=_nombre(usage, "input_tokens"),
            consommation_sortie=_nombre(usage, "output_tokens"),
        )

    def _journaliser(self, reponse: Any) -> None:
        """Modèle servi et consommation de jetons (PHA-07) — jamais le contenu (NFR-05).

        Les clés sont nommées `consommation_*` : le formatter masque toute clé contenant
        « jeton » ou « token » (`core/logging.py`), ce qui rendrait cette ligne muette.
        """
        usage = reponse.usage
        logger.info(
            "ia.analyse",
            extra={
                "service": NOM_FOURNISSEUR,
                "correlation_id": get_correlation_id(),
                "modele_demande": self.modele,
                "modele_servi": str(reponse.model or ""),
                "consommation_entree": _nombre(usage, "input_tokens"),
                "consommation_sortie": _nombre(usage, "output_tokens"),
                "consommation_cache": _nombre(usage, "cache_read_input_tokens"),
                "fin": str(reponse.stop_reason or ""),
            },
        )

    @staticmethod
    def _panne(code: str, message: str, status: int | None = None) -> IntegrationError:
        """Toute défaillance porte le nom du service (NFR-06, NFR-08)."""
        return IntegrationError(NOM_FOURNISSEUR, code, message, status)


def _nombre(usage: Any, champ: str) -> int:
    """Compteur d'usage, ou zéro : un champ absent ne doit pas faire échouer une analyse."""
    valeur = getattr(usage, champ, 0)
    return int(valeur) if isinstance(valeur, int) else 0
