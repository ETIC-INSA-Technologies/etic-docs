"""Interface neutre de « fournisseur d'IA » (INT-08).

Ce que le backend demande à une IA, et **rien de plus** : analyser un document PDF et en
rendre un résultat conforme à un schéma imposé, accompagné de la liste de ce qui manque.
Quatre entrées — le PDF, le schéma attendu, un contexte complémentaire éventuel, un résultat
précédent éventuel (PHA-05) — et une sortie : `ResultatAnalyse`.

Le vocabulaire est celui du **métier**, jamais celui d'un fournisseur : ni « message », ni
« prompt », ni « token » n'apparaissent dans cette interface. C'est ce qui permet au Lot 3
d'ajouter OpenAI (§6.6) en écrivant *une* classe de plus, sans toucher à la machine à états de
l'analyse ni aux services qui l'appellent.

Deux implémentations au Lot 2 : `claude.py` (API Anthropic, SDK officiel) et `factice.py`
(déterministe, sans réseau — la suite de tests s'exécute dessus, INT-08).

**Ce qui part chez le fournisseur (NFR-05, INT-09).** Tout ce qu'une implémentation transmet
est construit à partir de cette `DemandeAnalyse` : le PDF déposé, le contexte complémentaire
saisi par l'utilisateur et le résultat précédent. Rien d'autre n'entre dans cette structure —
elle ne porte ni identifiant de transaction, ni contact HubSpot, ni membre de l'annuaire, et
le schéma attendu (`ResultatExtraction`) interdit lui-même ces champs (`extra="forbid"`).

**Contrat d'erreur.** Une défaillance du fournisseur sort en `IntegrationError(service=…)`,
traduite au bord en `502 external_service_unavailable` comme n'importe quelle intégration
(NFR-06) ; côté analyse, c'est l'état `echouee`, relançable (PHA-03). Une demande mal formée
— PDF vide, contexte trop long, résultat précédent d'un autre schéma — est une erreur de
programmation de l'appelant, pas une panne : elle sort en `ValueError`, dès la construction
de la demande, avant tout appel sortant.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from app.schemas.extraction_phasage import Manque, ResultatExtraction

#: Longueur maximale du contexte complémentaire rédigé par l'utilisateur (PHA-05). Bornée ici
#: **aussi** : l'API la refuse en `422` au bord, et l'abstraction garantit qu'aucun chemin
#: — reprise, rejeu, test — ne peut envoyer davantage au fournisseur.
TAILLE_MAX_CONTEXTE: int = 1000

#: Type MIME du seul format analysé (PHA-01 : le phasage est un PDF).
MIME_PDF: str = "application/pdf"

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
class DemandeAnalyse[ResultatT: ResultatExtraction]:
    """Ce qu'on demande au fournisseur (INT-08) — et tout ce qu'il recevra (NFR-05).

    `schema` est le type Pydantic attendu en sortie : c'est lui qui est imposé au fournisseur
    par sa sortie structurée, **et** lui qui vérifie la réponse côté backend (PHA-02).

    `contexte_complementaire` est le texte rédigé par l'utilisateur pour lever un manque
    (PHA-05). `resultat_precedent` est le résultat conservé que le fournisseur doit reprendre
    et corriger à la lumière de ce contexte — pas une source d'information sur l'étude : le
    document reste la seule autorité.
    """

    document: DocumentAAnalyser
    schema: type[ResultatT]
    contexte_complementaire: str | None = None
    resultat_precedent: ResultatT | None = None

    def __post_init__(self) -> None:
        contexte = self.contexte_complementaire
        if contexte is not None:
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

    @property
    def complet(self) -> bool:
        """Vrai si rien ne manque — la condition d'un passage à `prete` (PHA-03)."""
        return not self.resultat.manques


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
        délai dépassé, clé refusée, réponse inexploitable ou non conforme au schéma.
        """
        ...
