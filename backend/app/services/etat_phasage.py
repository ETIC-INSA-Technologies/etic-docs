"""Ce qu'une étude montre de son phasage — forme servie à la carte et à l'admin (§5.6).

Une seule lecture pour deux surfaces (HUB-07, ADM-06) : la carte et l'admin affichent le même
état, les mêmes manques et les mêmes écarts. Seul l'aperçu diffère — l'admin affiche le payload
complet, la carte les seuls blocs de provenance phasage —, et chacun se construit ici, à partir
de la **même** projection. Un module à part de `services/analyse_phasage` parce que celui-ci
tient la machine à états et ne doit pas connaître les schémas de l'API — c'est ici que les deux
se rencontrent, et c'est ici seulement.

**Aucune lecture externe.** L'état se lit en base, et l'aperçu comme la saisie de la répartition
se construisent à partir du complément conservé au dernier contrôle : ouvrir un écran ne coûte
ni HubSpot, ni Drive, ni fournisseur d'IA (NFR-10), et reste lisible quand l'un des trois est
indisponible (NFR-06).

**Une seule écriture possible** : une analyse `en_cours` dont la tâche ne peut plus aboutir est
fermée à la lecture (`analyse_phasage.echouer_si_interrompue`), pour que l'écran propose de
relancer plutôt que d'attendre indéfiniment.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.constants import ETAT_ANALYSE_PRETE, ETATS_ANALYSE_OUVERTS
from app.models import AnalysePhasage
from app.schemas.carte import (
    AnalyseCarteOut,
    EtatPhasageCarteOut,
    analyse_carte_out,
    apercu_carte_out,
)
from app.schemas.frais import MontantsHubSpotOut
from app.schemas.phasage import (
    AnalyseOut,
    DocumentAnalysableOut,
    EtatPhasageOut,
    analyse_out,
    apercu_out,
    changements_out,
    document_analysable_out,
)
from app.services import analyse_phasage, etudes


class _Surface[AnalyseT: BaseModel, EtatT: BaseModel]:
    """Ce qui distingue l'admin de la carte : les constructeurs de sortie, et `phasage_attendu`,
    que la carte tient du contexte (`/carte/contexte`) et ne reçoit donc pas ici.
    """

    def __init__(
        self,
        analyse: Callable[[AnalysePhasage, Any], AnalyseT],
        apercu: Callable[..., Any],
        etat: Callable[
            [AnalyseT | None, bool, bool, list[str], list[DocumentAnalysableOut]], EtatT
        ],
    ) -> None:
        self.analyse, self.apercu, self.etat = analyse, apercu, etat

    def apercu_servi(self, modele: Any, changements: analyse_phasage.Changements) -> Any:
        """Aperçu du payload projeté et ses changements."""
        return self.apercu(modele, changements_out(changements))

    def analyse_servie(self, db: Session, ligne: AnalysePhasage) -> AnalyseT:
        """Sortie d'une ligne, aperçu compris si elle est `prete` (PHA-06), avec ce que son
        application changera (PHA-09) — calculé une fois, sur ce que l'aperçu a lu.

        L'aperçu n'est construit que dans cet état : ailleurs, il n'y a rien à appliquer, et
        une analyse `en_attente` dont on afficherait l'aperçu laisserait croire qu'elle est
        applicable.
        """
        apercu = None if ligne.etat != ETAT_ANALYSE_PRETE else analyse_phasage.apercu(db, ligne)
        if apercu is None:
            return self.analyse(ligne, None)
        changements = analyse_phasage.changements(apercu)
        return self.analyse(ligne, self.apercu_servi(apercu.modele, changements))

    def etat_servi(self, db: Session, etude_id: int) -> EtatT:
        """État du phasage d'une étude — `analyse: null` si elle n'en a jamais eu (PHA-03).

        L'étude est vérifiée d'abord : « étude inexistante » (404) et « étude sans analyse »
        sont deux situations distinctes. `phasage_attendu` dit à l'admin qu'une convention
        cadre n'a pas de phasage : l'écran propose le parcours réduit de son analyse, qui ne lit
        que sa CC (§5.6) ; `natures`, ce qu'il propose au dépôt.
        """
        etude = etudes.obtenir(db, etude_id)
        analyse_phasage.echouer_si_interrompue(db, etude_id)
        ligne = analyse_phasage.de_l_etude(db, etude_id)
        return self.etat(
            None if ligne is None else self.analyse_servie(db, ligne),
            ligne is None or ligne.etat not in ETATS_ANALYSE_OUVERTS,
            analyse_phasage.attend_un_phasage(etude),
            analyse_phasage.natures_admises(etude.type_contrat),
            [
                document_analysable_out(document)
                for document in analyse_phasage.documents_analysables(db, etude)
            ],
        )


def _etat_admin(
    analyse: AnalyseOut | None,
    depot_possible: bool,
    phasage_attendu: bool,
    natures: list[str],
    documents: list[DocumentAnalysableOut],
) -> EtatPhasageOut:
    return EtatPhasageOut(
        analyse=analyse,
        depot_possible=depot_possible,
        phasage_attendu=phasage_attendu,
        natures=natures,
        documents_analysables=documents,
    )


def _etat_carte(
    analyse: AnalyseCarteOut | None,
    depot_possible: bool,
    phasage_attendu: bool,
    natures: list[str],
    documents: list[DocumentAnalysableOut],
) -> EtatPhasageCarteOut:
    """`phasage_attendu` et `natures` sont écartés : la carte tient le premier du contexte
    (`/carte/contexte`), et son dépôt passe par la page de dépôt, qui lit les secondes."""
    return EtatPhasageCarteOut(
        analyse=analyse, depot_possible=depot_possible, documents_analysables=documents
    )


class _SurfaceCarte(_Surface[AnalyseCarteOut, EtatPhasageCarteOut]):
    """La carte : même état, aperçu restreint aux blocs de provenance phasage (HUB-07), et les
    montants que l'application écrira."""

    def apercu_servi(self, modele: Any, changements: analyse_phasage.Changements) -> Any:
        """Aperçu de la carte, et les montants que l'application écrira dans HubSpot (§15.39) :
        calculés sur le payload projeté — son bloc `transaction` reflète HubSpot à la dernière
        synchronisation —, sans appel externe, avec ses changements."""
        return apercu_carte_out(
            modele,
            MontantsHubSpotOut(message=changements.message_montants),
            changements_out(changements),
        )


_ADMIN: _Surface[AnalyseOut, EtatPhasageOut] = _Surface(analyse_out, apercu_out, _etat_admin)
_CARTE: _SurfaceCarte = _SurfaceCarte(analyse_carte_out, apercu_carte_out, _etat_carte)


# Hors de la boucle d'événements : SQLAlchemy est synchrone, et la projection relit l'étude et
# son JSON.


async def analyse_servie(db: Session, ligne: AnalysePhasage) -> AnalyseOut:
    """`AnalyseOut` d'une ligne pour l'admin, aperçu **complet** compris si elle est `prete`."""
    return await run_in_threadpool(_ADMIN.analyse_servie, db, ligne)


async def analyse_carte_servie(db: Session, ligne: AnalysePhasage) -> AnalyseCarteOut:
    """Idem pour la carte."""
    return await run_in_threadpool(_CARTE.analyse_servie, db, ligne)


async def etat(db: Session, *, etude_id: int) -> EtatPhasageOut:
    """État du phasage pour l'admin (ADM-06)."""
    return await run_in_threadpool(_ADMIN.etat_servi, db, etude_id)


async def etat_carte(db: Session, *, etude_id: int) -> EtatPhasageCarteOut:
    """Le même état, pour la carte (HUB-07)."""
    return await run_in_threadpool(_CARTE.etat_servi, db, etude_id)
