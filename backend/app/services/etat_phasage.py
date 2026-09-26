"""Ce qu'une étude montre de son phasage — forme servie à la carte et à l'admin (§5.6).

Une seule lecture pour deux surfaces (HUB-07, ADM-06) : la carte et l'admin affichent le même
état, les mêmes manques et les mêmes écarts. Seul l'aperçu diffère — l'admin affiche le payload
complet, la carte les seuls blocs de provenance phasage —, et chacun se construit ici, à partir
de la **même** projection. Un module à part de `services/analyse_phasage` parce que celui-ci
tient la machine à états et ne doit pas connaître les schémas de l'API — c'est ici que les deux
se rencontrent, et c'est ici seulement.

**Aucune lecture externe.** L'état se lit en base, et l'aperçu se construit à partir du
rapprochement conservé au dernier contrôle : ouvrir un écran ne coûte ni HubSpot, ni Drive, ni
fournisseur d'IA (NFR-10), et reste lisible quand l'un des trois est indisponible (NFR-06).
"""

from __future__ import annotations

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.constants import ETAT_ANALYSE_PRETE
from app.models import AnalysePhasage
from app.schemas.carte import (
    AnalyseCarteOut,
    EtatPhasageCarteOut,
    analyse_carte_out,
    apercu_carte_out,
)
from app.schemas.phasage import AnalyseOut, EtatPhasageOut, analyse_out, apercu_out
from app.services import analyse_phasage, etudes


def _projection(db: Session, ligne: AnalysePhasage) -> analyse_phasage.Apercu | None:
    """Projection d'une analyse `prete`, ou `None` : la matière des deux aperçus (PHA-06).

    Construite dans ce seul état : ailleurs, il n'y a rien à appliquer, donc rien à montrer —
    et une analyse `en_attente` dont on afficherait l'aperçu laisserait croire qu'elle est
    applicable.
    """
    return None if ligne.etat != ETAT_ANALYSE_PRETE else analyse_phasage.apercu(db, ligne)


def analyse_servie_sync(db: Session, ligne: AnalysePhasage) -> AnalyseOut:
    """`AnalyseOut` d'une ligne pour l'admin, aperçu **complet** compris si elle est `prete`."""
    vue = _projection(db, ligne)
    return analyse_out(
        ligne, None if vue is None else apercu_out(vue.modele, dict(vue.intervenants))
    )


async def analyse_servie(db: Session, ligne: AnalysePhasage) -> AnalyseOut:
    """Idem, hors de la boucle d'événements : la projection relit l'étude et son JSON."""
    return await run_in_threadpool(analyse_servie_sync, db, ligne)


def analyse_carte_servie_sync(db: Session, ligne: AnalysePhasage) -> AnalyseCarteOut:
    """Idem pour la carte : même état, aperçu restreint aux blocs de provenance phasage."""
    vue = _projection(db, ligne)
    return analyse_carte_out(
        ligne, None if vue is None else apercu_carte_out(vue.modele, dict(vue.intervenants))
    )


async def analyse_carte_servie(db: Session, ligne: AnalysePhasage) -> AnalyseCarteOut:
    """Idem, hors de la boucle d'événements : la projection relit l'étude et son JSON."""
    return await run_in_threadpool(analyse_carte_servie_sync, db, ligne)


def _lecture_etat(db: Session, etude_id: int) -> tuple[AnalysePhasage | None, bool, bool]:
    """Ce que la base dit du phasage d'une étude, avant toute mise en forme (PHA-03).

    L'étude est vérifiée d'abord : « étude inexistante » (404) et « étude sans analyse » sont
    deux situations distinctes, et les confondre enverrait l'utilisateur chercher au mauvais
    endroit. `phasage_attendu` dit à l'écran qu'une convention cadre n'a pas de phasage — c'est
    une information, pas une erreur, et l'écran n'a pas à proposer un dépôt qui sera refusé.
    """
    etude = etudes.obtenir(db, etude_id)
    return (
        analyse_phasage.derniere(db, etude_id),
        etude.type_contrat in analyse_phasage.TYPES_AVEC_PHASAGE,
        analyse_phasage.ouverte(db, etude_id) is None,
    )


def etat_sync(db: Session, *, etude_id: int) -> EtatPhasageOut:
    """État du phasage pour l'admin — `analyse: null` si l'étude n'en a jamais eu (PHA-03)."""
    ligne, phasage_attendu, depot_possible = _lecture_etat(db, etude_id)
    return EtatPhasageOut(
        analyse=None if ligne is None else analyse_servie_sync(db, ligne),
        phasage_attendu=phasage_attendu,
        depot_possible=depot_possible,
    )


async def etat(db: Session, *, etude_id: int) -> EtatPhasageOut:
    """Idem, hors de la boucle d'événements — SQLAlchemy est synchrone."""
    return await run_in_threadpool(etat_sync, db, etude_id=etude_id)


def etat_carte_sync(db: Session, *, etude_id: int) -> EtatPhasageCarteOut:
    """Le même état, pour la carte (HUB-07) : même lecture, aperçu de la carte."""
    ligne, phasage_attendu, depot_possible = _lecture_etat(db, etude_id)
    return EtatPhasageCarteOut(
        analyse=None if ligne is None else analyse_carte_servie_sync(db, ligne),
        phasage_attendu=phasage_attendu,
        depot_possible=depot_possible,
    )


async def etat_carte(db: Session, *, etude_id: int) -> EtatPhasageCarteOut:
    """Idem, hors de la boucle d'événements — SQLAlchemy est synchrone."""
    return await run_in_threadpool(etat_carte_sync, db, etude_id=etude_id)
