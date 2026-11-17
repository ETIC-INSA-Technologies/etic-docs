"""Montants de l'étude écrits dans HubSpot — seul stockage des montants (§15.39).

Le budget n'a qu'une valeur que le commercial détermine : le **montant total sans frais**, qui
est le prix des phases facturées du phasage. Les deux frais suivent chacun leur **règle** — un
pourcentage du montant total, ou le montant que porte HubSpot —, et le montant de la
transaction est la somme. HubSpot porte les montants, et ETIC Docs n'en garde **aucune copie
modifiable** : le bloc `transaction` du JSON d'étude n'est que leur reflet, réécrit à chaque
resynchronisation ; seules les règles des frais vivent dans le JSON (`regles_frais`), sans
montant.

**Un seul calcul** (`montants_cibles`, `proprietes_cibles`) pour les trois gestes qui écrivent
ici, et nulle part ailleurs :

- l'**application du phasage** (PHA-06, `services/analyse_phasage.py`) : le prix et les JEH des
  phases facturées, les frais selon leur règle et le montant partent dans la transaction ;
- la **fixation des frais** (HUB-11, `services/frais.py`) : la saisie devient la règle, et le
  même calcul écrit ;
- l'**alignement des montants** (§5.1.1), correction proposée par la carte quand le phasage ou
  le montant ne concordent plus avec la transaction — une saisie à la main dans HubSpot. Il
  écrit ce qu'écrit l'application.

**Un seul écart** (`ecart`) répond à « qu'est-ce qui change dans HubSpot ? » : l'écriture
n'envoie que lui, et les textes qui l'annoncent — le bouton d'alignement, l'aperçu du phasage
(`annoncer`, `message_montants`, `differences_analyse.proprietes_hubspot`) — le rédigent
(`rediger`). Montants, et dates et garantie écrites avec eux (PHA-09), y sont des propriétés de
la cible comme les autres : une table (`PROPRIETES_ECRITES`) dit comment chacune se lit, se compare,
s'écrit et se rédige.

**Règle effective** d'un frais (`regles_effectives`) : celle que la fixation a enregistrée — sauf
une règle « montant » dont HubSpot ne porte plus le frais — ; à défaut, le montant de HubSpot si
la transaction porte ce frais (0 compris) — rien ne change en silence sur une étude ancienne — ;
sinon le pourcentage par défaut des Paramètres (ADM-04).

**Une seule écriture** (`ecrire`) pour les quatre gestes — les trois ci-dessus et la correction
des phases (GEN-17). Elle ne porte que les propriétés et les lignes qui changent, est journalisée
avec leurs valeurs avant et après (NFR-04), puis suivie d'une resynchronisation sur la
transaction écrite : le JSON et ses incohérences sont aussitôt à jour ; rien ne change, rien
n'est écrit ni resynchronisé. **Une écriture refusée fait échouer le geste** : ce qu'elle avait
déjà écrit dans HubSpot est défait, rien n'est enregistré dans ETIC Docs, et la réponse est un
`502` qui dit pourquoi. Une panne de la seule resynchronisation qui suit laisse HubSpot juste et
le JSON en retard d'une synchronisation — la suivante le rattrape. Seule la suppression des
lignes en trop, qui ne se défait pas, vient après la validation du geste : une panne y laisse une
ancienne ligne, que les contrôles signalent et que l'alignement retire.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import date
from functools import partial
from types import MappingProxyType
from typing import Any, Final, Literal

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import libelles
from app.core.constants import (
    CONTROLE_LIGNES_PHASES,
    CONTROLE_PRIX_TOTAL,
    CONTROLE_TOTAL_JEH,
    INCOHERENCE_MONTANT_INCOHERENT,
    INCOHERENCE_PHASAGE_INCOHERENT,
    PROPRIETE_NB_JEH,
    PROPRIETE_PRIX_TOTAL,
)
from app.core.errors import AppError
from app.core.nombres import ecrire_nombre
from app.core.typographie import date_courte, duree_en_mois, montant_ecran
from app.integrations.base import IntegrationError, traduire_en_app_error
from app.integrations.hubspot import HubSpotClient
from app.models import EtudeJson, Incoherence
from app.schemas.etude_json import EtudeJsonV7, RegleFrais
from app.services import audit, coherence_json, etudes, etudes_json, lignes_hubspot, parametres
from app.services.acompte import prix_sans_frais

logger = logging.getLogger(__name__)

#: Propriété HubSpot du montant de la transaction, frais compris.
PROPRIETE_MONTANT: Final[str] = coherence_json.PROPRIETES_MONTANTS["montant"]

#: Clé d'un frais (`coherence_json.FRAIS`) → réglage de son pourcentage par défaut (ADM-04).
CLES_POURCENTAGES_DEFAUTS: Final[dict[str, str]] = {
    "frais_gestion": parametres.CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT,
    "eco_participation": parametres.CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT,
}

#: D'où vient la règle effective d'un frais : enregistrée par la fixation, déduite du montant
#: que porte HubSpot, ou pourcentage par défaut des Paramètres.
ProvenanceRegle = Literal["enregistree", "hubspot", "defaut"]
#: D'où vient le montant total sans frais : le prix des phases facturées, ou, sans phases, la
#: valeur saisie dans HubSpot.
ProvenanceSansFrais = Literal["phasage", "hubspot"]


# --- Règles des frais -----------------------------------------------------------------------


def pourcentages_defauts(db: Session, *, lus: parametres.Lus = None) -> dict[str, float]:
    """Pourcentages par défaut des frais (ADM-04), en % du montant total, par clé de frais : la
    règle d'un frais que ni la fixation ni la transaction ne fixent. `lus` : les réglages déjà
    lus par l'appelant (`parametres.valeurs`), sinon lus ici en une fois."""
    if lus is None:
        lus = parametres.valeurs(db, CLES_POURCENTAGES_DEFAUTS.values())
    return {
        "frais_gestion": parametres.pourcentage_frais_gestion_defaut(db, lus=lus),
        "eco_participation": parametres.pourcentage_eco_participation_defaut(db, lus=lus),
    }


@dataclass(frozen=True, slots=True)
class RegleEffective:
    """Règle effective d'un frais, et sa provenance (`ProvenanceRegle`)."""

    regle: RegleFrais
    provenance: ProvenanceRegle


def regles_effectives(
    modele: EtudeJsonV7, defauts: Mapping[str, float]
) -> dict[str, RegleEffective]:
    """Règle effective de chaque frais, par clé, et sa provenance (§15.39).

    La règle enregistrée par la fixation des frais ; sans elle, `montant` si la transaction
    porte déjà ce frais — 0 compris, un montant négocié à zéro : une étude ancienne garde ses
    frais —, sinon le pourcentage par défaut des Paramètres. Une règle enregistrée en `montant`
    que la transaction ne porte plus (vidé à la main dans HubSpot) n'a rien à écrire : le frais
    retombe sur le pourcentage par défaut, comme celui d'une étude sans règle ni frais.
    """
    enregistrees = modele.regles_frais
    regles: dict[str, RegleEffective] = {}
    for cle, champ in coherence_json.FRAIS.items():
        enregistree = None if enregistrees is None else getattr(enregistrees, cle)
        porte = getattr(modele.transaction, champ) is not None
        if enregistree is not None and (enregistree.mode == "pourcentage" or porte):
            regles[cle] = RegleEffective(enregistree, "enregistree")
        elif enregistree is None and porte:
            regles[cle] = RegleEffective(RegleFrais(mode="montant"), "hubspot")
        else:
            regles[cle] = RegleEffective(
                RegleFrais(mode="pourcentage", valeur=defauts[cle]), "defaut"
            )
    return regles


def regles_etude(
    db: Session, modele: EtudeJsonV7, *, lus: parametres.Lus = None
) -> dict[str, RegleFrais]:
    """Règles effectives des frais, avec les défauts des Paramètres relus en base (ou `lus`)."""
    effectives = regles_effectives(modele, pourcentages_defauts(db, lus=lus))
    return {cle: effective.regle for cle, effective in effectives.items()}


# --- Ce qu'il faut écrire -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MontantsCibles:
    """Montants que la transaction doit porter selon le phasage et les règles des frais.

    `None` : la valeur n'a pas de base — un frais en pourcentage sans montant total sans frais,
    un frais en montant que HubSpot ne porte pas — et n'est pas écrite ; le montant, somme des
    trois, ne l'est alors pas non plus.
    """

    #: Montant total sans frais : le prix des phases facturées, sans phases celui de HubSpot.
    sans_frais: float | None
    #: JEH facturés, s'il y a des phases — le montant total sans frais vient alors du phasage.
    nb_jeh: int | None
    #: Montant de chaque frais, par clé (`coherence_json.FRAIS`).
    frais: dict[str, float | None]
    #: Montant total, frais compris (`amount`).
    montant: float | None

    @property
    def provenance_sans_frais(self) -> ProvenanceSansFrais:
        return "hubspot" if self.nb_jeh is None else "phasage"


def montants_cibles(
    modele: EtudeJsonV7,
    regles: Mapping[str, RegleFrais],
    *,
    fixes: Mapping[str, float] | None = None,
) -> MontantsCibles:
    """Le calcul unique des montants (§15.39).

    Un frais en pourcentage suit `coherence_json.montants_frais` (en % du montant total, frais
    compris) ; un frais en montant vaut celui de HubSpot — ou celui de `fixes`, que la fixation
    des frais vient de saisir et va écrire.
    """
    sans_frais = prix_sans_frais(modele)
    montants_fixes: dict[str, float] = {}
    pourcentages: dict[str, float] = {}
    for cle, champ in coherence_json.FRAIS.items():
        regle = regles[cle]
        if regle.mode == "pourcentage":
            pourcentages[cle] = regle.valeur  # type: ignore[assignment]
            continue
        valeur = (fixes or {}).get(cle, getattr(modele.transaction, champ))
        if valeur is not None:
            montants_fixes[cle] = valeur
    calcules = coherence_json.montants_frais(
        sans_frais, fixes=montants_fixes, pourcentages=pourcentages
    )
    frais = {cle: calcules.get(cle) for cle in coherence_json.FRAIS}
    return MontantsCibles(
        sans_frais=sans_frais,
        nb_jeh=modele.totaux.nb_jeh_factures if modele.phases else None,
        frais=frais,
        montant=coherence_json.montant_recompose((sans_frais, *frais.values())),
    )


def proprietes_cibles(cibles: MontantsCibles) -> dict[str, float]:
    """Propriétés HubSpot des montants cibles connus : le montant total sans frais et les JEH
    s'ils viennent du phasage, les frais, le montant."""
    ecrire: dict[str, float] = {}
    if cibles.nb_jeh is not None and cibles.sans_frais is not None:
        ecrire[PROPRIETE_PRIX_TOTAL] = cibles.sans_frais
        ecrire[PROPRIETE_NB_JEH] = cibles.nb_jeh
    for cle, champ in coherence_json.FRAIS.items():
        valeur = cibles.frais[cle]
        if valeur is not None:
            ecrire[coherence_json.PROPRIETES_MONTANTS[champ]] = valeur
    if cibles.montant is not None:
        ecrire[PROPRIETE_MONTANT] = cibles.montant
    return ecrire


@dataclass(frozen=True, slots=True)
class Cible:
    """Ce que la transaction doit porter : ses propriétés — les montants, et ce qu'un geste écrit
    avec eux (PHA-09) : des dates au format `AAAA-MM-JJ`, la durée de la garantie en mois —, et
    ses lignes (§15.41). L'appelant la construit (`cible`, `cible_etude`, `cible_du_document`)
    et la passe à `annoncer` et à `ecrire`.

    Sans montant (`cible_du_document`), `lignes` et `montants` sont `None` : les lignes ne font
    pas partie de la cible — l'écriture ne les lit ni ne les touche —, ce qui n'est pas une
    liste vide, qui les supprimerait toutes."""

    proprietes: dict[str, float | str]
    lignes: list[lignes_hubspot.LigneCible] | None
    #: Les montants calculés dont les propriétés viennent (`montants_cibles`).
    montants: MontantsCibles | None = None


#: Propriétés qu'une analyse écrit avec les montants quand son document les donne (PHA-09) : les
#: dates de signature et de fin, puis la durée de la garantie. L'aperçu les annonce une à une
#: (`differences_analyse.proprietes_hubspot`), le message des montants ne les cite pas.
PROPRIETES_DU_DOCUMENT: Final[tuple[str, ...]] = (
    *coherence_json.PROPRIETES_DATES.values(),
    coherence_json.PROPRIETE_GARANTIE,
)


def cible(
    modele: EtudeJsonV7,
    regles: Mapping[str, RegleFrais],
    *,
    fixes: Mapping[str, float] | None = None,
    document: Mapping[str, str | int] | None = None,
) -> Cible:
    """Le calcul unique (`montants_cibles`), en propriétés et en lignes : une ligne par phase
    vendue et une par frais connu, d'un montant égal à sa propriété — le montant total est
    alors leur somme. `document` : les propriétés de `PROPRIETES_DU_DOCUMENT` écrites avec les
    montants (`ecrire`)."""
    montants = montants_cibles(modele, regles, fixes=fixes)
    return Cible(
        proprietes={**proprietes_cibles(montants), **(document or {})},
        lignes=lignes_hubspot.cibles(modele, montants.frais),
        montants=montants,
    )


def cible_etude(
    db: Session,
    modele: EtudeJsonV7,
    *,
    lus: parametres.Lus = None,
    document: Mapping[str, str | int] | None = None,
) -> Cible:
    """La `cible` de `modele` selon ses règles effectives (`regles_etude`, avec les réglages déjà
    lus `lus`) — celle de l'alignement, d'une correction ou de l'application d'un phasage."""
    return cible(modele, regles_etude(db, modele, lus=lus), document=document)


def cible_du_document(document: Mapping[str, str | int]) -> Cible:
    """Les seules propriétés qu'un document écrit, **sans montant ni ligne** : l'analyse d'une
    convention cadre, qui n'a pas de montant (§15.37), écrit ses dates et rien d'autre (§5.6)."""
    return Cible(proprietes=dict(document), lignes=None)


def _planifier(cible_: Cible, lignes: list[dict[str, Any]]) -> lignes_hubspot.PlanLignes:
    """Ce que l'écriture fera des `lignes` portées par la transaction — rien, si la cible n'en a
    pas (`cible_du_document`)."""
    if cible_.lignes is None:
        return lignes_hubspot.PlanLignes()
    return lignes_hubspot.planifier(cible_.lignes, lignes)


def ecart(
    cibles: Mapping[str, float | str], transaction: Mapping[str, Any]
) -> dict[str, float | str]:
    """Ce qui change dans HubSpot : les propriétés de `cibles` que `transaction` ne porte pas
    déjà — un montant au centime, une date au jour (`PROPRIETES_ECRITES`), absentes comprises.
    La seule réponse à cette question : l'écriture n'envoie qu'elles, et les textes qui
    annoncent l'écriture ne citent qu'elles."""
    return {
        nom: valeur
        for nom, valeur in cibles.items()
        if not PROPRIETES_ECRITES[nom].egale(PROPRIETES_ECRITES[nom].lire(transaction, nom), valeur)
    }


def transaction_projetee(proprietes: Mapping[str, Any], cibles: MontantsCibles) -> dict[str, Any]:
    """La transaction telle que l'écriture des montants la laissera : `proprietes`, recouvertes
    des propriétés cibles. C'est contre elle que l'application d'un phasage se contrôle (PHA-04,
    MET-17) : le prix et les JEH qu'elle va écrire ne sont pas des écarts."""
    return {
        **proprietes,
        **{nom: ecrire_nombre(v) for nom, v in proprietes_cibles(cibles).items()},
    }


def reflet_transaction(modele: EtudeJsonV7) -> dict[str, float | str | None]:
    """Propriétés de la transaction connues du JSON : ses blocs `transaction` et `dates`, reflet
    de HubSpot à la dernière synchronisation — montants, nombre de JEH, garantie et dates. Un
    JSON écrit avant que le bloc ne porte les JEH ou la garantie les a vides : ils sont alors
    annoncés, au pire à tort, jamais tus."""
    transaction = modele.transaction
    return {
        PROPRIETE_NB_JEH: transaction.nombre_de_jeh,
        coherence_json.PROPRIETE_GARANTIE: transaction.garantie_mois,
        **{
            propriete: getattr(transaction, champ)
            for champ, propriete in coherence_json.PROPRIETES_MONTANTS.items()
        },
        **{
            propriete: None if (jour := getattr(modele.dates, champ)) is None else jour.isoformat()
            for champ, propriete in coherence_json.PROPRIETES_DATES.items()
        },
    }


# --- Propriétés écrites ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Propriete:
    """Une propriété de la transaction que l'écriture porte : son libellé, comment la lire dans
    une transaction, la comparer à sa cible, l'écrire, et la dire en clair."""

    libelle: str
    lire: Callable[[Mapping[str, Any], str], Any]
    egale: Callable[[Any, Any], bool]
    texte: Callable[[Any], str]
    former: Callable[[Any], str]


def _montant(libelle: str, former: Callable[[Any], str] = montant_ecran) -> _Propriete:
    """Un montant (ou un nombre : JEH, mois de garantie) : lu au centime, égal au centime,
    écrit en nombre, dit comme à l'écran."""
    return _Propriete(
        libelle,
        coherence_json.montant_hubspot,
        coherence_json.egal_au_centime,
        ecrire_nombre,
        former,
    )


def _date(libelle: str) -> _Propriete:
    """Une date (PHA-09) : lue et écrite en `AAAA-MM-JJ`, égale au jour, dite en `JJ/MM/AAAA`."""
    return _Propriete(
        libelle,
        coherence_json.date_hubspot,
        lambda lue, cible_: lue == cible_,
        str,
        lambda valeur: date_courte(date.fromisoformat(valeur)),
    )


#: Propriétés que l'écriture porte, dans l'ordre où un texte les cite : les montants (§15.39),
#: puis les dates et la garantie qu'une analyse écrit avec eux (PHA-09). Table unique : l'écart,
#: l'écriture, son audit et les textes qui l'annoncent la lisent.
PROPRIETES_ECRITES: Final[Mapping[str, _Propriete]] = MappingProxyType(
    {
        PROPRIETE_PRIX_TOTAL: _montant(libelles.PROPRIETES_HUBSPOT[PROPRIETE_PRIX_TOTAL]),
        PROPRIETE_NB_JEH: _montant(
            libelles.PROPRIETES_HUBSPOT[PROPRIETE_NB_JEH], lambda valeur: str(int(valeur))
        ),
        **{
            coherence_json.PROPRIETES_MONTANTS[champ]: _montant(
                libelles.PROPRIETES_HUBSPOT[coherence_json.PROPRIETES_MONTANTS[champ]]
            )
            for champ in coherence_json.FRAIS.values()
        },
        PROPRIETE_MONTANT: _montant(libelles.PROPRIETES_HUBSPOT[PROPRIETE_MONTANT]),
        **{
            propriete: _date(libelles.PROPRIETES_HUBSPOT[propriete])
            for propriete in coherence_json.PROPRIETES_DATES.values()
        },
        coherence_json.PROPRIETE_GARANTIE: _montant(
            libelles.PROPRIETES_HUBSPOT[coherence_json.PROPRIETE_GARANTIE], duree_en_mois
        ),
    }
)


def libelle_propriete(nom: str) -> str:
    """Le libellé d'une propriété écrite (« Montant total sans frais »)."""
    return PROPRIETES_ECRITES[nom].libelle


def rediger_valeur(nom: str, valeur: Any) -> str | None:
    """La valeur d'une propriété écrite, en clair (« 12 000 € », « 31/03/2027 ») ; `None`
    pour une valeur vide."""
    return None if valeur is None else PROPRIETES_ECRITES[nom].former(valeur)


# --- Rédaction ------------------------------------------------------------------------------


def _minuscule(libelle: str) -> str:
    return libelle[:1].lower() + libelle[1:]


def rediger(
    ecrites: Mapping[str, float | str],
    avant: Mapping[str, float | str | None] | None = None,
) -> str | None:
    """Les propriétés écrites, en clair (« montant total sans frais 12 000 €, nombre de JEH
    30, … ») ; `None` s'il n'y en a aucune. Avec `avant`, la valeur remplacée précède chacune
    (« montant total 13 670 € → 109 970 € », « non renseigné » si elle était vide)."""

    def _valeur(nom: str, propriete: _Propriete) -> str:
        nouvelle = propriete.former(ecrites[nom])
        if avant is None:
            return nouvelle
        return f"{rediger_valeur(nom, avant.get(nom)) or 'non renseigné'} → {nouvelle}"

    termes = [
        f"{_minuscule(propriete.libelle)} {_valeur(nom, propriete)}"
        for nom, propriete in PROPRIETES_ECRITES.items()
        if nom in ecrites
    ]
    return ", ".join(termes) or None


@dataclass(frozen=True, slots=True)
class Annonce:
    """Ce qu'écrire la cible d'un modèle changera dans HubSpot, lu sans appel dans les reflets
    du JSON (dernière synchronisation, NFR-10) : les montants calculés — `None` sans montant
    (`cible_du_document`) —, le reflet lu, les propriétés qui changent (`ecart`) et ce que
    deviendront les lignes."""

    montants: MontantsCibles | None
    reflet: dict[str, float | str | None]
    changees: dict[str, float | str]
    plan: lignes_hubspot.PlanLignes


def annoncer(modele: EtudeJsonV7, cible_: Cible) -> Annonce:
    """L'`Annonce` de la cible que `ecrire` écrirait pour `modele`, lue contre ses reflets.
    Calculée une fois, elle sert les textes qui annoncent l'écriture et l'aperçu de ce qui
    change (PHA-09)."""
    reflet = reflet_transaction(modele)
    return Annonce(
        montants=cible_.montants,
        reflet=reflet,
        changees=ecart(cible_.proprietes, reflet),
        plan=_planifier(cible_, [ligne.model_dump() for ligne in modele.lignes]),
    )


def _rediger_annonce(annonce: Annonce, *, avec_avant: bool = False) -> str | None:
    """Ce que l'écriture changera dans HubSpot, en clair — montants, puis lignes ; `None` si
    rien ne change. Les dates et la garantie n'y sont pas dites : l'aperçu les annonce une à une
    (`differences_analyse.proprietes_hubspot`). `avec_avant` : chaque montant dit aussi celui
    qu'il remplace, lu dans le reflet de la transaction."""
    montants = {
        nom: valeur for nom, valeur in annonce.changees.items() if nom not in PROPRIETES_DU_DOCUMENT
    }
    avant = annonce.reflet if avec_avant else None
    textes = [rediger(montants, avant), lignes_hubspot.rediger_plan(annonce.plan)]
    return " ; ".join(texte for texte in textes if texte) or None


def message_montants(annonce: Annonce) -> str | None:
    """Ce que l'application d'un phasage, dont l'`annonce` est celle du payload projeté,
    écrira dans HubSpot — `None` si rien ne change. Les blocs `transaction` et `lignes`
    reflètent HubSpot à la dernière synchronisation : des lignes que le phasage remplace y sont
    annoncées supprimées (§15.41)."""
    texte = _rediger_annonce(annonce)
    return None if texte is None else f"Écrit aussi dans HubSpot : {texte}."


# --- Alignement des montants ----------------------------------------------------------------

#: Contrôles du phasage que l'alignement répare : ceux qui comparent ses totaux aux montants de
#: la transaction, et les phases face aux lignes (§15.41). Les autres ne se règlent pas en
#: réécrivant un montant ou une ligne.
_CONTROLES_REPARABLES: Final[frozenset[str]] = frozenset(
    {CONTROLE_PRIX_TOTAL, CONTROLE_TOTAL_JEH, CONTROLE_LIGNES_PHASES}
)


def incoherences_reparees(ouvertes: Collection[Incoherence]) -> list[Incoherence]:
    """Les incohérences ouvertes que l'alignement des montants répare : un `montant_incoherent`,
    un `phasage_incoherent` sur le prix, les JEH ou les lignes."""

    def _reparee(incoherence: Incoherence) -> bool:
        if incoherence.nature == INCOHERENCE_MONTANT_INCOHERENT:
            return True
        if incoherence.nature != INCOHERENCE_PHASAGE_INCOHERENT:
            return False
        controles = (incoherence.details or {}).get("controles") or ()
        return bool(set(controles) & _CONTROLES_REPARABLES)

    return [inc for inc in ouvertes if inc.levee_at is None and _reparee(inc)]


def detail_alignement(
    db: Session, ligne: EtudeJson | None, reparees: Collection[Incoherence]
) -> str | None:
    """Ce qu'écrira l'alignement des montants, servi à côté de son bouton (le texte d'un bouton
    ne passe pas à la ligne), ou `None` s'il n'y a rien à aligner : sans incohérence que
    l'alignement répare (`reparees`, tirées par `incoherences_reparees`), sans JSON, avec un
    JSON illisible (l'écran le dit ailleurs), ou sans écart.

    Lu dans le JSON d'étude — dont le bloc `transaction` reflète HubSpot à la dernière
    synchronisation, montants et JEH — : aucun appel à HubSpot. Il rédige l'écart que
    l'alignement écrira (`ecart`) : ce sont les valeurs d'ETIC Docs qui remplacent celles de
    HubSpot, et le commercial doit le savoir avant de cliquer, valeur remplacée comprise : un
    montant multiplié par huit doit se voir. Le JSON n'est validé qu'ici, une fois une
    incohérence réparable trouvée : la lecture du contexte de la carte ne le valide pas.
    """
    if not reparees or ligne is None:
        return None
    try:
        modele = etudes_json.modele_valide(ligne)
    except AppError:
        return None
    texte = _rediger_annonce(annoncer(modele, cible_etude(db, modele)), avec_avant=True)
    return None if texte is None else f"{libelles.DETAIL_ECRIRE_HUBSPOT} : {texte}."


# --- Écriture -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Ecrite:
    """Ce qu'une écriture a laissé dans HubSpot : la transaction, de quoi resynchroniser sans la
    relire, et les lignes créées par numéro de phase, que la resynchronisation relie."""

    transaction: dict[str, Any]
    liaisons: dict[int, str]
    #: Lignes en trop que la suppression, après la validation du geste, n'a pas pu retirer —
    #: ou dont la suppression est incertaine (`_envoyer`).
    non_supprimees: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Ecriture:
    """Issue d'`ecrire`, le geste validé : la resynchronisation qui a suivi l'écriture —
    `None` si rien n'a changé dans HubSpot, ou si elle a échoué (`en_retard`)."""

    resynchronisation: etudes_json.Resynchronisation | None = None
    #: HubSpot est écrit et le geste validé, mais la resynchronisation qui suit a échoué : le
    #: JSON a une synchronisation de retard, que la suivante rattrape (`retard_admis`).
    en_retard: bool = False


#: Ce qui journalise une écriture du geste (NFR-04) : ses détails propres, ajoutés à ceux du
#: geste, dans la transaction de la base du geste.
_Journal = Callable[[Mapping[str, Any]], Awaitable[None]]


async def ecrire(
    db: Session,
    client: HubSpotClient,
    *,
    etude_id: int,
    cible: Cible,
    action: str,
    details: Mapping[str, Any],
    principal: Principal,
    request: Any = None,
    journaliser_sans_changement: bool = False,
    retard_admis: bool = False,
) -> Ecriture:
    """Écrit dans la transaction la `cible` que l'appelant a construite — celle d'un modèle
    (`cible`, `cible_etude`), avec les propriétés qu'un document écrit avec ses montants, ou ces
    seules propriétés (`cible_du_document`) —, valide le geste, puis resynchronise sur la
    transaction écrite — sans la relire — et relie les phases aux lignes créées.

    Les propriétés d'un document (`PROPRIETES_DU_DOCUMENT` : `date_signature` et `date_de_fin`
    au format `AAAA-MM-JJ`, `garantie` en mois, PHA-09, §15.46) partent dans le même envoi que
    les montants, avec le même audit et la même remise en état : un refus de HubSpot les défait
    comme les montants. Seules celles qui changent partent. Une cible sans lignes
    (`cible_du_document`, l'analyse d'une convention cadre, §5.6, §15.37) ne lit ni ne touche
    les lignes de la transaction.

    **`ecrire` possède la transaction de la base du geste.** Ce que l'appelant y a écrit avant
    (phasage appliqué, correction, règles des frais) est envoyé à la base (`flush`) avec les
    audits de l'écriture **avant** le premier appel à HubSpot — une écriture que la base
    refuse n'atteint pas HubSpot —, et validé une fois HubSpot écrit ; si HubSpot refuse, ou
    si la validation échoue, ce qui était écrit dans HubSpot est défait et tout est annulé
    (`rollback`) — seul l'audit de ce qui n'a pas pu être défait dans HubSpot est alors
    validé — et le `502` qui dit pourquoi est levé (`_refus`), ou l'erreur de la base relevée.
    L'appelant ne valide ni n'annule rien autour ; la resynchronisation qui précède le geste
    (MET-10), il l'a validée avant d'écrire : un refus ne l'efface pas.

    Les verrous que le geste a pris dans la transaction de la base (l'analyse appliquée, la
    ligne du JSON corrigée) sont tenus jusqu'à cette validation, donc pendant les appels à
    HubSpot et leur remise en état : c'est ce qui garde le geste exclusif. Chaque appel est
    borné par `EXTERNAL_TIMEOUT_SECONDS` et le budget de rejeu des appels interactifs
    (`BUDGET_APPEL_INTERACTIF_SECONDES`), ce qui borne la durée du verrou.

    Rien ne change dans HubSpot : ni écriture ni resynchronisation — celle qui précède a déjà
    mis le JSON à jour —, et seul le geste est validé ; `journaliser_sans_changement` l'audite
    quand il a changé autre chose (les règles des frais). Une resynchronisation en échec après
    l'écriture lève, le geste restant validé — sauf `retard_admis` : la session est remise au
    propre, la panne journalisée, et l'issue dit `en_retard`. Des lignes en trop que la
    suppression, après la validation, n'a pas retirées sont auditées à part ; la
    resynchronisation qui suit relit les lignes, et ses contrôles les signalent.
    """
    etude = await run_in_threadpool(etudes.obtenir, db, etude_id)
    numero, deal_id = etude.numero, etude.hubspot_deal_id

    def _enregistrer(ecrit: Mapping[str, Any]) -> None:
        audit.enregistrer_membre(
            db,
            principal,
            action=action,
            cible_type=audit.CIBLE_ETUDE,
            cible_id=str(etude_id),
            details={"numero": numero, **dict(details), **ecrit},
            request=request,
        )
        db.flush()

    async def journaliser(ecrit: Mapping[str, Any]) -> None:
        await run_in_threadpool(_enregistrer, ecrit)

    async def valider() -> None:
        await run_in_threadpool(db.commit)

    async def consigner(ecrit: Mapping[str, Any]) -> None:
        """L'audit de ce qui reste dans HubSpot, validé seul. S'il échoue, le journal
        applicatif, déjà écrit, garde ce qui reste."""
        try:
            await journaliser(ecrit)
            await valider()
        except Exception:
            await run_in_threadpool(db.rollback)
            logger.exception(
                "audit de l'écriture dans HubSpot impossible",
                extra={"etude_id": etude_id, "action": action},
            )

    try:
        ecrite = await _envoyer(
            client,
            deal_id,
            cible,
            journaliser=journaliser,
            valider=valider,
            journaliser_sans_changement=journaliser_sans_changement,
            contexte={"etude_id": etude_id, "action": action},
        )
    except _Interrompue as panne:
        await run_in_threadpool(db.rollback)
        _journaliser_refus(panne, etude_id=etude_id, action=action)
        if panne.restes:
            await consigner({"echec": {"etape": panne.etape}, "restes_dans_hubspot": panne.restes})
        if not isinstance(panne.erreur, IntegrationError):
            raise panne.erreur from None
        raise _refus(panne.erreur, etape=panne.etape, defaite=not panne.restes) from panne.erreur
    if ecrite is None:
        return Ecriture()
    if ecrite.non_supprimees:
        await consigner(
            {
                "echec": {"etape": ETAPE_SUPPRESSION},
                "restes_dans_hubspot": {"lignes_non_supprimees": list(ecrite.non_supprimees)},
            }
        )
    try:
        resynchronisation = await resynchroniser_apres(
            db, client, etude_id=etude_id, ecrite=ecrite, principal=principal, request=request
        )
    except Exception as erreur:
        if not retard_admis:
            raise
        await run_in_threadpool(db.rollback)
        logger.warning(
            "écrit dans HubSpot, resynchronisation en échec",
            extra={"etude_id": etude_id, "action": action, "erreur": repr(erreur)},
        )
        return Ecriture(en_retard=True)
    return Ecriture(resynchronisation=resynchronisation)


async def _envoyer(
    client: HubSpotClient,
    deal_id: str,
    cible_: Cible,
    *,
    journaliser: _Journal,
    valider: Callable[[], Awaitable[None]],
    journaliser_sans_changement: bool,
    contexte: Mapping[str, Any],
) -> Ecrite | None:
    """Journalise (NFR-04), puis écrit dans la transaction les lignes qui changent
    (`lignes_hubspot.planifier`) et l'`ecart` des propriétés, fait `valider` le geste, et
    supprime enfin les lignes en trop ; rend ce qui a été écrit (`Ecrite`) — `None` si rien ne
    change, le geste validé. `contexte` accompagne ses journaux.

    Les valeurs remplacées, que l'audit garde, sont celles que `client` a lues juste avant —
    gardées en mémoire par la resynchronisation qui précède toute action. Rien ne change : ni
    écriture, ni audit — sauf `journaliser_sans_changement`.

    **Tout ou rien** (§15.39). Les lignes créées, puis modifiées, puis les propriétés, puis la
    validation de la base : chaque pas empile d'abord son annulation, et une panne en route —
    validation comprise — dépile tout (`_defaire`) : les lignes créées sont supprimées, les
    modifiées et les propriétés reprennent leur valeur lue. Sans cela, la resynchronisation
    suivante adopterait comme phases des lignes à demi écrites (§15.41). Une création à l'effet
    incertain fait relire les lignes, une fois, pour défaire aussi celle que HubSpot a pu créer
    (`_retrouver_creees`). La panne est levée en `_Interrompue`, avec ce qui n'a pas pu être
    défait — ou vérifié. La suppression des lignes en trop, qui ne se défait pas, ne vient
    qu'après la validation (`_supprimer`).
    """
    objet = await etudes.lire_transaction(client, deal_id)
    lue = etudes.proprietes_transaction(objet)
    # Une cible sans lignes ne les lit pas : elle ne les touche pas.
    lignes_lues = (
        []
        if cible_.lignes is None
        else lignes_hubspot.reflet(await client.lignes_transaction(deal_id))
    )
    plan = _planifier(cible_, lignes_lues)
    # Montants, dates et garantie dans le même envoi (PHA-09) : une propriété ne part que si
    # HubSpot ne la porte pas déjà.
    changees = ecart(cible_.proprietes, lue)
    textes = {nom: PROPRIETES_ECRITES[nom].texte(valeur) for nom, valeur in changees.items()}

    if not changees and plan.vide:
        if journaliser_sans_changement:
            await journaliser({"hubspot_avant": {}, "hubspot_apres": {}})
        await valider()
        return None

    # L'audit d'abord, envoyé à la base avec le geste : une base qui le refuse n'a rien laissé
    # écrire dans HubSpot.
    if not plan.vide:
        await journaliser({"lignes": _journal_lignes(plan, lignes_lues)})
    if changees:
        await journaliser(
            {
                "hubspot_avant": {nom: PROPRIETES_ECRITES[nom].lire(lue, nom) for nom in changees},
                "hubspot_apres": changees,
            }
        )

    pile: list[_Annulation] = []
    etape = ETAPE_LIGNES

    async def pas(annulation: _Annulation, appel: Awaitable[Any]) -> None:
        """Un appel qui écrit, son annulation empilée d'abord : son effet est incertain tant
        qu'il n'a pas répondu. Un refus (`_refusee`) n'a rien appliqué : son annulation est
        retirée."""
        pile.append(annulation)
        try:
            await appel
        except Exception as erreur:
            if _refusee(erreur):
                pile.pop()
            raise

    crees: list[str] = []
    incertaines: list[str] = []
    try:
        if plan.creer:
            # Une seule annulation pour toutes les créations : elle supprime celles qui ont
            # rendu leur identifiant, et celles qu'une relecture a retrouvées.
            pile.append(
                _Annulation(
                    "lignes_creees", crees, partial(client.supprimer_lignes, deal_id, crees)
                )
            )
            connues = {str(ligne["id"]) for ligne in lignes_lues}
            for ligne_cible in plan.creer:
                proprietes = lignes_hubspot.proprietes_hubspot(ligne_cible.valeurs)
                try:
                    crees.append(await client.creer_ligne(deal_id, proprietes))
                except Exception as erreur:
                    if not _refusee(erreur) and not await _retrouver_creees(
                        client, deal_id, proprietes, connues=connues | set(crees), crees=crees
                    ):
                        incertaines.append(proprietes.get("name") or str(ligne_cible.numero))
                    raise
        if plan.modifier:
            anciennes = _valeurs_lues(plan, lignes_lues)
            # Lot par lot : un refus n'annule que le sien, les lots acceptés restent à défaire.
            for lot in HubSpotClient.lots_de_lignes(list(plan.modifier)):
                avant_lot = {identifiant: anciennes[identifiant] for identifiant in lot}
                await pas(
                    _Annulation(
                        "lignes_modifiees",
                        sorted(avant_lot),
                        partial(client.modifier_lignes, deal_id, avant_lot),
                    ),
                    client.modifier_lignes(
                        deal_id,
                        {
                            identifiant: lignes_hubspot.proprietes_hubspot(
                                plan.modifier[identifiant]
                            )
                            for identifiant in lot
                        },
                    ),
                )
        if changees:
            etape = ETAPE_MONTANTS
            avant = {nom: "" if lue.get(nom) is None else str(lue.get(nom)) for nom in changees}
            await pas(
                _Annulation(
                    "proprietes",
                    sorted(avant),
                    partial(client.modifier_transaction, deal_id, avant),
                ),
                client.modifier_transaction(deal_id, textes),
            )
        etape = ETAPE_VALIDATION
        await valider()
    except Exception as erreur:
        restes = await _defaire(pile)
        if incertaines:
            restes["lignes_peut_etre_creees"] = incertaines
        raise _Interrompue(erreur, etape=etape, restes=restes) from erreur

    if not plan.vide:
        logger.info(
            "lignes écrites dans HubSpot",
            extra={
                **contexte,
                "creees": len(plan.creer),
                "modifiees": len(plan.modifier),
                "supprimees": len(plan.supprimer),
            },
        )
    if changees:
        logger.info(
            "montants écrits dans HubSpot", extra={**contexte, "proprietes": sorted(changees)}
        )
    liaisons = {
        ligne_cible.numero: identifiant
        for ligne_cible, identifiant in zip(plan.creer, crees, strict=True)
        if ligne_cible.nature == lignes_hubspot.NATURE_PHASE
    }
    return Ecrite(
        transaction={**objet, "properties": {**lue, **textes}},
        liaisons=liaisons,
        non_supprimees=await _supprimer(client, deal_id, plan.supprimer, contexte=contexte),
    )


def _refusee(erreur: Exception) -> bool:
    """HubSpot a refusé l'appel (`4xx`) : il n'a rien appliqué. Toute autre panne — délai
    dépassé, coupure, `5xx`, réponse hors contrat — laisse son effet incertain."""
    return (
        isinstance(erreur, IntegrationError)
        and erreur.status is not None
        and 400 <= erreur.status < 500
    )


async def _retrouver_creees(
    client: HubSpotClient,
    deal_id: str,
    proprietes: Mapping[str, str],
    *,
    connues: Collection[str],
    crees: list[str],
) -> bool:
    """Une création à l'effet incertain : relit une fois les lignes de la transaction et ajoute
    à `crees` — donc à ce qui sera défait — toute ligne inconnue du même nom, que HubSpot a pu
    créer sans que la réponse arrive. Rend `False` si la relecture échoue : la ligne a pu être
    créée sans qu'on sache laquelle."""
    try:
        relues = await client.lignes_transaction(deal_id)
    except Exception:
        return False
    nom = proprietes.get("name")
    crees.extend(
        str(ligne["id"])
        for ligne in relues
        if str(ligne["id"]) not in connues and (ligne.get("properties") or {}).get("name") == nom
    )
    return True


async def _supprimer(
    client: HubSpotClient, deal_id: str, identifiants: list[str], *, contexte: Mapping[str, Any]
) -> tuple[str, ...]:
    """Supprime les lignes en trop, lot par lot, **après** la validation du geste : la seule
    écriture qui ne se défait pas. Une panne y laisse d'anciennes lignes — mieux qu'une
    transaction vidée de ses lignes par une remise en état — ; rend celles dont la suppression
    a échoué ou reste incertaine, que l'appelant audite et que la resynchronisation relit."""
    lots = HubSpotClient.lots_de_lignes(identifiants)
    for rang, lot in enumerate(lots):
        try:
            await client.supprimer_lignes(deal_id, lot)
        except Exception as erreur:
            restees = tuple(identifiant for suite in lots[rang:] for identifiant in suite)
            logger.error(
                "lignes en trop non supprimées de HubSpot",
                extra={**contexte, "lignes": list(restees), "erreur": repr(erreur)},
            )
            return restees
    return ()


#: Étape d'une écriture en cours, que le refus nomme : les lignes, ou les montants. Chacune a
#: son droit dans HubSpot (`crm.objects.line_items.write`, `crm.objects.deals.write`).
ETAPE_LIGNES: Final[str] = "lignes"
ETAPE_MONTANTS: Final[str] = "montants"
#: La validation du geste dans la base, une fois HubSpot écrit, et la suppression des lignes
#: en trop qui la suit : journaux et audit seuls, jamais un refus de HubSpot.
ETAPE_VALIDATION: Final[str] = "validation"
ETAPE_SUPPRESSION: Final[str] = "suppression"

#: Ce que chaque étape écrit, en clair.
_OBJETS_ETAPES: Final[dict[str, str]] = {
    ETAPE_LIGNES: "les lignes de la transaction",
    ETAPE_MONTANTS: "les montants de la transaction",
}

#: Longueur gardée du message d'erreur de HubSpot dans les journaux.
_LONGUEUR_MESSAGE_HUBSPOT: Final[int] = 500


@dataclass(frozen=True, slots=True)
class _Annulation:
    """Ce qui défait un pas de l'écriture : la clé et les identifiants qui le nomment dans
    `restes` s'il n'a pas pu être défait, et l'appel."""

    reste: str
    identifiants: list[str]
    defaire: Callable[[], Awaitable[Any]]


class _Interrompue(Exception):  # noqa: N818 — une issue, pas une faute de programmation
    """Une écriture interrompue dans HubSpot : la panne, l'étape où elle est survenue, et ce
    qui n'a pas pu être défait (`restes`, vide si tout l'a été)."""

    def __init__(self, erreur: Exception, *, etape: str, restes: dict[str, list[str]]) -> None:
        super().__init__(repr(erreur))
        self.erreur = erreur
        self.etape = etape
        self.restes = restes


def _valeurs_lues(
    plan: lignes_hubspot.PlanLignes, lignes_lues: list[dict[str, Any]]
) -> dict[str, dict[str, str]]:
    """Les lignes que le plan modifie, telles qu'elles ont été lues — de quoi les défaire."""
    par_id = {ligne["id"]: ligne for ligne in lignes_lues}
    return {
        identifiant: lignes_hubspot.proprietes_hubspot(
            {champ: par_id.get(identifiant, {}).get(champ) for champ in valeurs}
        )
        for identifiant, valeurs in plan.modifier.items()
    }


async def _defaire(pile: list[_Annulation]) -> dict[str, list[str]]:
    """Dépile les annulations d'une écriture interrompue, de la dernière à la première ; rend
    ce qui n'a pas pu être défait, par clé (vide si tout l'a été). Chacune est tentée même si
    la précédente échoue : restaurer une valeur lue n'aggrave rien, que l'écriture ait abouti
    ou non.

    Les lignes supprimées ne sont jamais à défaire : leur suppression suit la validation du
    geste (`_supprimer`)."""
    restes: dict[str, list[str]] = {}
    while pile:
        annulation = pile.pop()
        if not annulation.identifiants:
            continue
        try:
            await annulation.defaire()
        except Exception:
            restes.setdefault(annulation.reste, []).extend(annulation.identifiants)
    return restes


def _journaliser_refus(panne: _Interrompue, *, etude_id: int, action: str) -> None:
    """La panne dans les journaux, une seule entrée qui porte ce qui reste dans HubSpot — en
    erreur s'il en reste. Pour un refus de HubSpot : statut, code, catégorie et message de
    HubSpot — de quoi lire la cause (un scope manquant, une valeur refusée) sans le corps
    entier. Le message de HubSpot sur une écriture de montants et de lignes ne cite que des
    propriétés et des valeurs de la transaction, jamais le jeton."""
    erreur = panne.erreur
    extra: dict[str, Any] = {
        "etude_id": etude_id,
        "action": action,
        "etape": panne.etape,
        "restes": panne.restes or None,
    }
    if not isinstance(erreur, IntegrationError):
        logger.error("écriture dans HubSpot interrompue", extra=extra, exc_info=erreur)
        return
    logger.log(
        logging.ERROR if panne.restes else logging.WARNING,
        "écriture refusée par HubSpot",
        extra={
            **extra,
            "statut": erreur.status,
            "code": erreur.code,
            "categorie": erreur.details.get("category"),
            "message_hubspot": (erreur.message_amont or "")[:_LONGUEUR_MESSAGE_HUBSPOT] or None,
        },
    )


def _refus(erreur: IntegrationError, *, etape: str, defaite: bool) -> AppError:
    """Le `502` d'une écriture refusée par HubSpot, en clair : ce qui n'a pas pu être écrit,
    pourquoi, et ce qu'il en reste. `defaite` : tout ce qui avait été écrit dans HubSpot a été
    défait, et aucune écriture n'est restée d'effet incertain.

    Un refus que le client a rédigé (`erreur.refus` : le `409` d'une propriété absente du
    portail, qui la nomme) est rendu à la place de la cause générique, suivi du même état de la
    remise en état."""
    suite = (
        "Rien n'a été modifié dans HubSpot, et rien n'est enregistré dans ETIC Docs : "
        "réessayez une fois la cause levée."
        if defaite
        else "Rien n'est enregistré dans ETIC Docs, mais une partie de l'écriture n'a pas pu "
        "être défaite, ou vérifiée, dans HubSpot : vérifiez les lignes et les montants de la "
        "transaction avant de réessayer."
    )
    if erreur.refus is not None:
        refus = erreur.refus
        return AppError(
            refus.code,
            f"{refus.message} {suite}",
            refus.http_status,
            {**refus.details, "statut": erreur.status, "etape": etape},
        )
    objet = _OBJETS_ETAPES[etape]
    statut = erreur.status
    if statut == 401:
        cause = (
            f"HubSpot refuse d'écrire {objet} : le jeton d'accès d'ETIC Docs à HubSpot n'est "
            "pas valide (statut 401). Un administrateur doit le corriger."
        )
    elif statut == 403:
        cause = (
            f"HubSpot refuse d'écrire {objet} : l'application HubSpot d'ETIC Docs n'a pas le "
            "droit requis (statut 403). Un administrateur HubSpot doit le lui accorder."
        )
    elif statut == 404:
        cause = (
            f"HubSpot n'a pas pu écrire {objet} : la transaction ou l'une de ses lignes est "
            "introuvable (statut 404) - supprimée ou fusionnée entre-temps."
        )
    elif statut == 429:
        cause = (
            f"HubSpot n'a pas pu écrire {objet} : il reçoit trop d'appels (statut 429). "
            "Réessayez dans quelques minutes."
        )
    elif statut is not None and 400 <= statut < 500:
        cause = (
            f"HubSpot a refusé d'écrire {objet} (statut {statut}) : une valeur envoyée n'est "
            "pas acceptée."
        )
    else:
        cause = f"HubSpot n'a pas pu écrire {objet} : le service est momentanément indisponible."
    return traduire_en_app_error(erreur, f"{cause} {suite}", statut=erreur.status, etape=etape)


def _journal_lignes(plan: lignes_hubspot.PlanLignes, lues: list[dict[str, Any]]) -> dict[str, Any]:
    """Ce que l'audit garde des lignes écrites : les phases créées, les champs modifiés avant et
    après, et les lignes supprimées telles qu'elles étaient (NFR-04)."""
    par_id = {ligne["id"]: ligne for ligne in lues}
    return {
        "creees": [cible_.valeurs for cible_ in plan.creer],
        "modifiees": {
            identifiant: {
                "avant": {champ: par_id.get(identifiant, {}).get(champ) for champ in valeurs},
                "apres": valeurs,
            }
            for identifiant, valeurs in plan.modifier.items()
        },
        "supprimees": [
            par_id.get(identifiant, {"id": identifiant}) for identifiant in plan.supprimer
        ],
    }


async def resynchroniser_apres(
    db: Session,
    client: HubSpotClient,
    *,
    etude_id: int,
    ecrite: Ecrite,
    principal: Principal,
    request: Any = None,
) -> etudes_json.Resynchronisation:
    """La resynchronisation qui suit une écriture : sur la transaction écrite, sans la relire,
    les lignes relues, et les phases reliées aux lignes créées."""
    return await etudes_json.resynchroniser(
        db,
        etude_id=etude_id,
        principal=principal,
        hubspot=client,
        transaction=ecrite.transaction,
        liaisons=ecrite.liaisons,
        request=request,
    )


async def aligner(
    db: Session,
    *,
    etude_id: int,
    principal: Principal,
    request: Any = None,
) -> etudes_json.Resynchronisation:
    """Correction « aligner les montants » de la carte (§5.1.1) : ce que dit ETIC Docs part
    dans la transaction — ce qu'écrit l'application du phasage.

    Précédée d'une resynchronisation, sans contrôle de MET-10 : c'est elle qui lève
    l'incohérence que le contrôle refuserait. Idempotente : sans écart, rien n'est écrit et la
    resynchronisation a déjà levé les incohérences devenues sans objet.
    """
    client = HubSpotClient()
    lue = await etudes_json.resynchroniser(
        db, etude_id=etude_id, principal=principal, hubspot=client, request=request
    )
    # Validée seule : un refus de HubSpot n'annule que l'alignement.
    await run_in_threadpool(db.commit)
    ecriture = await ecrire(
        db,
        client,
        etude_id=etude_id,
        cible=await run_in_threadpool(cible_etude, db, lue.modele),
        action=audit.ACTION_TRANSACTION_ALIGNEMENT_MONTANTS,
        details={},
        principal=principal,
        request=request,
    )
    return ecriture.resynchronisation or lue
