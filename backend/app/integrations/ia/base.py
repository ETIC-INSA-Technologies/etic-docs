"""Interface neutre de « fournisseur d'IA » (INT-08).

Ce que le backend demande à une IA, et **rien de plus** : analyser un document PDF et en
rendre un résultat conforme à un schéma imposé, accompagné de la liste de ce qui manque.
Cinq entrées — le PDF, le schéma attendu, les contextes complémentaires éventuels, un
résultat précédent éventuel (PHA-05), les consignes en vigueur — et une sortie :
`ResultatAnalyse`.

Le vocabulaire est celui du **métier**, jamais celui d'un fournisseur : ni « message », ni
« prompt », ni « token » n'apparaissent dans cette interface. C'est ce qui permet au Lot 3
d'ajouter OpenAI (§6.6) en écrivant *une* classe de plus, sans toucher à la machine à états de
l'analyse ni aux services qui l'appellent.

Deux implémentations au Lot 2 : `claude.py` (API Anthropic, SDK officiel) et `factice.py`
(déterministe, sans réseau — la suite de tests s'exécute dessus, INT-08).

**Ce qui part chez le fournisseur (NFR-05, INT-09).** Tout ce qu'une implémentation transmet
est construit à partir de cette `DemandeAnalyse` : le PDF déposé, les contextes complémentaires
saisis par les utilisateurs, le résultat précédent et les consignes. Rien d'autre n'y entre —
elle ne porte ni identifiant de transaction, ni contact HubSpot, ni membre de l'annuaire, et
le schéma attendu (`ResultatExtraction`) interdit lui-même ces champs (`extra="forbid"`).

**Contrat d'erreur.** Une défaillance du fournisseur sort en `IntegrationError(service=…)`,
traduite au bord en `502 external_service_unavailable` comme n'importe quelle intégration
(NFR-06) ; côté analyse, c'est l'état `echouee`, relançable (PHA-03). Un appel **facturé**
dont la réponse est rejetée sort en `ReponseRejeteeError`, qui porte de quoi le compter (PHA-07).
Une demande mal formée
— PDF vide, contexte trop long, résultat précédent d'un autre schéma — est une erreur de
programmation de l'appelant, pas une panne : elle sort en `ValueError`, dès la construction
de la demande, avant tout appel sortant.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Protocol, runtime_checkable

from app.integrations.base import IntegrationError
from app.schemas.extraction_phasage import Manque, ResultatExtraction

#: Longueur maximale **de chaque** contexte complémentaire rédigé par l'utilisateur (PHA-01,
#: PHA-05) : quelques paragraphes (relevée de 1000 le 2026-10-28), pas de quoi redéfinir tout le
#: phasage. Bornée ici **aussi** : l'API la refuse en `422` au bord, et l'abstraction garantit
#: qu'aucun chemin — reprise, rejeu, test — n'envoie un contexte plus long au fournisseur. Le
#: nombre de contextes d'une analyse, et donc leur total, n'est pas borné.
TAILLE_MAX_CONTEXTE: int = 4000

#: Échéance d'un appel d'analyse entier, rejeux compris : au-delà, le fournisseur lève
#: `IntegrationError(code="timeout")`. Déclarée ici, au contrat de `FournisseurIA.analyser`, et
#: non dans un fournisseur : l'analyse du phasage en dérive le délai au-delà duquel une analyse
#: `en_cours` n'a plus de tâche pour l'achever (`analyse_phasage.DUREE_MAX_EN_COURS`).
ECHEANCE_ANALYSE_SECONDES: float = 300.0

#: Type MIME du seul format analysé (PHA-01 : le phasage est un PDF).
MIME_PDF: str = "application/pdf"

#: Taille maximale du PDF analysé, en octets — la borne du dépôt (PHA-01) **et** celle de
#: l'envoi au fournisseur, déclarée une fois. L'encodage base64 multiplie le volume par ~4/3 et
#: la requête entière est plafonnée à 32 Mo par l'API Anthropic : 20 Mio de PDF laissent la
#: marge du schéma et des consignes. Ici plutôt que dans `claude.py` : ce module ne tire pas le
#: SDK, et le service d'analyse peut l'importer.
TAILLE_MAX_PDF_OCTETS: int = 20 * 1024 * 1024

#: Signature d'un fichier PDF. Vérifiée avant l'appel : un fichier qui n'en est pas un ferait
#: payer un aller-retour au fournisseur pour un refus que l'on sait donner ici.
_ENTETE_PDF: bytes = b"%PDF-"

#: Fenêtre de recherche de la signature. La norme tolère des octets avant l'en-tête, et les
#: lecteurs la cherchent dans le premier kilo-octet : exiger l'octet 0 ferait refuser des PDF
#: parfaitement lisibles, produits par des outils bavards.
_FENETRE_ENTETE_PDF: int = 1024


@dataclass(frozen=True, slots=True)
class DocumentAAnalyser:
    """Le document soumis à l'analyse — son contenu et son nom, rien de plus.

    `contenu` est en mémoire et non en flux, contrairement au dossier de signature
    (`integrations/signature/base.py`) : une API d'IA reçoit le document **encodé dans le
    corps de la requête**, il doit donc y être entier de toute façon. Le champ est exclu du
    `repr` — un PDF de plusieurs mégaoctets dans une trace de log est une fuite de bruit, et
    potentiellement de données personnelles (NFR-05, NFR-08).
    """

    nom: str
    contenu: bytes = field(repr=False)
    mime_type: str = MIME_PDF

    def __post_init__(self) -> None:
        if not self.nom.strip():
            raise ValueError("Le document à analyser doit porter un nom.")
        if self.mime_type != MIME_PDF:
            raise ValueError(f"Seul le format PDF est analysé (reçu : {self.mime_type}).")
        if _ENTETE_PDF not in self.contenu[:_FENETRE_ENTETE_PDF]:
            raise ValueError("Le document à analyser n'est pas un PDF.")


@dataclass(frozen=True, slots=True)
class Consignes:
    """Les quatre textes en vigueur pour une analyse. Sans défaut : chaque analyse a les siens
    (ceux du code dans `prompt.py`, ou ceux réglés par un administrateur), et une analyse qui
    les oublierait ne partirait pas avec ceux d'une autre.

    Les noms des champs sont aussi les derniers segments des clés de réglage
    (`ia.prompt.<analyse>.<champ>`, `services/prompts_ia.py`).
    """

    systeme: str
    analyse: str
    introduction_contextes: str
    introduction_fiche_precedente: str

    def __post_init__(self) -> None:
        for champ in fields(self):
            if not getattr(self, champ.name).strip():
                raise ValueError(f"La consigne « {champ.name} » est vide.")


@dataclass(frozen=True, slots=True)
class DemandeAnalyse[ResultatT: ResultatExtraction]:
    """Ce qu'on demande au fournisseur (INT-08) — et tout ce qu'il recevra (NFR-05).

    `schema` est le type Pydantic attendu en sortie : c'est lui qui est imposé au fournisseur
    par sa sortie structurée, **et** lui qui vérifie la réponse côté backend (PHA-02).

    `contextes` sont les textes rédigés par les utilisateurs, au dépôt (PHA-01) ou pour lever un
    manque (PHA-05), **tous**, du plus ancien au plus récent ; au premier appel, ils viennent
    sans `resultat_precedent` : un second « compléter » ne doit pas faire perdre
    ce que le premier avait apporté. `resultat_precedent` est le résultat conservé que le
    fournisseur doit reprendre et corriger à la lumière de ces contextes — pas une source
    d'information sur l'étude : le document et les contextes restent les seules autorités.
    """

    document: DocumentAAnalyser
    schema: type[ResultatT]
    contextes: tuple[str, ...] = ()
    resultat_precedent: ResultatT | None = None
    #: Textes donnés au modèle, en vigueur pour cette analyse (`services/prompts_ia.py`).
    consignes: Consignes = field(kw_only=True)

    def __post_init__(self) -> None:
        for contexte in self.contextes:
            if not contexte.strip():
                raise ValueError("Un contexte complémentaire vide ne se transmet pas.")
            if len(contexte) > TAILLE_MAX_CONTEXTE:
                raise ValueError(
                    "Le contexte complémentaire dépasse "
                    f"{TAILLE_MAX_CONTEXTE} caractères ({len(contexte)})."
                )
        if self.resultat_precedent is not None and not isinstance(
            self.resultat_precedent, self.schema
        ):
            raise ValueError("Le résultat précédent n'est pas du schéma attendu.")


@dataclass(frozen=True, slots=True)
class ResultatAnalyse[ResultatT: ResultatExtraction]:
    """Ce que le fournisseur rend : le résultat validé, et de quoi le tracer (PHA-07).

    `modele` est le modèle **réellement servi**, tel que le fournisseur le déclare, et non
    celui qui a été demandé : c'est lui qui doit figurer au journal.

    Les consommations sont nommées `consommation_*` et non `jetons_*` à dessein : le formatter
    de log masque toute clé contenant « jeton » ou « token » (`core/logging.py`), et PHA-07
    exige précisément que ces nombres soient lisibles.
    """

    resultat: ResultatT
    modele: str
    consommation_entree: int = 0
    consommation_sortie: int = 0

    @property
    def manques(self) -> tuple[Manque, ...]:
        """La liste des manques (INT-08) — lue dans le résultat, jamais recopiée à côté.

        Une seconde liste, tenue en parallèle du résultat, finirait par en diverger : ici,
        l'aperçu (PHA-06) et le résultat persisté disent forcément la même chose.
        """
        return tuple(self.resultat.manques)


@dataclass(frozen=True, slots=True)
class ModeleDisponible:
    """Un modèle que la clé enregistrée peut appeler, proposé au réglage du modèle (ADM-04).

    `id` est ce qui s'enregistre dans `ia.modele` ; `nom`, ce qui s'affiche.
    """

    id: str
    nom: str


class ReponseRejeteeError(IntegrationError):
    """Appel **facturé** dont la réponse est inexploitable : tronquée, refusée, hors schéma.

    Une panne ordinaire (`IntegrationError`) ne coûte rien de connu ; celle-ci a été servie et
    payée. Elle porte donc ce que `ResultatAnalyse` aurait porté — modèle servi et
    consommations — pour que l'analyse compte l'appel et le journalise (PHA-07) au lieu de ne
    montrer, dans le journal d'audit, qu'un dépôt suivi d'un échec.
    """

    def __init__(
        self,
        service: str,
        code: str,
        message: str,
        *,
        modele: str,
        consommation_entree: int = 0,
        consommation_sortie: int = 0,
    ) -> None:
        super().__init__(service, code, message)
        self.modele = modele
        self.consommation_entree = consommation_entree
        self.consommation_sortie = consommation_sortie


@runtime_checkable
class FournisseurIA(Protocol):
    """Ce qu'ETIC Docs attend d'un fournisseur d'IA — une seule opération (INT-08).

    `nom` identifie le fournisseur dans les logs et dans `IntegrationError.service` (NFR-08).

    Toute méthode supplémentaire serait une supposition sur un contrat que le Lot 2 n'a pas à
    connaître : l'analyse du phasage (§5.6) ne fait qu'une chose, soumettre un document et en
    recevoir une extraction.
    """

    nom: str

    async def analyser[ResultatT: ResultatExtraction](
        self, demande: DemandeAnalyse[ResultatT]
    ) -> ResultatAnalyse[ResultatT]:
        """Analyse le document et rend un résultat **validé** contre `demande.schema`.

        Lève `IntegrationError(service=self.nom, …)` sur toute défaillance : indisponibilité,
        délai dépassé, clé refusée ; `ReponseRejeteeError` quand la réponse, reçue et facturée, est
        inexploitable ou non conforme au schéma.
        """
        ...
