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
(`message_montants`) — le rédigent (`rediger`).

**Règle effective** d'un frais (`regles_effectives`) : celle que la fixation a enregistrée — sauf
une règle « montant » dont HubSpot ne porte plus le frais — ; à défaut, le montant de HubSpot si
la transaction porte ce frais (0 compris) — rien ne change en silence sur une étude ancienne — ;
sinon le pourcentage par défaut des Paramètres (ADM-04).

Chaque écriture ne porte que les propriétés qui changent, est journalisée avec leurs valeurs
avant et après (NFR-04) (`envoyer`), puis suivie d'une resynchronisation sur la transaction
écrite (`ecrire`) : le JSON et ses incohérences sont aussitôt à jour ; rien ne change, rien
n'est écrit ni resynchronisé. Une panne de HubSpot à l'écriture n'écrit rien dans ETIC Docs ;
une panne après laisse HubSpot juste et le JSON en retard d'une synchronisation — la suivante
le rattrape.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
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
from app.core.typographie import montant_francais
from app.integrations.hubspot import HubSpotClient
from app.models import EtudeJson, Incoherence
from app.schemas.etude_json import EtudeJsonV6, RegleFrais, Transaction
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


def _texte(valeur: float) -> str:
    """Valeur écrite dans HubSpot : un nombre au centime, ou un entier pour les JEH."""
    return str(int(valeur)) if float(valeur).is_integer() else f"{valeur:.2f}"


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
    modele: EtudeJsonV6, defauts: Mapping[str, float]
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
    db: Session, modele: EtudeJsonV6, *, lus: parametres.Lus = None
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
    modele: EtudeJsonV6,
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
    """Ce que la transaction doit porter : ses propriétés de montant, et ses lignes (§15.41)."""

    proprietes: dict[str, float]
    lignes: list[lignes_hubspot.LigneCible]


def cible(
    modele: EtudeJsonV6,
    regles: Mapping[str, RegleFrais],
    *,
    fixes: Mapping[str, float] | None = None,
) -> Cible:
    """Le calcul unique (`montants_cibles`), en propriétés et en lignes : une ligne par phase
    vendue et une par frais connu, d'un montant égal à sa propriété — le montant total est
    alors leur somme."""
    montants = montants_cibles(modele, regles, fixes=fixes)
    return Cible(
        proprietes=proprietes_cibles(montants),
        lignes=lignes_hubspot.cibles(modele, montants.frais),
    )


def _plan(cible_: Cible, modele: EtudeJsonV6) -> lignes_hubspot.PlanLignes:
    """Ce que l'écriture fera des lignes, d'après leur reflet dans le JSON (dernière
    synchronisation)."""
    return lignes_hubspot.planifier(cible_.lignes, [ligne.model_dump() for ligne in modele.lignes])


def ecart(cibles: Mapping[str, float], transaction: Mapping[str, Any]) -> dict[str, float]:
    """Ce qui change dans HubSpot : les propriétés de `cibles` que `transaction` ne porte pas
    déjà, au centime — absentes comprises. La seule réponse à cette question : l'écriture
    n'envoie qu'elles, et les textes qui annoncent l'écriture ne citent qu'elles."""
    return {
        nom: valeur
        for nom, valeur in cibles.items()
        if not coherence_json.egal_au_centime(
            coherence_json.montant_hubspot(transaction, nom), valeur
        )
    }


def transaction_projetee(proprietes: Mapping[str, Any], cibles: MontantsCibles) -> dict[str, Any]:
    """La transaction telle que l'écriture des montants la laissera : `proprietes`, recouvertes
    des propriétés cibles. C'est contre elle que l'application d'un phasage se contrôle (PHA-04,
    MET-17) : le prix et les JEH qu'elle va écrire ne sont pas des écarts."""
    return {**proprietes, **{nom: _texte(v) for nom, v in proprietes_cibles(cibles).items()}}


def _reflet(transaction: Transaction) -> dict[str, float | None]:
    """Propriétés de la transaction connues du JSON : son bloc `transaction`, reflet de HubSpot
    à la dernière synchronisation — montants et nombre de JEH. Un JSON écrit avant que le
    bloc ne porte les JEH les a vides : ils sont alors annoncés, au pire à tort, jamais tus."""
    return {
        PROPRIETE_NB_JEH: transaction.nombre_de_jeh,
        **{
            propriete: getattr(transaction, champ)
            for champ, propriete in coherence_json.PROPRIETES_MONTANTS.items()
        },
    }


# --- Rédaction ------------------------------------------------------------------------------


def _minuscule(libelle: str) -> str:
    return libelle[:1].lower() + libelle[1:]


#: Propriété écrite → (libellé, mise en forme de la valeur), dans l'ordre où un texte les cite.
_TERMES: Final[dict[str, tuple[str, Callable[[float], str]]]] = {
    PROPRIETE_PRIX_TOTAL: (
        _minuscule(libelles.PROPRIETES_HUBSPOT[PROPRIETE_PRIX_TOTAL]),
        montant_francais,
    ),
    PROPRIETE_NB_JEH: (
        _minuscule(libelles.PROPRIETES_HUBSPOT[PROPRIETE_NB_JEH]),
        lambda valeur: str(int(valeur)),
    ),
    **{
        coherence_json.PROPRIETES_MONTANTS[champ]: (
            _minuscule(libelles.CHAMPS_JSON_ETUDE[f"transaction.{champ}"]),
            montant_francais,
        )
        for champ in coherence_json.FRAIS.values()
    },
    PROPRIETE_MONTANT: ("montant total", montant_francais),
}


def rediger(ecrites: Mapping[str, float]) -> str | None:
    """Les propriétés écrites, en clair (« montant total sans frais 12 000,00 €, nombre de JEH
    30, … ») ; `None` s'il n'y en a aucune."""
    termes = [
        f"{libelle} {former(ecrites[nom])}"
        for nom, (libelle, former) in _TERMES.items()
        if nom in ecrites
    ]
    return ", ".join(termes) or None


def _annonce(modele: EtudeJsonV6, regles: Mapping[str, RegleFrais]) -> str | None:
    """Ce qu'écrire la cible de `modele` changera dans HubSpot, en clair — propriétés, puis
    lignes ; `None` si rien ne change. Lu sans appel à HubSpot, dans les reflets du JSON."""
    cible_ = cible(modele, regles)
    textes = [
        rediger(ecart(cible_.proprietes, _reflet(modele.transaction))),
        lignes_hubspot.rediger_plan(_plan(cible_, modele)),
    ]
    return " ; ".join(texte for texte in textes if texte) or None


def message_montants(modele: EtudeJsonV6, regles: Mapping[str, RegleFrais]) -> str | None:
    """Ce que l'application d'un phasage, dont `modele` est le payload projeté, écrira dans
    HubSpot — `None` si rien ne change. Les blocs `transaction` et `lignes` reflètent HubSpot
    à la dernière synchronisation : des lignes que le phasage remplace y sont annoncées
    supprimées (§15.41)."""
    texte = _annonce(modele, regles)
    return None if texte is None else f"Écrit aussi dans HubSpot : {texte}."


# --- Alignement des montants ----------------------------------------------------------------

#: Contrôles du phasage que l'alignement répare : ceux qui comparent ses totaux aux montants de
#: la transaction, et les phases face aux lignes (§15.41). Les autres ne se règlent pas en
#: réécrivant un montant ou une ligne.
_CONTROLES_REPARABLES: Final[frozenset[str]] = frozenset(
    {CONTROLE_PRIX_TOTAL, CONTROLE_TOTAL_JEH, CONTROLE_LIGNES_PHASES}
)


def _a_reparer(ouvertes: Collection[Incoherence]) -> bool:
    """Vrai s'il y a, parmi les incohérences ouvertes, un `montant_incoherent` ou un
    `phasage_incoherent` sur le prix, les JEH ou les lignes."""
    par_nature = {inc.nature: inc.details or {} for inc in ouvertes if inc.levee_at is None}
    phasage = par_nature.get(INCOHERENCE_PHASAGE_INCOHERENT) or {}
    controles = set(phasage.get("controles") or ()) & _CONTROLES_REPARABLES
    return bool(controles) or INCOHERENCE_MONTANT_INCOHERENT in par_nature


def libelle_alignement(
    db: Session, ligne: EtudeJson | None, ouvertes: Collection[Incoherence]
) -> str | None:
    """Texte du bouton d'alignement des montants, ou `None` s'il n'y a rien à aligner : sans
    incohérence que l'alignement répare, sans JSON, avec un JSON illisible (l'écran le dit
    ailleurs), ou sans écart.

    Lu dans le JSON d'étude — dont le bloc `transaction` reflète HubSpot à la dernière
    synchronisation, montants et JEH — : aucun appel à HubSpot. Il rédige l'écart que
    l'alignement écrira (`ecart`) : ce sont les valeurs d'ETIC Docs qui remplacent celles de
    HubSpot, et le commercial doit le savoir avant de cliquer. Le JSON n'est validé qu'ici, une
    fois une incohérence réparable trouvée : la lecture du contexte de la carte ne le valide pas.
    """
    if not _a_reparer(ouvertes) or ligne is None:
        return None
    try:
        modele = etudes_json.modele_valide(ligne)
    except AppError:
        return None
    texte = _annonce(modele, regles_etude(db, modele))
    return None if texte is None else f"Écrire dans HubSpot : {texte}"


# --- Écriture -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Ecrite:
    """Ce qu'une écriture a laissé dans HubSpot : la transaction, de quoi resynchroniser sans la
    relire, et les lignes créées par numéro de phase, que la resynchronisation relie."""

    transaction: dict[str, Any]
    liaisons: dict[int, str]


async def envoyer(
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
) -> Ecrite | None:
    """Écrit dans la transaction les lignes qui changent (`lignes_hubspot.planifier`) puis
    l'`ecart` des propriétés, et journalise chacune des deux écritures (NFR-04) ; rend ce qui a
    été écrit (`Ecrite`) — `None` si rien ne change.

    Les valeurs remplacées, que l'audit garde, sont celles que `client` a lues juste avant —
    gardées en mémoire par la resynchronisation qui précède toute action. Rien ne change : ni
    écriture, ni audit — sauf `journaliser_sans_changement`, quand le geste a changé autre chose
    (les règles des frais).

    Chaque écriture acceptée par HubSpot est journalisée et **validée** aussitôt : les lignes
    (une entrée `lignes`), puis les propriétés (une entrée `hubspot_avant`/`hubspot_apres`) —
    deux entrées quand l'une et l'autre changent, pour que ce qui suit et échoue n'efface pas la
    trace de ce qui est passé. Une erreur levée avant toute écriture (lecture, refus de HubSpot)
    n'a rien écrit ; levée entre les lignes et les propriétés, elle laisse des lignes écrites,
    journalisées, que la synchronisation suivante reflète et que le contrôle confronte au
    montant. Levée **pendant** l'écriture des lignes, elle laisse inconnu ce qui a pu passer :
    un avertissement le journalise, et la synchronisation suivante le reflète.
    """
    etude = await run_in_threadpool(etudes.obtenir, db, etude_id)
    objet = await etudes.lire_transaction(client, etude.hubspot_deal_id)
    lue = etudes.proprietes_transaction(objet)
    lignes_lues = lignes_hubspot.reflet(await client.lignes_transaction(etude.hubspot_deal_id))
    plan = lignes_hubspot.planifier(cible.lignes, lignes_lues)
    changees = ecart(cible.proprietes, lue)
    textes = {nom: _texte(valeur) for nom, valeur in changees.items()}
    liaisons: dict[int, str] = {}

    async def journaliser(ecrit: Mapping[str, Any]) -> None:
        await run_in_threadpool(
            audit.enregistrer_membre,
            db,
            principal,
            action=action,
            cible_type=audit.CIBLE_ETUDE,
            cible_id=str(etude.id),
            details={"numero": etude.numero, **dict(details), **ecrit},
            request=request,
        )
        await run_in_threadpool(db.commit)

    if not plan.vide:
        try:
            crees = await client.ecrire_lignes(
                etude.hubspot_deal_id,
                creer=[lignes_hubspot.proprietes_hubspot(c.valeurs) for c in plan.creer],
                modifier={
                    identifiant: lignes_hubspot.proprietes_hubspot(valeurs)
                    for identifiant, valeurs in plan.modifier.items()
                },
                supprimer=plan.supprimer,
            )
        except Exception:
            logger.warning(
                "écriture des lignes interrompue dans HubSpot : ce qui a pu passer n'est pas connu",
                extra={
                    "etude_id": etude.id,
                    "a_creer": len(plan.creer),
                    "a_modifier": len(plan.modifier),
                    "a_supprimer": len(plan.supprimer),
                    "action": action,
                },
            )
            raise
        liaisons = {
            ligne_cible.numero: identifiant
            for ligne_cible, identifiant in zip(plan.creer, crees, strict=True)
            if ligne_cible.nature == lignes_hubspot.NATURE_PHASE
        }
        logger.info(
            "lignes écrites dans HubSpot",
            extra={
                "etude_id": etude.id,
                "creees": len(plan.creer),
                "modifiees": len(plan.modifier),
                "supprimees": len(plan.supprimer),
                "action": action,
            },
        )
        await journaliser({"lignes": _journal_lignes(plan, lignes_lues)})
    if changees:
        await client.modifier_transaction(etude.hubspot_deal_id, textes)
        logger.info(
            "montants écrits dans HubSpot",
            extra={"etude_id": etude.id, "proprietes": sorted(changees), "action": action},
        )
    if changees or (plan.vide and journaliser_sans_changement):
        await journaliser(
            {
                "hubspot_avant": {
                    nom: coherence_json.montant_hubspot(lue, nom) for nom in changees
                },
                "hubspot_apres": changees,
            }
        )
    if not changees and plan.vide:
        return None
    return Ecrite(transaction={**objet, "properties": {**lue, **textes}}, liaisons=liaisons)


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
) -> etudes_json.Resynchronisation | None:
    """`envoyer`, puis resynchronise sur la transaction écrite — sans la relire — et relie les
    phases aux lignes créées. Rien ne change : pas de resynchronisation — celle qui précède a
    déjà mis le JSON à jour —, et la fonction rend `None`."""
    ecrite = await envoyer(
        db,
        client,
        etude_id=etude_id,
        cible=cible,
        action=action,
        details=details,
        principal=principal,
        request=request,
        journaliser_sans_changement=journaliser_sans_changement,
    )
    if ecrite is None:
        return None
    return await resynchroniser_apres(
        db, client, etude_id=etude_id, ecrite=ecrite, principal=principal, request=request
    )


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
    regles = await run_in_threadpool(regles_etude, db, lue.modele)
    ecrite = await ecrire(
        db,
        client,
        etude_id=etude_id,
        cible=cible(lue.modele, regles),
        action=audit.ACTION_TRANSACTION_ALIGNEMENT_MONTANTS,
        details={},
        principal=principal,
        request=request,
    )
    return ecrite or lue
