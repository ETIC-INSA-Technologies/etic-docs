"""Fournisseur d'IA **Claude** — API Anthropic, SDK Python officiel (INT-08, INT-09).

Seule implémentation réelle de `FournisseurIA` au Lot 2 (§6.6). Elle fait exactement une
chose : soumettre un PDF et une consigne, et rendre le résultat structuré que le schéma
impose. À côté, hors de l'interface `FournisseurIA`, `lister_modeles` lit le catalogue des
modèles accessibles à la clé, pour le réglage du modèle dans l'admin (ADM-04).

**Ce qui sort d'ETIC Docs (NFR-05, INT-09), et rien d'autre** — la requête est construite
ici, et nulle part ailleurs :

1. le PDF analysé — phasage, PC, CE ou BC (PHA-08) —, encodé en base64 dans un bloc
   `document` ;
2. le prompt système en vigueur (`DemandeAnalyse.consignes` : celui de `prompt.py`, ou celui
   qu'un administrateur a réglé) et la consigne d'analyse de `prompt.py` propre à sa nature ;
3. le contexte complémentaire de l'étude, quand des utilisateurs en ont rédigé un (PHA-05) ;
4. la fiche de l'étude, pour une nouvelle analyse (PHA-09), ou la fiche de base, quand on
   complète une analyse — des objets du schéma d'extraction, qui ne peuvent porter ni
   identifiant de contact ni donnée d'annuaire (`extra="forbid"`) ;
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
*avant* elle, donc un appel dont la réponse est rejetée laisse quand même sa trace de coût — et
l'erreur levée (`ReponseRejeteeError`) porte la consommation, pour que l'analyse la compte.

**Flux, échéance et retries (NFR-07, NFR-10).** L'appel est **streamé**
(`messages.stream(...)`, puis `get_final_message()`) : en mode non streamé, l'API n'envoie
rien avant la fin de la génération, et le délai de lecture borne alors la durée totale — une
analyse simplement lente échouait à 120 s, était rejouée, et pouvait être facturée trois fois
sans que rien ne le dise. En flux, trois bornes distinctes :

- le délai de lecture (`_DELAI_ENTRE_FRAGMENTS_SECONDES`) sépare deux fragments — l'API en
  émet tant qu'elle travaille, pings compris : il détecte un flux bloqué, pas une analyse
  longue ;
- l'**échéance** (`base.ECHEANCE_ANALYSE_SECONDES`) borne l'appel entier, rejeux compris ;
- `CIBLE_ANALYSE_SECONDES` (120 s) est l'objectif de NFR-10, **mesuré en recette** : ce n'est
  pas un seuil de coupure, et le prendre pour tel transformerait un dépassement en échec payé.

Le SDK rejoue lui-même les erreurs réseau, les `429` et les `5xx` avec backoff exponentiel et
respect de `Retry-After` (`max_retries` = `EXTERNAL_MAX_RETRIES`) — aucun second étage de
`tenacity`, même raison que pour Drive (`integrations/drive.py::_appeler`). Un **délai
dépassé, lui, n'est jamais rejoué** : la demande a pu être traitée, donc facturée, et la
rejouer referait payer la même analyse. Avant les en-têtes, le middleware
`_sans_rejeu_des_delais` sort l'erreur du circuit de rejeu du SDK ; une fois le flux ouvert, le
SDK ne rejoue plus rien.

**Journalisation (PHA-07, NFR-08).** Chaque appel écrit une ligne portant le modèle servi,
la consommation de jetons et la durée de l'appel (`duree_ms`, la mesure de NFR-10) ; un échec,
son code et, pour un refus, l'explication du fournisseur et l'identifiant de la requête —
**jamais** le contenu du document, le contexte, le résultat ni la clé. La clé n'est ni
journalisée ni mise en `repr` : elle ne sort de la base que par
`services/parametres.py::cle_api_ia`, le temps d'un appel.

Sources — SDK `anthropic` 1.11.0, consulté le 2026-10-04 (`INTEGRATIONS.md` §6) : blocs
`document` base64 pour les PDF, sortie structurée `output_config.format` de type
`json_schema`, schéma dérivé d'un modèle Pydantic par `anthropic.transform_schema`, réflexion
adaptative `thinking={"type": "adaptive"}`, flux `messages.stream` + `get_final_message`,
middleware de client (`middleware=`).
"""

from __future__ import annotations

import asyncio
import base64
import logging
from time import perf_counter
from typing import Any, Final

import anthropic
import httpx2
from pydantic import ValidationError

from app.core.chronometrage import duree_ms
from app.core.logging import HORS_JOURNAL_ERREURS, get_correlation_id
from app.integrations.base import (
    STATUTS_ACCES_REFUSE,
    IntegrationError,
    max_retries_externe,
    signaler_acces_refuse,
)
from app.integrations.ia.base import (
    ECHEANCE_ANALYSE_SECONDES,
    MIME_PDF,
    TAILLE_MAX_PDF_OCTETS,
    DemandeAnalyse,
    ModeleDisponible,
    ReponseRejeteeError,
    ResultatAnalyse,
)
from app.integrations.ia.prompt import (
    consigne_analyse,
    consigne_contexte,
    consigne_fiche_de_base,
    consigne_fiche_etude,
)
from app.schemas.extraction_phasage import ResultatExtraction

logger = logging.getLogger(__name__)

#: Nom du fournisseur : `IntegrationError.service` et clé `service=` des logs (NFR-08).
NOM_FOURNISSEUR: Final[str] = "claude"

#: Objectif de NFR-10 : une analyse courante aboutit en moins de 120 s. **Cible mesurée en
#: recette, pas seuil de coupure** — aucune requête n'est interrompue à cette durée. La coupure
#: est l'échéance du contrat (`base.ECHEANCE_ANALYSE_SECONDES`), large devant la cible pour
#: qu'une analyse lente aboutisse plutôt que d'être payée pour rien.
CIBLE_ANALYSE_SECONDES: Final[float] = 120.0

#: Délai de lecture du flux : l'écart maximal entre deux fragments. L'API en émet tant qu'elle
#: travaille (pings compris) ; un silence aussi long est un flux bloqué. Le défaut commun des
#: intégrations (10 s) serait trop court pour l'attente du premier fragment d'un gros PDF.
_DELAI_ENTRE_FRAGMENTS_SECONDES: Final[float] = 120.0

#: Délai d'établissement de connexion : là, le défaut commun est le bon repère — un tiers
#: injoignable doit se voir tout de suite, pas au bout de deux minutes.
_TIMEOUT_CONNEXION_SECONDES: Final[float] = 5.0

#: Plafond de la réponse, réflexion comprise. Une fiche d'extraction complète tient très en
#: deçà ; ce plafond n'est là que pour borner une réponse aberrante.
MAX_JETONS_REPONSE: Final[int] = 16_000

#: Délai de lecture de la liste des modèles : une réponse courte, attendue par un écran.
_DELAI_CATALOGUE_SECONDES: Final[float] = 10.0

#: Taille de page maximale de `GET /v1/models`.
_TAILLE_PAGE_CATALOGUE: Final[int] = 1000


class _DelaiAvantReponseError(Exception):
    """Délai dépassé avant les en-têtes de la réponse — hors du circuit de rejeu du SDK.

    Le SDK rejoue toute `APIConnectionError`, délais compris, en remontant la chaîne des
    `__cause__` : cette exception, levée `from None`, n'y figure pas.
    """


async def _sans_rejeu_des_delais(requete: Any, suite: Any) -> Any:
    """Middleware du SDK : un délai dépassé n'est pas rejoué (NFR-07, coût)."""
    try:
        return await suite(requete)
    except anthropic.APITimeoutError:
        raise _DelaiAvantReponseError from None


class FournisseurIAClaude:
    """Implémentation Claude de `FournisseurIA` (INT-08, INT-09).

    Construite avec la clé, le modèle et l'effort **lus dans les paramètres** (ADM-04) :

    ```python
    fournisseur = FournisseurIAClaude(
        cle_api=parametres.cle_api_ia(db),  # seul point de déchiffrement (NFR-02)
        modele=parametres.modele_ia(db),
        effort=parametres.effort_ia(db),
    )
    ```

    L'effort (`output_config.effort`) est toujours envoyé, jamais laissé au défaut du modèle,
    qui varie d'un modèle à l'autre : changer de modèle ne change pas l'effort. Un niveau que
    le modèle réglé ne connaît pas sort en refus explicite (`invalid_request_error`).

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
        effort: str,
        max_retries: int | None = None,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        if not cle_api or not cle_api.strip():
            raise ValueError("Le fournisseur Claude exige une clé API non vide.")
        if not modele or not modele.strip():
            raise ValueError("Le fournisseur Claude exige un nom de modèle non vide.")
        if not effort or not effort.strip():
            raise ValueError("Le fournisseur Claude exige un niveau d'effort non vide.")
        self._cle_api = cle_api.strip()
        self.modele = modele.strip()
        self.effort = effort.strip()
        self._max_retries = max_retries_externe() if max_retries is None else int(max_retries)
        # Transport HTTP du SDK : `None` en production (celui du SDK) ; la suite de tests y
        # place un transport simulé, sans rien remplacer d'autre de la construction du client.
        self._transport = transport

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        """Sans la clé : un `repr` par défaut l'aurait affichée dans chaque trace."""
        return f"FournisseurIAClaude(modele={self.modele!r})"

    async def analyser[ResultatT: ResultatExtraction](
        self, demande: DemandeAnalyse[ResultatT]
    ) -> ResultatAnalyse[ResultatT]:
        """Soumet le document et rend le résultat **validé** contre `demande.schema`.

        Lève `IntegrationError(service="claude", …)` sur toute défaillance : délai dépassé,
        erreur réseau, flux interrompu, clé refusée, modèle inconnu ; `ReponseRejeteeError` pour une
        réponse tronquée, un refus du fournisseur ou une réponse non conforme au schéma.
        Chaque échec est journalisé (`ia.analyse.echec`) : modèle et code, de quoi
        reconstituer ce qui a pu être facturé (PHA-07). Les deux lignes portent la durée de
        l'appel (`duree_ms`, NFR-10).
        """
        debut = perf_counter()
        try:
            return await self._analyser(demande, debut)
        except IntegrationError as exc:
            logger.warning(
                "ia.analyse.echec",
                extra={
                    **exc.contexte_journal,
                    "correlation_id": get_correlation_id(),
                    "modele_demande": self.modele,
                    "request_id": exc.details.get("request_id"),
                    "duree_ms": duree_ms(debut),
                    # L'appelant inscrit l'échec au journal des erreurs (`analyse_phasage`).
                    HORS_JOURNAL_ERREURS: True,
                },
            )
            raise

    async def _analyser[ResultatT: ResultatExtraction](
        self, demande: DemandeAnalyse[ResultatT], debut: float
    ) -> ResultatAnalyse[ResultatT]:
        self._verifier_taille(demande)
        contenu = self._contenu_requete(demande)
        format_attendu = {
            "type": "json_schema",
            "schema": anthropic.transform_schema(demande.schema),
        }

        try:
            async with (
                asyncio.timeout(ECHEANCE_ANALYSE_SECONDES),
                self._client() as client,
                client.messages.stream(
                    model=self.modele,
                    max_tokens=MAX_JETONS_REPONSE,
                    system=demande.consignes.systeme,
                    messages=[{"role": "user", "content": contenu}],
                    # Réflexion adaptative : le modèle décide de la profondeur de son
                    # raisonnement. Un phasage mal structuré en a besoin.
                    thinking={"type": "adaptive"},
                    # Effort réglé dans les paramètres, le même quel que soit le modèle.
                    output_config={"format": format_attendu, "effort": self.effort},
                ) as flux,
            ):
                reponse = await flux.get_final_message()
        except _ERREURS_SDK as exc:
            if isinstance(exc, anthropic.NotFoundError):
                _, message_amont, details = _enveloppe_anthropic(exc)
                raise _panne(
                    "modele_inconnu",
                    f"Le modèle « {self.modele} » est inconnu du fournisseur.",
                    404,
                    details=details,
                    message_amont=message_amont,
                ) from exc
            if isinstance(exc, anthropic.APIStatusError) and exc.status_code < 400:
                # Événement `error` reçu dans un flux déjà ouvert (surcharge en cours de
                # génération) : la réponse HTTP était un succès, son statut ne dit rien.
                raise _panne(
                    "flux_interrompu", "Le fournisseur a interrompu sa réponse en cours de flux."
                ) from exc
            # Échéance globale, délai avant les en-têtes, ou silence du flux une fois ouvert.
            raise _panne_sdk(exc, delai="Délai dépassé pendant l'analyse du document.") from exc

        # Avant toute exploitation : l'appel a été payé, sa trace de coût est due (PHA-07).
        self._journaliser(reponse, duree_ms(debut))
        return self._resultat(demande, reponse)

    # ------------------------------------------------------------------ construction de l'appel

    def _client(self) -> anthropic.AsyncAnthropic:
        """Construit le client du SDK — un par analyse, fermé aussitôt après.

        La suite de tests n'y substitue que le **transport** (`transport=`) : délais, rejeux et
        middleware sont ceux de la production, et tout le code de ce module est exercé sans
        qu'aucun octet ne sorte (`ARCHITECTURE.md` §11).
        """
        return anthropic.AsyncAnthropic(
            api_key=self._cle_api,
            timeout=anthropic.Timeout(
                _DELAI_ENTRE_FRAGMENTS_SECONDES, connect=_TIMEOUT_CONNEXION_SECONDES
            ),
            max_retries=self._max_retries,
            middleware=[_sans_rejeu_des_delais],
            http_client=(
                None if self._transport is None else httpx2.AsyncClient(transport=self._transport)
            ),
        )

    def _verifier_taille(self, demande: DemandeAnalyse[Any]) -> None:
        taille = len(demande.document.contenu)
        if taille > TAILLE_MAX_PDF_OCTETS:
            raise _panne(
                "document_trop_volumineux",
                f"Le document fait {taille} octets, au-delà de la limite du fournisseur.",
                413,
            )

    @staticmethod
    def _contenu_requete(demande: DemandeAnalyse[Any]) -> list[dict[str, Any]]:
        """Les blocs de la requête, dans l'ordre : document, consigne de sa nature, contexte,
        puis la fiche de l'étude (nouvelle analyse) ou la fiche de base (« compléter »).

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
            {"type": "text", "text": consigne_analyse(demande.nature)},
        ]
        if demande.contexte is not None:
            contenu.append({"type": "text", "text": consigne_contexte(demande.contexte)})
        if demande.fiche_etude is not None:
            texte = consigne_fiche_etude(demande.fiche_etude.model_dump_json(), demande.nature)
            contenu.append({"type": "text", "text": texte})
        if demande.resultat_precedent is not None:
            texte = consigne_fiche_de_base(demande.resultat_precedent.model_dump_json())
            contenu.append({"type": "text", "text": texte})
        return contenu

    # ------------------------------------------------------------------ exploitation de la réponse

    def _resultat[ResultatT: ResultatExtraction](
        self, demande: DemandeAnalyse[ResultatT], reponse: Any
    ) -> ResultatAnalyse[ResultatT]:
        """Fin de réponse, puis conformité au schéma — la seconde vérification de PHA-02.

        Tout rejet ici porte la consommation (`ReponseRejeteeError`) : la réponse a été servie.
        """
        usage = reponse.usage
        modele = str(reponse.model or self.modele)

        def rejet(code: str, message: str) -> ReponseRejeteeError:
            return ReponseRejeteeError(
                NOM_FOURNISSEUR,
                code,
                message,
                modele=modele,
                consommation_entree=_nombre(usage, "input_tokens"),
                consommation_sortie=_nombre(usage, "output_tokens"),
            )

        if reponse.stop_reason == "max_tokens":
            raise rejet("reponse_tronquee", "La réponse du fournisseur a été coupée avant la fin.")
        if reponse.stop_reason == "refusal":
            raise rejet("refus_fournisseur", "Le fournisseur a refusé de traiter la demande.")

        # Le bloc `text` suit les blocs `thinking` de la réflexion adaptative.
        texte = next(
            (bloc.text for bloc in reponse.content if getattr(bloc, "type", None) == "text"), None
        )
        if not texte:
            raise rejet("reponse_invalide", "Le fournisseur n'a rendu aucun résultat exploitable.")
        try:
            resultat = demande.schema.model_validate_json(texte)
        except ValidationError as exc:
            # Le détail des écarts reste hors du message : il cite les valeurs reçues, donc
            # potentiellement le contenu du document (NFR-05, NFR-08).
            raise rejet(
                "reponse_invalide",
                f"Réponse non conforme au schéma attendu ({exc.error_count()} écart(s)).",
            ) from exc

        return ResultatAnalyse(
            resultat=resultat,
            modele=modele,
            consommation_entree=_nombre(usage, "input_tokens"),
            consommation_sortie=_nombre(usage, "output_tokens"),
        )

    def _journaliser(self, reponse: Any, duree: float) -> None:
        """Modèle servi, consommation de jetons (PHA-07) et durée de l'appel (NFR-10) — jamais
        le contenu (NFR-05).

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
                "effort": self.effort,
                "consommation_entree": _nombre(usage, "input_tokens"),
                "consommation_sortie": _nombre(usage, "output_tokens"),
                "consommation_cache": _nombre(usage, "cache_read_input_tokens"),
                "fin": str(reponse.stop_reason or ""),
                "duree_ms": duree,
            },
        )


def _panne(
    code: str,
    message: str,
    status: int | None = None,
    *,
    details: dict[str, Any] | None = None,
    message_amont: str | None = None,
) -> IntegrationError:
    """Toute défaillance porte le nom du service (NFR-06, NFR-08), et le motif du fournisseur."""
    return IntegrationError(
        NOM_FOURNISSEUR,
        code,
        message,
        status,
        details=details,
        message_amont=message_amont,
    )


#: Ce que le SDK et son transport lèvent sur une défaillance — traduit par `_panne_sdk`.
_ERREURS_SDK: Final = (
    TimeoutError,
    _DelaiAvantReponseError,
    anthropic.APIConnectionError,
    anthropic.APIStatusError,
    httpx2.TransportError,
)


def _panne_sdk(exc: BaseException, *, delai: str) -> IntegrationError:
    """Traduction commune d'une exception de `_ERREURS_SDK` ; `delai` dit ce qui a expiré. Un
    refus d'accès (clé refusée, droit manquant) est signalé aux observateurs (INT-13)."""
    erreur = _traduire_sdk(exc, delai=delai)
    if erreur.status in STATUTS_ACCES_REFUSE:
        signaler_acces_refuse(erreur)
    return erreur


def _enveloppe_anthropic(
    exc: anthropic.APIStatusError,
) -> tuple[str | None, str | None, dict[str, Any]]:
    """`(error.type, error.message, details)` d'un refus du fournisseur, enveloppe
    `{"type": "error", "error": {"type", "message", "details"?}, "request_id"}` ; `details`
    garde `request_id` et `error.details.error_code` s'il y en a un."""
    erreur = exc.body.get("error") if isinstance(exc.body, dict) else None
    erreur = erreur if isinstance(erreur, dict) else {}
    type_erreur, message = erreur.get("type"), erreur.get("message")
    precisions = erreur.get("details")
    code_detail = precisions.get("error_code") if isinstance(precisions, dict) else None
    details: dict[str, Any] = {}
    if exc.request_id:
        details["request_id"] = exc.request_id
    if isinstance(code_detail, str) and code_detail:
        details["code_service"] = code_detail
    return (
        type_erreur if isinstance(type_erreur, str) and type_erreur else None,
        message if isinstance(message, str) else None,
        details,
    )


def _traduire_sdk(exc: BaseException, *, delai: str) -> IntegrationError:
    if isinstance(
        exc,
        (TimeoutError, _DelaiAvantReponseError, anthropic.APITimeoutError, httpx2.TimeoutException),
    ):
        return _panne("timeout", delai)
    if isinstance(exc, anthropic.APIStatusError):
        type_erreur, message, details = _enveloppe_anthropic(exc)
        if isinstance(exc, anthropic.AuthenticationError):
            # Distinct de « clé absente », traité dans les paramètres : ici la clé existe et le
            # fournisseur la refuse (`authentication_error`). Un administrateur la vérifie.
            return _panne(
                "cle_api_invalide",
                "La clé API est refusée par le fournisseur.",
                401,
                details=details,
                message_amont=message,
            )
        # Le code machine est `error.type` (`invalid_request_error`, `rate_limit_error`,
        # `billing_error`…), précisé parfois par `error.details.error_code`. Un même type couvre
        # plusieurs causes (schéma trop complexe, document illisible, plafond de dépense : tous
        # `invalid_request_error`) : `error.message` les dit, montré tel quel, jamais lu pour
        # en déduire une cause (cahier NFR-06).
        return _panne(
            type_erreur or f"http_{exc.status_code}",
            f"Réponse {exc.status_code} du fournisseur.",
            exc.status_code,
            details=details,
            message_amont=message,
        )
    return _panne("network_error", f"Erreur réseau vers le fournisseur : {type(exc).__name__}.")


def lister_modeles(
    cle_api: str, *, transport: httpx2.BaseTransport | None = None
) -> list[ModeleDisponible]:
    """Modèles que `cle_api` peut appeler **et** que l'analyse sait employer (ADM-04).

    `GET /v1/models`, paginé par le SDK : la liste suit les sorties et retraits d'Anthropic
    sans rien coder en dur. Seule la clé part chez le fournisseur — aucun contenu (NFR-05).
    Un modèle sans réflexion adaptative ni sortie structurée est écarté : l'analyse les exige
    toutes deux, il échouerait en `http_400`. Un modèle dont l'API ne déclare pas les
    capacités est gardé : rien ne permet de l'écarter. Les plus récents d'abord.

    Pas de middleware anti-rejeu ici : une lecture de catalogue ne coûte rien à rejouer. Un
    seul rejeu, en revanche : un écran attend la réponse.
    """
    if not cle_api.strip():
        raise ValueError("La liste des modèles exige une clé API non vide.")
    client = anthropic.Anthropic(
        api_key=cle_api.strip(),
        timeout=anthropic.Timeout(_DELAI_CATALOGUE_SECONDES, connect=_TIMEOUT_CONNEXION_SECONDES),
        max_retries=min(1, max_retries_externe()),
        http_client=None if transport is None else httpx2.Client(transport=transport),
    )
    try:
        with client:
            # `limit` au maximum de l'API : une seule page en pratique, au lieu de pages de 20.
            modeles = [
                modele
                for modele in client.models.list(limit=_TAILLE_PAGE_CATALOGUE)
                if _modele_compatible(modele)
            ]
    except _ERREURS_SDK as exc:
        raise _panne_sdk(exc, delai="Délai dépassé en lisant la liste des modèles.") from exc
    modeles.sort(key=lambda modele: modele.created_at, reverse=True)
    return [
        ModeleDisponible(id=modele.id, nom=modele.display_name or modele.id) for modele in modeles
    ]


def _modele_compatible(modele: Any) -> bool:
    """Réflexion adaptative et sortie structurée : ce que `_analyser` envoie à chaque appel."""
    capacites = modele.capabilities
    if capacites is None:
        return True
    return bool(
        capacites.thinking.types.adaptive.supported and capacites.structured_outputs.supported
    )


def _nombre(usage: Any, champ: str) -> int:
    """Compteur d'usage, ou zéro : un champ absent ne doit pas faire échouer une analyse."""
    valeur = getattr(usage, champ, 0)
    return int(valeur) if isinstance(valeur, int) else 0
