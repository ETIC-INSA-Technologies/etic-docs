"""Journal des erreurs — cahier ADM-07 (`DATABASE.md` §4.21, `ARCHITECTURE.md` §3.4).

**Tout** log du backend de niveau `WARNING` ou plus — et un log `INFO` marqué `AU_JOURNAL_ERREURS`,
en gravité « info » — est recopié dans la table `erreurs`, pour
qu'un administrateur le voie dans l'admin sans accès aux journaux du conteneur : un handler de
`logging` posé sur la racine (`demarrer`, appelé par le `lifespan`). Le journal d'audit, lui,
reste réservé aux actions qui ont eu lieu (cahier §5.1.1).

**Deux étiquettes** classent chaque erreur : le **domaine** fonctionnel qui l'a émise, déduit du
logger (`DOMAINES_PAR_LOGGER` ; à défaut `systeme`), et le **service externe** en cause, lu dans
le `service` du log ou de l'exception, à défaut déduit du module (`service_du_logger`).

**Regroupement** : une erreur se reconnaît à son `empreinte` (logger, gabarit du message, niveau,
service, code, type et origine de l'exception) — jamais aux valeurs d'une occurrence. Tant
qu'elle n'est pas traitée, chaque répétition incrémente `occurrences` et remplace message,
contexte et trace par les siens ; traitée, sa récidive ouvre une nouvelle ligne.

**Jamais bloquant** : `emit` ne fait que mettre l'occurrence en file ; un fil dédié l'écrit, dans
sa propre session — la requête qui a journalisé ne paie ni l'écriture ni sa panne, et une
transaction annulée n'emporte pas l'erreur qui l'a fait échouer. File pleine (base en panne) :
l'occurrence est perdue, comptée dans `perdues`. Ni ce que ce module journalise, ni ce qui se
journalise dans le fil d'écriture n'y entre : une base en panne s'alimenterait elle-même.

**PostgreSQL seulement** : sur SQLite (suite de tests, démo locale), toutes les sessions
partagent une connexion (`core/db.py`) ; un second fil y validerait la transaction d'une requête
en cours. Le journal n'y démarre pas, ses tests appellent `JournalErreurs.vider`.

**Données** : message, contexte et trace sont masqués comme dans les logs (NFR-08 : secrets,
query strings) ; le journal ne contient rien que les logs du conteneur ne contiennent déjà, et
le purge `CONSERVATION_ERREURS_JOURS` après la dernière occurrence (NFR-05).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import queue
import threading
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from sqlalchemy import ColumnElement, case, delete, or_, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.core.constants import (
    CONSERVATION_ERREURS_JOURS,
    DOMAINE_ERREUR_SYSTEME,
    NIVEAUX_ERREUR,
    SERVICES_ERREUR,
)
from app.core.db import SessionLocal, engine
from app.core.horloge import maintenant
from app.core.logging import (
    AU_JOURNAL_ERREURS,
    HORS_JOURNAL_ERREURS,
    contexte_masque,
    get_correlation_id,
    masquer_query_strings,
    trace_masquee,
)
from app.integrations.base import SERVICE_ANNUAIRE, SERVICE_DRIVE
from app.models import Erreur
from app.services.tri import motif_recherche, ordonner, paginer

logger = logging.getLogger(__name__)

#: Domaine de chaque logger, par préfixe de nom (le plus long l'emporte). Un module qui journalise
#: et n'est classé nulle part tombe dans `systeme` : un test oblige à classer ceux de
#: `services/`, `integrations/` et `auth/`.
DOMAINES_PAR_LOGGER: Final[dict[str, str]] = {
    "app.services.signature": "signature",
    "app.integrations.signature": "signature",
    "app.services.notifications_slack": "slack",
    "app.services.canal_intervenants": "slack",
    "app.integrations.slack": "slack",
    "app.services.analyse_phasage": "phasage",
    "app.services.contexte_etude": "phasage",
    "app.integrations.ia": "phasage",
    "app.services.generation": "generation",
    "app.services.documents": "generation",
    "app.services.suppression_document": "generation",
    "app.services.renommage_document": "generation",
    "app.services.retribution": "generation",
    "app.services.balises": "generation",
    "app.integrations.docs_slides": "generation",
    "app.integrations.drive": "generation",
    "app.services.etudes": "synchronisation",
    "app.services.etudes_json": "synchronisation",
    "app.services.coherence_json": "synchronisation",
    "app.services.correspondance_hubspot": "synchronisation",
    "app.services.creation_etude": "synchronisation",
    "app.services.incoherences": "synchronisation",
    "app.services.montants_hubspot": "synchronisation",
    "app.services.noms_intervenants": "synchronisation",
    "app.services.synchronisation_action": "synchronisation",
    "app.integrations.hubspot": "synchronisation",
    "app.auth": "authentification",
    # Bibliothèque partagée de la session de l'admin (`auth/sso.py`) : SSO, jetons, droits.
    "etic_auth": "authentification",
    "app.services.liaisons_compte": "authentification",
    "app.integrations.annuaire": "authentification",
    "app.services.noms_membres": "authentification",
    "app.core.errors": "api",
    "app.core.limitation_debit": "api",
    "app.core.chronometrage": "api",
    "app.main": "api",
}

#: Loggers de bibliothèques tenus hors du journal, comme les tentatives de nos clients
#: d'`integrations/` : `googleapiclient.http` n'y écrit que ses nouvelles tentatives (connexion
#: rompue, `429`, `5xx`) et les `403` que `DriveClient` traduit et inscrit lui-même.
LOGGERS_HORS_JOURNAL: Final[frozenset[str]] = frozenset({"googleapiclient.http"})

#: Noms de service des logs et des `IntegrationError` (`integrations/base.py::SERVICE_*`), et
#: noms des modules de `integrations/` et `auth/`, rapportés aux étiquettes du journal.
ALIAS_SERVICES: Final[dict[str, str]] = {
    **{service: service for service in SERVICES_ERREUR},
    SERVICE_DRIVE: "google",
    "docs_slides": "google",
    SERVICE_ANNUAIRE: "etic_members",
    # `integrations/ia/claude.py::NOM_FOURNISSEUR`, non importé : il charge le SDK.
    "claude": "ia",
}

#: Bornes d'une occurrence : un log ne doit pas pouvoir remplir la base.
LONGUEUR_MAX_MESSAGE: Final[int] = 1000
LONGUEUR_MAX_TRACE: Final[int] = 20_000
LONGUEUR_MAX_DETAILS: Final[int] = 8_000

#: Occurrences en attente d'écriture au plus ; au-delà (base en panne), elles sont perdues.
CAPACITE_FILE: Final[int] = 1000
#: Occurrences écrites au plus par transaction.
LOT_ECRITURE: Final[int] = 100
#: Intervalle entre deux purges, en secondes (la première a lieu au démarrage).
PERIODE_PURGE_SECONDES: Final[float] = 24 * 3600.0

#: Clés de tri de la liste (`?tri=`). Miroir de `schemas.erreur.TriErreurs`.
TRIS: Final[dict[str, tuple[Any, ...]]] = {
    "derniere_occurrence": (Erreur.derniere_occurrence,),
    "premiere_occurrence": (Erreur.premiere_occurrence,),
    "occurrences": (Erreur.occurrences,),
    # Par gravité, pas par ordre alphabétique (« info » tomberait entre « error » et « warning »).
    "niveau": (case({n: rang for rang, n in enumerate(NIVEAUX_ERREUR)}, value=Erreur.niveau),),
    "domaine": (Erreur.domaine, Erreur.service),
    "service": (Erreur.service,),
}

_FIN: Final = object()


# --- Une occurrence -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Occurrence:
    """Ce qu'un enregistrement de log donne au journal, lu dans le fil qui l'a émis."""

    empreinte: str
    niveau: str
    domaine: str
    service: str | None
    code: str | None
    logger: str
    source: str
    message: str
    details: dict[str, Any] | None
    trace: str | None
    correlation_id: str | None
    instant: datetime


def _selon_prefixe(table: dict[str, str], nom: str) -> str | None:
    """Valeur du plus long préfixe de `nom` (par segments : `app.services.etudes` ne couvre pas
    `app.services.etudes_json`)."""
    segments = nom.split(".")
    for fin in range(len(segments), 0, -1):
        valeur = table.get(".".join(segments[:fin]))
        if valeur is not None:
            return valeur
    return None


def domaine_du_logger(nom: str) -> str:
    return _selon_prefixe(DOMAINES_PAR_LOGGER, nom) or DOMAINE_ERREUR_SYSTEME


def _niveau(record: logging.LogRecord) -> str:
    if record.levelno >= logging.CRITICAL:
        return "critical"
    if record.levelno >= logging.ERROR:
        return "error"
    if record.levelno >= logging.WARNING:
        return "warning"
    return "info"


def _texte(valeur: Any) -> str | None:
    return valeur if isinstance(valeur, str) and valeur else None


def service_du_logger(nom: str) -> str | None:
    """Service d'un module de `integrations/` ou `auth/` (`app.integrations.drive` : Google), ou
    de la bibliothèque `etic_auth`, qui ne parle qu'à ETIC Members."""
    segments = nom.split(".")
    if segments[0] == "etic_auth":
        return ALIAS_SERVICES[SERVICE_ANNUAIRE]
    if len(segments) < 3 or segments[1] not in {"integrations", "auth"}:
        return None
    return ALIAS_SERVICES.get(segments[2])


def _service(record: logging.LogRecord, exception: BaseException | None) -> str | None:
    nomme = _texte(getattr(record, "service", None)) or _texte(getattr(exception, "service", None))
    if nomme is not None:
        return ALIAS_SERVICES.get(nomme)
    return service_du_logger(record.name)


def _origine(exception: BaseException | None) -> str | None:
    """`fichier:ligne` du point où l'exception a été levée : deux `500` de même type nés à deux
    endroits sont deux erreurs."""
    cadre = exception.__traceback__ if exception is not None else None
    if cadre is None:
        return None
    while cadre.tb_next is not None:
        cadre = cadre.tb_next
    return f"{cadre.tb_frame.f_code.co_filename.rsplit('/', 1)[-1]}:{cadre.tb_lineno}"


def _details(record: logging.LogRecord) -> dict[str, Any] | None:
    contexte = contexte_masque(record)
    if not contexte:
        return None
    texte = json.dumps(contexte, ensure_ascii=False, default=str)
    if len(texte) > LONGUEUR_MAX_DETAILS:
        return {"tronque": texte[:LONGUEUR_MAX_DETAILS]}
    # Repasse par JSON : un `extra` non sérialisable devient sa représentation texte.
    return json.loads(texte)


def occurrence_de(record: logging.LogRecord) -> Occurrence:
    exception = record.exc_info[1] if record.exc_info else None
    niveau = _niveau(record)
    service = _service(record, exception)
    code = _texte(getattr(record, "code", None)) or _texte(getattr(exception, "code", None))
    gabarit = record.msg if isinstance(record.msg, str) else type(record.msg).__name__
    type_exception = type(exception).__name__ if exception is not None else None
    empreinte = hashlib.sha256(
        "\x1f".join(
            str(partie)
            for partie in (
                record.name,
                gabarit,
                niveau,
                service,
                code,
                type_exception,
                _origine(exception),
            )
        ).encode()
    ).hexdigest()
    try:
        message = record.getMessage()
    except Exception:  # arguments qui ne correspondent pas au gabarit
        message = gabarit
    trace = trace_masquee(record)
    if trace is None and record.stack_info:
        trace = masquer_query_strings(record.stack_info)
    if trace is not None:
        # La fin d'une trace est ce qui la rend utile : c'est elle qu'on garde.
        trace = trace[-LONGUEUR_MAX_TRACE:]
    return Occurrence(
        empreinte=empreinte,
        niveau=niveau,
        domaine=domaine_du_logger(record.name),
        service=service,
        code=code,
        logger=record.name,
        source=f"{record.module}:{record.lineno}",
        message=masquer_query_strings(message)[:LONGUEUR_MAX_MESSAGE],
        details=_details(record),
        trace=trace,
        correlation_id=get_correlation_id(),
        instant=datetime.fromtimestamp(record.created, tz=UTC),
    )


# --- Écriture -------------------------------------------------------------------------------


def enregistrer(db: Session, occurrences: Sequence[Occurrence]) -> None:
    """Ajoute des occurrences **de même empreinte**, dans l'ordre, à l'erreur ouverte qui la
    porte, ou ouvre l'erreur : la dernière donne message, contexte et trace.

    Un `INSERT … ON CONFLICT` sur l'index partiel de l'erreur ouverte (`uq_erreurs_ouverte`) :
    deux écritures simultanées ne peuvent pas ouvrir deux lignes. Sans commit : l'appelant valide.
    """
    champs = asdict(occurrences[-1])
    derniere = champs.pop("instant")
    inserer = postgresql.insert if db.get_bind().dialect.name == "postgresql" else sqlite.insert
    requete = inserer(Erreur).values(
        **champs,
        occurrences=len(occurrences),
        premiere_occurrence=occurrences[0].instant,
        derniere_occurrence=derniere,
    )
    nouvelle = requete.excluded
    db.execute(
        requete.on_conflict_do_update(
            index_elements=[Erreur.empreinte],
            index_where=Erreur.traitee_le.is_(None),
            set_={
                "occurrences": Erreur.occurrences + nouvelle.occurrences,
                "derniere_occurrence": nouvelle.derniere_occurrence,
                "source": nouvelle.source,
                "message": nouvelle.message,
                "details": nouvelle.details,
                "trace": nouvelle.trace,
                "correlation_id": nouvelle.correlation_id,
            },
        )
    )


def purger(db: Session, *, instant: datetime | None = None) -> int:
    """Supprime les erreurs dont la dernière occurrence a plus de `CONSERVATION_ERREURS_JOURS`,
    traitées ou non ; rend leur nombre. Sans commit."""
    limite = (instant or maintenant()) - timedelta(days=CONSERVATION_ERREURS_JOURS)
    resultat = db.execute(delete(Erreur).where(Erreur.derniere_occurrence < limite))
    return resultat.rowcount  # type: ignore[attr-defined]


class JournalErreurs(logging.Handler):
    """Handler de la racine : met en file chaque log `WARNING`+, et chaque log marqué
    `AU_JOURNAL_ERREURS` ; un fil l'écrit en base."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.file: queue.Queue[Any] = queue.Queue(maxsize=CAPACITE_FILE)
        #: Fil d'écriture, posé par `demarrer` ; aucun dans les tests (`vider`).
        self.fil: threading.Thread | None = None
        self._derniere_purge: float | None = None
        #: Occurrences perdues faute de place dans la file (base en panne).
        self.perdues = 0

    def filter(self, record: logging.LogRecord) -> bool | logging.LogRecord:
        """Sous `WARNING`, seule une ligne marquée `AU_JOURNAL_ERREURS` passe — tranché avant le
        verrou de `handle`, que chaque ligne `INFO` du backend traverserait sinon."""
        if record.levelno < logging.WARNING and not getattr(record, AU_JOURNAL_ERREURS, False):
            return False
        return super().filter(record)

    def emit(self, record: logging.LogRecord) -> None:
        # Ni ce que le journal écrit de lui-même, ni ce que la base ou SQLAlchemy journalisent
        # pendant qu'il écrit : une base en panne s'alimenterait sinon elle-même. Ni ce que son
        # émetteur a exclu (`HORS_JOURNAL_ERREURS`, `LOGGERS_HORS_JOURNAL`), ni une exception
        # déjà au journal (`journalisee`, posé par la couche qui l'y a mise).
        if (
            record.name == __name__
            or threading.current_thread() is self.fil
            or getattr(record, HORS_JOURNAL_ERREURS, False)
            or record.name in LOGGERS_HORS_JOURNAL
            or (record.exc_info and getattr(record.exc_info[1], "journalisee", False))
        ):
            return
        # File pleine : rien à préparer, l'occurrence serait perdue de toute façon.
        if self.file.full():
            self.perdues += 1
            return
        try:
            occurrence = occurrence_de(record)
        except Exception:
            self.handleError(record)
            return
        try:
            self.file.put_nowait(occurrence)
        except queue.Full:
            self.perdues += 1

    def vider(self) -> int:
        """Écrit, dans le fil appelant, tout ce qui est en file ; rend le nombre d'occurrences
        (tests : sur SQLite, le journal n'a pas de fil)."""
        total = 0
        while lot := self._completer([]):
            self._ecrire(lot)
            total += len(lot)
        return total

    def _completer(self, lot: list[Any]) -> list[Any]:
        while len(lot) < LOT_ECRITURE:
            try:
                lot.append(self.file.get_nowait())
            except queue.Empty:
                break
        return lot

    def boucle(self) -> None:
        """Corps du fil d'écriture : purge si elle est due, puis écrit par lots jusqu'à `_FIN`."""
        while True:
            self._purger_si_du()
            try:
                premier = self.file.get(timeout=PERIODE_PURGE_SECONDES / 24)
            except queue.Empty:
                continue
            lot = self._completer([premier])
            self._ecrire([element for element in lot if element is not _FIN])
            if any(element is _FIN for element in lot):
                return

    def _ecrire(self, lot: Sequence[Occurrence]) -> None:
        """Une transaction par lot, un `INSERT` par empreinte : une rafale de la même erreur
        n'écrit qu'une fois."""
        if not lot:
            return
        par_empreinte: dict[str, list[Occurrence]] = {}
        for occurrence in lot:
            par_empreinte.setdefault(occurrence.empreinte, []).append(occurrence)
        try:
            with SessionLocal() as db:
                for occurrences in par_empreinte.values():
                    enregistrer(db, occurrences)
                db.commit()
        except Exception:
            logger.exception(
                "journal des erreurs : occurrences non écrites", extra={"nombre": len(lot)}
            )

    def _purger_si_du(self) -> None:
        horloge = time.monotonic()
        if (
            self._derniere_purge is not None
            and horloge - self._derniere_purge < PERIODE_PURGE_SECONDES
        ):
            return
        self._derniere_purge = horloge
        try:
            with SessionLocal() as db:
                purgees = purger(db)
                db.commit()
        except Exception:
            logger.exception("journal des erreurs : purge en échec")
            return
        if purgees:
            logger.info("journal des erreurs purgé", extra={"nombre": purgees})


_journal: JournalErreurs | None = None


def demarrer() -> JournalErreurs | None:
    """Pose le handler sur la racine et lance son fil — appelé une fois par le `lifespan`.
    Rien sur SQLite (voir la docstring du module)."""
    global _journal
    if engine.dialect.name == "sqlite":
        return None
    _journal = JournalErreurs()
    _journal.fil = threading.Thread(target=_journal.boucle, name="journal-erreurs", daemon=True)
    _journal.fil.start()
    logging.getLogger().addHandler(_journal)
    return _journal


def arreter(delai: float = 5.0) -> None:
    """Retire le handler, écrit ce qui reste en file (dans la limite de `delai`) et arrête le
    fil."""
    global _journal
    if _journal is None or _journal.fil is None:
        return
    logging.getLogger().removeHandler(_journal)
    with contextlib.suppress(queue.Full):
        _journal.file.put(_FIN, timeout=delai)
    _journal.fil.join(timeout=delai)
    _journal = None


# --- Consultation et traitement -------------------------------------------------------------


def _conditions(
    *,
    traitee: bool | None,
    niveau: str | None,
    domaine: str | None,
    service: str | None,
    recherche: str | None = None,
) -> list[ColumnElement[bool]]:
    """Les filtres de la liste, partagés par le marquage en masse."""
    conditions: list[ColumnElement[bool]] = []
    if traitee is not None:
        conditions.append(
            Erreur.traitee_le.is_not(None) if traitee else Erreur.traitee_le.is_(None)
        )
    if niveau:
        conditions.append(Erreur.niveau == niveau)
    if domaine:
        conditions.append(Erreur.domaine == domaine)
    if service:
        conditions.append(Erreur.service == service)
    if recherche:
        motif = motif_recherche(recherche)
        conditions.append(
            or_(
                *(
                    colonne.ilike(motif, escape="\\")
                    for colonne in (Erreur.message, Erreur.logger, Erreur.code)
                ),
                Erreur.correlation_id == recherche.strip(),
            )
        )
    return conditions


def lister(
    db: Session,
    *,
    traitee: bool | None = None,
    niveau: str | None = None,
    domaine: str | None = None,
    service: str | None = None,
    recherche: str | None = None,
    tri: str = "derniere_occurrence",
    sens: str = "desc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[Sequence[Erreur], int]:
    """Erreurs filtrées, la plus récente d'abord par défaut, et leur total avant pagination."""
    requete = select(Erreur).where(
        *_conditions(
            traitee=traitee, niveau=niveau, domaine=domaine, service=service, recherche=recherche
        )
    )
    return paginer(
        db,
        requete,
        ordre=ordonner(TRIS, tri=tri, sens=sens, departage=Erreur.id),
        limit=limit,
        offset=offset,
    )


def marquer_traitees(
    db: Session,
    *,
    membre_id: str,
    ids: Sequence[int] | None = None,
    niveau: str | None = None,
    domaine: str | None = None,
    service: str | None = None,
    recherche: str | None = None,
) -> int:
    """Marque traitées les erreurs **ouvertes** désignées — par `ids`, sinon toutes celles des
    filtres de la liste — et rend leur nombre. Une erreur déjà traitée garde son marquage."""
    conditions = (
        [Erreur.traitee_le.is_(None), Erreur.id.in_(ids)]
        if ids is not None
        else _conditions(
            traitee=False, niveau=niveau, domaine=domaine, service=service, recherche=recherche
        )
    )
    requete = update(Erreur).where(*conditions)
    resultat = db.execute(
        requete.values(traitee_le=maintenant(), traitee_par=membre_id).execution_options(
            synchronize_session=False
        )
    )
    return resultat.rowcount  # type: ignore[attr-defined]
