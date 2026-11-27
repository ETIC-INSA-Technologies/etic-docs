"""Rédaction d'une incohérence pour l'affichage — cahier §5.1.1.

Une incohérence se lit en deux temps, et c'est tout ce qu'elle affiche :

- une **comparaison**, ligne à ligne : ce que porte ETIC Docs, ce que porte HubSpot — rien
  d'autre. Un fait qui n'a qu'un côté (une phase mal répartie, un nom de transaction, des
  contacts non associés) ne s'y met pas avec un tiret en face : il se dit en phrase ;
- un **message** : ces constats, puis quoi faire, en nommant la propriété de la transaction à
  corriger sous le libellé que HubSpot affiche.

Les écarts d'une analyse de phasage (PHA-04) suivent la même règle (`rediger_ecart`).

Rédigée à la lecture, depuis la nature et les détails consignés, pour pouvoir évoluer sans
reprendre les épisodes déjà ouverts. Une incohérence déjà consignée et un écart seulement
annoncé (simulation d'une édition du JSON, MET-17) passent par la même fonction : ce qui est
annoncé avant confirmation est mot pour mot ce que l'écran des incohérences affichera ensuite.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Final

from app.core import libelles
from app.core.constants import (
    CONTROLE_ELEMENT_CLIENT_SANS_PHASE,
    CONTROLE_FRAIS_LIGNES,
    CONTROLE_INTERVENANT_NON_ASSOCIE,
    CONTROLE_LIGNES_PHASES,
    CONTROLE_LIVRABLE_PVFR_ORPHELIN,
    CONTROLE_LIVRABLE_SANS_PHASE,
    CONTROLE_MONTANT_LIGNES,
    CONTROLE_MONTANT_TRANSACTION,
    CONTROLE_PRIX_TOTAL,
    CONTROLE_REPARTITION_JEH_PHASE,
    CONTROLE_TOTAL_JEH,
    CONTROLES_RATTACHEMENT,
    ECART_AUCUN_INTERVENANT,
    ECART_REPARTITION_A_SAISIR,
    ETAT_ANALYSE_EN_ATTENTE,
    ETAT_ANALYSE_INCOMPLETE,
    INCOHERENCE_CONTENU_INCOHERENT,
    INCOHERENCE_IDENTIFIANT_EN_DOUBLE,
    INCOHERENCE_JSON_DIVERGENT,
    INCOHERENCE_LIVRABLES_A_RATTACHER,
    INCOHERENCE_MONTANT_INCOHERENT,
    INCOHERENCE_NUMERO_DIVERGENT,
    INCOHERENCE_TRANSACTION_INTROUVABLE,
    ISSUE_COMPLETER,
    ISSUE_REPARTIR,
    ISSUE_REVERIFIER,
    ISSUES_ECART,
    PROPRIETE_NB_JEH,
    PROPRIETE_PRIX_TOTAL,
)
from app.core.errors import CODE_INVALID_CONTRACT_TYPE, AppError
from app.core.nombres import est_un_nombre
from app.core.typographie import (
    INSECABLE,
    date_courte,
    duree_en_mois,
    enumeration,
    minuscule_initiale,
    montant_ecran,
    nombre_ecran,
)
from app.schemas.etude import VerificationMontantsOut
from app.schemas.incoherence import DestinationOut, LigneComparaison
from app.services import numero_etude, roles_hubspot

#: Côté sur lequel la donnée n'existe pas (ETIC Docs ne stocke pas le nom de la transaction).
SANS_OBJET: Final[str] = "—"
#: Donnée attendue mais vide.
NON_RENSEIGNE: Final[str] = "Non renseigné"

#: Consigne commune aux écarts que la carte sait corriger en faisant suivre l'étude.
_SUIVRE_OU_CORRIGER: Final[str] = (
    "Si HubSpot est juste, {action} depuis la carte HubSpot ; sinon, {correction} dans HubSpot."
)

#: Les boutons de la resynchronisation, nommés comme ils s'affichent. Une incohérence portée par
#: le JSON (`json_divergent`, `contenu_incoherent`, `montant_incoherent`) se recalcule à chaque
#: écriture du JSON, resynchronisation comprise, mais pas à l'ouverture de la carte
#: (`incoherences.NATURES_ETUDE_EXISTANTE`) : une correction faite dans HubSpot ne la lève qu'à
#: la resynchronisation suivante.
_RESYNCHRONISER: Final[str] = (
    "« Rafraîchir la synchro » sur la carte, « Synchroniser » dans l'admin"
)
_PUIS_RESYNCHRONISER: Final[str] = f"puis resynchronisez ({_RESYNCHRONISER})"
#: L'autre issue d'un phasage qui ne concorde plus avec la transaction : le corriger lui-même.
_OU_CORRIGER_PHASES: Final[str] = ", ou corrigez les phases depuis l'onglet « Contenu » de la carte"
#: Le bouton d'écriture dans HubSpot (`alignement_hubspot.proposer_corrections`).
_ECRIRE: Final[str] = f"depuis la carte (« {libelles.BOUTON_ECRIRE_HUBSPOT} »)"


@dataclass(frozen=True, slots=True)
class CorrectionContenu:
    """Ce qu'un contenu incohérent, ou un montant face aux phases, se répare dans la correction
    du contenu (GEN-17), sans HubSpot : le libellé du bouton de la carte, les éléments à
    ouvrir — `(type, rang)`, rang à partir de 0, `None` pour la liste entière —, et les
    numéros des phases dont la répartition des JEH est à reprendre, que l'éditeur signale même
    quand il ne voit pas l'écart (un intervenant cité deux fois, qu'il ne lit qu'une)."""

    libelle: str
    elements: list[tuple[str, int | None]]
    phases: list[int]
    #: Les totaux de HubSpot que les phases doivent atteindre, quand la correction les y
    #: reprend (« HubSpot : 12 JEH facturés et 4 200 € sans frais. ») : l'éditeur l'affiche
    #: au-dessus des phases. `None` sinon.
    cible: str | None = None


@dataclass(frozen=True, slots=True)
class Redaction:
    comparaison: list[LigneComparaison]
    message: str
    #: La correction du contenu qui répare l'incohérence, dont le message nomme le bouton ;
    #: `None` : elle ne se répare pas là.
    correction: CorrectionContenu | None = None
    #: L'onglet où elle se corrige, quand ce n'est ni le contenu ni HubSpot.
    destination: DestinationOut | None = None

    @property
    def resynchronisable(self) -> bool:
        """La consigne demande de synchroniser (`_RESYNCHRONISER`) : la carte propose
        « Rafraîchir la synchro » dans l'alerte. Lu dans le message même, le bouton ne peut
        pas contredire le texte."""
        return _RESYNCHRONISER in self.message


def _ligne(libelle: str, etic_docs: object, hubspot: object) -> LigneComparaison:
    return LigneComparaison(
        libelle=libelle,
        etic_docs=NON_RENSEIGNE if etic_docs in (None, "") else str(etic_docs),
        hubspot=NON_RENSEIGNE if hubspot in (None, "") else str(hubspot),
    )


# --- Valeurs ------------------------------------------------------------------------------


def _nombre(valeur: object) -> str | None:
    """Un nombre d'écran (`core/typographie.nombre_ecran`) : `4`, `2,50`."""
    return nombre_ecran(valeur) if est_un_nombre(valeur) else None


def _mois(valeur: object) -> str | None:
    """Une durée de garantie, écrite comme l'aperçu de l'analyse qui l'écrit dans HubSpot
    (`core/typographie.duree_en_mois`)."""
    return duree_en_mois(valeur) if est_un_nombre(valeur) else None


def _montant(valeur: object) -> str | None:
    """Un montant d'écran (`core/typographie.montant_ecran`) : `1 800 €`, `1 234,50 €` — au
    même centime que le document qu'il compare à HubSpot."""
    return montant_ecran(valeur) if est_un_nombre(valeur) else None


def _date(valeur: object) -> str | None:
    """`2026-09-01` → `01/09/2026` ; toute autre forme est rendue telle quelle."""
    if not isinstance(valeur, str) or not valeur:
        return None
    try:
        return date_courte(date.fromisoformat(valeur[:10]))
    except ValueError:
        return valeur


def _contacts(valeur: object) -> str:
    nombre = len(valeur) if isinstance(valeur, list) else 0
    if nombre == 0:
        return "Aucun"
    return f"{nombre} contact" + ("s" if nombre > 1 else "")


def _cite(nom: object) -> str:
    """` « 2392 - Cartographie »`, à accoler au mot qu'il précise ; rien si le nom manque."""
    return f" « {nom} »" if nom else ""


def _propriete(nom: str) -> str:
    """Propriété de la transaction citée sous le libellé que HubSpot affiche."""
    return f"« {libelles.libelle(libelles.PROPRIETES_HUBSPOT, nom)} »"


def _phrase(texte: str) -> str:
    """Majuscule initiale et point final, sans toucher au reste."""
    return f"{texte[:1].upper()}{texte[1:].rstrip('.')}."


def _libelle_intervenant() -> str:
    return roles_hubspot.libelle_hubspot(roles_hubspot.ROLE_INTERVENANT)


def _type(code: object) -> str | None:
    return libelles.TYPES_CONTRAT.get(str(code)) if code else None


_valeurs = libelles.valeurs_controle


def _cles(details: Mapping[str, Any], cle: str) -> list[str]:
    valeurs = details.get(cle)
    return [str(valeur) for valeur in valeurs] if isinstance(valeurs, list) else []


# --- Natures ------------------------------------------------------------------------------


def _identifiant_en_double(details: Mapping[str, Any]) -> Redaction:
    detenteur = details.get("hubspot_deal_id_detenteur")
    nom = details.get("dealname")
    comparaison = [
        _ligne(
            f"Identifiant {details.get('numero', '?')}",
            f"Étude de la transaction {detenteur}"
            if detenteur
            else "Étude d'une autre transaction",
            f"Revendiqué par « {nom} »" if nom else "Revendiqué par cette transaction",
        )
    ]
    if details.get("detenteur_revendique") is False:
        message = (
            "L'ancienne transaction ne désigne plus l'étude : rattachez-la à celle-ci depuis la "
            "carte HubSpot."
        )
    else:
        message = (
            "Deux transactions désignent la même étude : renommez l'une des deux dans HubSpot."
        )
    return Redaction(comparaison, message)


def _transaction_introuvable(details: Mapping[str, Any], hubspot_deal_id: str | None) -> Redaction:
    survivante = details.get("hubspot_deal_id_survivant")
    comparaison = [
        _ligne(
            "Transaction",
            hubspot_deal_id or SANS_OBJET,
            f"Fusionnée dans {survivante}" if survivante else "Supprimée",
        )
    ]
    if survivante:
        message = f"Rattachez l'étude depuis la carte HubSpot de la transaction {survivante}."
    else:
        message = (
            "Restaurez la transaction depuis la corbeille HubSpot, ou rattachez l'étude à sa "
            "remplaçante depuis la carte de celle-ci."
        )
    return Redaction(comparaison, message)


def _sans_valeurs(libelles_champs: list[str]) -> list[str]:
    """Constat des champs d'un épisode consigné sans leurs valeurs : rien à mettre côte à côte,
    donc une phrase plutôt qu'une ligne de tirets."""
    if not libelles_champs:
        return []
    return [_phrase(f"diffère aussi de HubSpot : {enumeration(libelles_champs)}")]


def _json_divergent(details: Mapping[str, Any]) -> Redaction:
    comparaison = []
    sans_valeurs = []
    for chemin in _cles(details, "champs"):
        libelle = libelles.libelle(libelles.CHAMPS_JSON_ETUDE, chemin)
        paire = _valeurs(details, chemin)
        if paire is None:
            sans_valeurs.append(libelle)
            continue
        etic_docs, hubspot = paire.get("etic_docs"), paire.get("hubspot")
        if chemin.startswith("personnes."):
            docs_affiche, hubspot_affiche = _contacts(etic_docs), _contacts(hubspot)
            if docs_affiche == hubspot_affiche:
                hubspot_affiche += " (pas les mêmes)"
        elif chemin.startswith("dates."):
            docs_affiche, hubspot_affiche = _date(etic_docs), _date(hubspot)
        elif chemin == "transaction.nombre_de_jeh":
            docs_affiche, hubspot_affiche = _nombre(etic_docs), _nombre(hubspot)
        elif chemin == "transaction.garantie_mois":
            docs_affiche, hubspot_affiche = _mois(etic_docs), _mois(hubspot)
        else:
            docs_affiche, hubspot_affiche = _montant(etic_docs), _montant(hubspot)
        comparaison.append(_ligne(libelle, docs_affiche, hubspot_affiche))
    champs = _cles(details, "champs")
    ecrivables = [
        chemin
        for chemin in CHEMINS_ECRIVABLES
        if chemin in champs and (_valeurs(details, chemin) or {}).get("etic_docs") is not None
    ]
    consignes = [f"Si HubSpot est juste, reprenez ses valeurs : {_RESYNCHRONISER}."]
    if ecrivables:
        cites = enumeration(
            [
                minuscule_initiale(libelles.libelle(libelles.CHAMPS_JSON_ETUDE, c))
                for c in ecrivables
            ]
        )
        consignes.append(
            f"Si c'est ETIC Docs qui est juste ({cites}), écrivez ses valeurs dans HubSpot : "
            f"« {libelles.BOUTON_ECRIRE_HUBSPOT} »."
        )
    else:
        consignes.append("Sinon, corrigez la transaction dans HubSpot, puis faites de même.")
    if any(chemin in _CHEMINS_DES_PHASES for chemin in champs):
        consignes.append(
            "Le nombre de JEH et les montants ne se corrigent pas dans le JSON : ils viennent "
            "des phases, à corriger dans l'onglet « Contenu » de la carte (« Corriger » dans "
            "l'aperçu de l'admin)."
        )
    return Redaction(
        comparaison,
        " ".join([*_sans_valeurs(sans_valeurs), *consignes]),
    )


#: Champs du JSON d'étude qu'ETIC Docs écrit dans HubSpot quand ils en divergent : les dates et
#: la garantie (`alignement_hubspot.ecrire_dates_hubspot`).
CHEMINS_ECRIVABLES: Final[tuple[str, ...]] = (
    "dates.signature",
    "dates.fin_etude",
    "transaction.garantie_mois",
)
#: Champs du bloc `transaction` que les phases déterminent (§15.39) : une correction dans le
#: JSON est rétablie à la synchronisation suivante.
_CHEMINS_DES_PHASES: Final[frozenset[str]] = frozenset(
    {
        "transaction.nombre_de_jeh",
        "transaction.montant",
        "transaction.montant_total_sans_frais",
    }
)


def phrase_repartition(phase: Mapping[str, Any]) -> str:
    """`Phase 2 : 8 JEH répartis sur 10 et intervenant cité plusieurs fois`.

    Sert aussi aux valeurs d'un écart d'analyse (`coherence_json`, `rediger_ecart`) : l'écart
    et l'incohérence se lisent mot pour mot pareil.
    """
    fautes = []
    if phase.get("nb_jeh_repartis") != phase.get("nb_jeh"):
        fautes.append(f"{phase.get('nb_jeh_repartis')} JEH répartis sur {phase.get('nb_jeh')}")
    doublons = phase.get("doublons") or []
    if doublons:
        fautes.append(
            "intervenant cité plusieurs fois"
            if len(doublons) == 1
            else "intervenants cités plusieurs fois"
        )
    # « et », pas une virgule : chaque phase fait déjà une phrase.
    return f"Phase {phase.get('numero')} : " + " et ".join(fautes)


def _phrases_repartition(paire: Mapping[str, Any]) -> list[str]:
    """Une phrase par phase mal répartie, depuis le détail chiffré (`phases`) que porte le
    contrôle. Il est interne au JSON : HubSpot n'en porte aucune contrepartie, il n'y a donc
    rien à mettre en regard dans une comparaison."""
    phases = paire.get("phases")
    if not isinstance(phases, list):
        return []
    return [_phrase(phrase_repartition(phase)) for phase in phases if isinstance(phase, dict)]


def _totaux(controle: str, etic_docs: object, hubspot: object) -> tuple[object, object]:
    """Les deux côtés d'un contrôle de totaux : JEH en nombre, prix en euros."""
    if controle == CONTROLE_TOTAL_JEH:
        return _nombre(etic_docs), _nombre(hubspot)
    return _montant(etic_docs), _montant(hubspot)


#: Propriété de la transaction que corrige chaque contrôle de totaux (`coherence_json`).
_PROPRIETE_DU_TOTAL: Final[Mapping[str, str]] = {
    CONTROLE_TOTAL_JEH: PROPRIETE_NB_JEH,
    CONTROLE_PRIX_TOTAL: PROPRIETE_PRIX_TOTAL,
}


def contacts_a_associer(nature: str, details: Mapping[str, Any]) -> list[str]:
    """Identifiants des contacts qu'un contenu incohérent cite dans ses phases sans qu'ils
    soient associés à la transaction : la carte les nomme, lus dans HubSpot à l'affichage
    (MET-18), jamais stockés. Vide pour toute autre incohérence."""
    if nature != INCOHERENCE_CONTENU_INCOHERENT:
        return []
    cites = (_valeurs(details, CONTROLE_INTERVENANT_NON_ASSOCIE) or {}).get("etic_docs")
    return [str(contact) for contact in cites] if isinstance(cites, list) else []


def _combien(valeur: object) -> int:
    """Le nombre d'éléments d'une liste consignée ; 0 pour toute autre valeur."""
    return len(valeur) if isinstance(valeur, list) else 0


def _non_associes(etic_docs: object) -> str:
    nombre = _combien(etic_docs)
    if nombre == 1:
        return "Un contact cité dans les phases n'est pas associé à la transaction."
    sujet = f"{nombre} contacts" if nombre else "Des contacts"
    return f"{sujet} cités dans les phases ne sont pas associés à la transaction."


#: Ce qu'est une répartition des JEH, dit avant les phases en cause : aucune saisie encore, ou
#: une saisie fausse.
_REPARTITION_A_SAISIR: Final[str] = (
    "Les JEH des phases ne sont pas encore répartis entre les intervenants : aucun document ne "
    "le dit, il faut indiquer combien de JEH chacun réalise dans chaque phase."
)
_REPARTITION_ATTENDUE: Final[str] = (
    "Dans chaque phase, les JEH des intervenants doivent faire exactement les JEH de la phase, "
    "et chaque intervenant n'y figure qu'une fois."
)
#: Ce que doivent être les lignes de la transaction, dit avant celles en cause (§15.41).
_LIGNES_ATTENDUES: Final[str] = (
    "Les lignes de la transaction doivent reprendre les phases vendues, une ligne par phase."
)
#: Début du constat d'un écart de totaux, suivi de la propriété de la transaction.
_TOTAL_DES_PHASES: Final[Mapping[str, str]] = {
    CONTROLE_TOTAL_JEH: "Le nombre de JEH facturés des phases diffère de",
    CONTROLE_PRIX_TOTAL: "Le prix des phases facturées diffère de",
}


def _contenu_incoherent(details: Mapping[str, Any]) -> Redaction:
    """Seuls les totaux se comparent ; le reste se dit en phrases, avant la consigne, qui nomme
    ce qu'il faut corriger dans HubSpot."""
    comparaison: list[LigneComparaison] = []
    constats: list[str] = []
    a_corriger: list[str] = []
    controles = _cles(details, "controles")
    for controle in controles:
        libelle = libelles.libelle(libelles.CONTROLES_PHASAGE, controle)
        paire = _valeurs(details, controle) or {}
        if controle == CONTROLE_REPARTITION_JEH_PHASE:
            constats.append(
                _REPARTITION_A_SAISIR
                if libelles.aucun_jeh_reparti(details)
                else _REPARTITION_ATTENDUE
            )
            constats.extend(_phrases_repartition(paire))
        elif controle == CONTROLE_INTERVENANT_NON_ASSOCIE:
            constats.append(_non_associes(paire.get("etic_docs")))
        elif controle == CONTROLE_LIVRABLE_SANS_PHASE:
            constats.append(_livrables_sans_phase(paire.get("livrables")))
        elif controle == CONTROLE_ELEMENT_CLIENT_SANS_PHASE:
            constats.append(_elements_client_sans_phase(paire.get("elements_client")))
        elif controle == CONTROLE_LIGNES_PHASES:
            constats.append(_LIGNES_ATTENDUES)
            constats.extend(_lignes_phases(paire))
        elif controle in _PROPRIETE_DU_TOTAL:
            propriete = _propriete(_PROPRIETE_DU_TOTAL[controle])
            constats.append(
                f"{_TOTAL_DES_PHASES[controle]} la propriété {propriete} de la transaction."
            )
            a_corriger.append(propriete)
            # Sans valeurs consignées, le constat ci-dessus dit déjà ce qui diffère.
            if paire:
                totaux = _totaux(controle, paire.get("etic_docs"), paire.get("hubspot"))
                comparaison.append(_ligne(libelle, *totaux))
    if CONTROLE_LIGNES_PHASES in controles:
        a_corriger.append("les lignes")
    actions = []
    totaux = [controle for controle in controles if controle in _PROPRIETE_DU_TOTAL]
    if a_corriger:
        # Un écart de totaux se règle dans un sens ou dans l'autre : les phases d'ETIC Docs
        # partent dans HubSpot (`montants_hubspot`), ou HubSpot est repris dans les phases.
        sujet = "si les phases sont justes, " if totaux else ""
        actions.append(f"{sujet}réécrivez {enumeration(a_corriger)} de la transaction {_ECRIRE}")
    if CONTROLE_INTERVENANT_NON_ASSOCIE in controles:
        actions.append(
            "associez à la transaction les contacts cités dans les phases, avec le libellé "
            f"« {_libelle_intervenant()} », {_PUIS_RESYNCHRONISER}"
        )
    consignes: list[str] = []
    # Avec un écart de totaux, un seul bouton ouvre le contenu : il en prend le nom général.
    reparation = _reparation_contenu(
        details, controles, libelle=_LIBELLE_CONTENU if totaux else None
    )
    if actions and totaux and a_corriger:
        # « Si les phases sont justes » ne porte que sur l'écriture : une phrase chacune.
        consignes.extend(_phrase(action) for action in actions)
    elif actions:
        consignes.append(_phrase(" et ".join(actions)))
    elif reparation is None and not totaux:
        # Épisode consigné sans ses contrôles : rien ne dit où est l'écart.
        consignes.append(
            _phrase(
                f"corrigez la transaction dans HubSpot, {_PUIS_RESYNCHRONISER}{_OU_CORRIGER_PHASES}"
            )
        )
    correction = None
    if reparation is not None:
        correction, consigne = reparation
        consignes.append(consigne)
    if totaux:
        correction, consigne = _reprendre_hubspot(details, totaux, correction)
        consignes.append(consigne)
    message = " ".join([*constats, *consignes])
    return Redaction(comparaison, message, correction)


#: Le bouton qui ouvre les phases pour y reprendre les totaux de HubSpot (JEH, prix).
LIBELLE_REPRENDRE_HUBSPOT: Final[str] = "Reprendre HubSpot dans les phases"


def _cible_hubspot(details: Mapping[str, Any], totaux: Sequence[str]) -> str | None:
    """Les totaux que porte HubSpot, que les phases doivent atteindre : « HubSpot : 12 JEH
    facturés et 4 200 € sans frais. » ; `None` si l'épisode les a consignés sans valeur."""
    termes = []
    for controle in totaux:
        valeur = (_valeurs(details, controle) or {}).get("hubspot")
        if controle == CONTROLE_TOTAL_JEH and (jeh := _nombre(valeur)) is not None:
            termes.append(f"{jeh}{INSECABLE}JEH facturés")
        elif controle == CONTROLE_PRIX_TOTAL and (prix := _montant(valeur)) is not None:
            termes.append(f"{prix} sans frais")
    return f"HubSpot : {enumeration(termes)}." if termes else None


def _reprendre_hubspot(
    details: Mapping[str, Any], totaux: Sequence[str], reparation: CorrectionContenu | None
) -> tuple[CorrectionContenu, str]:
    """L'autre sens d'un écart de totaux : HubSpot est juste, les phases le reprennent. Rien ne
    dit sur quelle phase porter l'écart : le bouton ouvre toujours les phases, avec les totaux
    de HubSpot à atteindre. Une correction du contenu déjà proposée (répartition, rattachement)
    s'y joint en un seul bouton."""
    cible = _cible_hubspot(details, totaux)
    if reparation is None:
        correction = CorrectionContenu(LIBELLE_REPRENDRE_HUBSPOT, [("phase", None)], [], cible)
        return correction, _phrase(
            "si HubSpot est juste, reprenez ses totaux dans les phases : "
            f"« {correction.libelle} » sur la carte ou dans l'admin"
        )
    elements = reparation.elements
    if not any(type_ == "phase" for type_, _ in elements):
        elements = [("phase", None), *elements]
    # Le bouton vient d'être nommé par la consigne de la réparation : ne pas le répéter.
    return (
        CorrectionContenu(reparation.libelle, elements, reparation.phases, cible),
        _phrase("si HubSpot est juste, ce bouton reprend aussi ses totaux dans les phases"),
    )


def _lignes_phases(paire: Mapping[str, Any]) -> list[str]:
    """Les phases vendues sans ligne et les lignes de phase reliées à aucune phase (§15.41)."""
    phrases = []
    sans_ligne = [str(numero) for numero in paire.get("phases_sans_ligne") or []]
    if sans_ligne:
        sujet = "La phase" if len(sans_ligne) == 1 else "Les phases"
        verbe = "n'a pas" if len(sans_ligne) == 1 else "n'ont pas"
        phrases.append(f"{sujet} {enumeration(sans_ligne)} {verbe} de ligne dans la transaction.")
    lignes = [
        f"« {ligne.get('nom') or SANS_OBJET} »"
        + (f" (phase {ligne['numero']})" if ligne.get("numero") is not None else "")
        for ligne in paire.get("lignes_non_reliees") or []
        if isinstance(ligne, Mapping)
    ]
    if lignes:
        sujet = "La ligne" if len(lignes) == 1 else "Les lignes"
        fin = (
            "n'est reliée à aucune phase : antérieure au phasage, en double ou illisible."
            if len(lignes) == 1
            else "ne sont reliées à aucune phase : antérieures au phasage, en double ou illisibles."
        )
        phrases.append(f"{sujet} {enumeration(lignes)} {fin}")
    return phrases


#: Contrôles internes du rattachement à une phase (GEN-16, `CONTROLES_RATTACHEMENT`), la liste
#: qu'ils nomment et le type d'élément qu'elle porte : la correction du contenu les répare,
#: HubSpot n'y est pour rien.
_RATTACHEMENTS: Final[tuple[tuple[str, str, str], ...]] = (
    (CONTROLE_LIVRABLE_SANS_PHASE, "livrables", "livrable"),
    (CONTROLE_ELEMENT_CLIENT_SANS_PHASE, "elements_client", "element_client"),
)
#: La correction du contenu ailleurs que sous le bouton de l'incohérence (bandeau de la carte,
#: « À traiter » dans l'admin).
_AUTRES_CORRECTIONS: Final[str] = "« Corriger » dans la fenêtre de génération"

#: Libellé du bouton de la carte et de l'admin selon ce que la correction du contenu ouvre.
_LIBELLE_RATTACHER: Final[str] = "Rattacher aux phases"
_LIBELLE_REPARTIR: Final[str] = "Corriger la répartition des JEH"
_LIBELLE_CONTENU: Final[str] = "Corriger le contenu"


def _reparation_contenu(
    details: Mapping[str, Any], controles: list[str], *, libelle: str | None = None
) -> tuple[CorrectionContenu, str] | None:
    """La correction du contenu qui répare un contenu incohérent, et sa consigne — `None` s'il
    ne se répare qu'avec HubSpot. La répartition des JEH (une phase mal répartie, un contact
    cité qui n'est pas associé à la transaction) s'ouvre sur les phases, où chacune à reprendre
    est signalée ; le rattachement, sur les seuls éléments en cause (GEN-16). La consigne nomme
    le bouton partout où elle s'affiche : bandeau de la carte, fenêtre de génération, admin."""
    gestes: list[str] = []
    phases: list[int] = []
    repartir = rattacher = False
    if CONTROLE_REPARTITION_JEH_PHASE in controles:
        repartir = True
        gestes.append(
            "saisissez la répartition des JEH"
            if libelles.aucun_jeh_reparti(details)
            else "reprenez la répartition des JEH"
        )
        fautives = (_valeurs(details, CONTROLE_REPARTITION_JEH_PHASE) or {}).get("phases")
        phases = [
            phase["numero"]
            for phase in (fautives if isinstance(fautives, list) else [])
            if isinstance(phase, Mapping) and isinstance(phase.get("numero"), int)
        ]
    elif CONTROLE_INTERVENANT_NON_ASSOCIE in controles:
        # L'éditeur ne répartit qu'entre les intervenants de la transaction : la répartition
        # enregistrée là n'en cite plus d'autre. La reprendre couvre donc aussi ce cas.
        repartir = True
        un_seul = len(contacts_a_associer(INCOHERENCE_CONTENU_INCOHERENT, details)) == 1
        sujet = "s'il n'intervient pas" if un_seul else "s'ils n'interviennent pas"
        gestes.append(
            f"{sujet}, enregistrez la répartition des JEH, qui ne cite que les intervenants de "
            "la transaction"
        )
    elements: list[tuple[str, int | None]] = [("phase", None)] if repartir else []
    if any(controle in CONTROLES_RATTACHEMENT for controle in controles):
        rattacher = True
        a_rattacher = _elements_a_rattacher(details)
        gestes.append(
            "rattachez-le à une phase" if len(a_rattacher) == 1 else "rattachez-les à leurs phases"
        )
        elements.extend(a_rattacher)
    if not gestes:
        return None
    if libelle is None and repartir and rattacher:
        libelle = _LIBELLE_CONTENU
    elif libelle is None:
        libelle = _LIBELLE_REPARTIR if repartir else _LIBELLE_RATTACHER
    consigne = _phrase(
        f"{enumeration(gestes)} : « {libelle} » sur la carte ou dans l'admin, {_AUTRES_CORRECTIONS}"
    )
    return CorrectionContenu(libelle, elements, phases), consigne


def _elements_a_rattacher(details: Mapping[str, Any]) -> list[tuple[str, int]]:
    controles = _cles(details, "controles")
    return [
        (type_, element["position"] - 1)
        for controle, liste, type_ in _RATTACHEMENTS
        if controle in controles
        for element in (_valeurs(details, controle) or {}).get(liste) or []
        if isinstance(element, Mapping) and isinstance(element.get("position"), int)
    ]


#: Composantes du montant (`coherence_json.COMPOSANTES_MONTANT`), avec l'article que la phrase
#: demande — d'où une table, et non les libellés de `libelles.CHAMPS_JSON_ETUDE`.
_COMPOSANTES_MONTANT: Final[Mapping[str, str]] = {
    "montant_total_sans_frais": "le montant total sans frais",
    "montant_frais_gestion": "les frais de gestion",
    "montant_eco_participation": "l'éco-participation",
}
#: Où se refixent les frais, l'autre issue de tout écart de montant.
_TRESORERIE: Final[str] = "dans l'onglet « Trésorerie », qui écrit le montant avec eux"
#: Une étude sans phases : les montants sont écrits par ETIC Docs (§15.39), un écart est une
#: saisie à la main dans HubSpot, que la carte répare.
_CONSIGNE_MONTANT: Final[str] = (
    f"Recalculez le montant {_ECRIRE}, ou refixez les frais de l'étude {_TRESORERIE}."
)
_CONSIGNE_FRAIS: Final[str] = f"Si ce sont les frais, refixez-les {_TRESORERIE}."
#: Une étude à phases : l'alignement y reporte les phases d'ETIC Docs (lignes et montant), qui
#: peuvent être fausses — reprises de lignes héritées de l'ancien outil, prix d'une phase
#: entière en prix unitaire. Rien ne dit lequel est juste : on les relit, puis on les reporte
#: ou on les corrige (la correction réécrit aussi lignes et montant).
_CONSIGNE_MONTANT_PHASES: Final[str] = (
    f"Si les phases de l'onglet « Contenu » sont justes, reportez-les dans HubSpot {_ECRIRE}, "
    f"qui réécrit les lignes et le montant. Sinon, corrigez-les (nombre et prix des JEH) : "
    f"« {_LIBELLE_CONTENU} » sur la carte ou dans l'admin. {_CONSIGNE_FRAIS}"
)


def _montant_incoherent(details: Mapping[str, Any]) -> Redaction:
    """Le montant face à la somme qui le compose (§15.37) et, quand la transaction a des lignes,
    face à leur somme, et chaque frais face à sa ligne (§15.41) ; puis les façons de corriger.
    Sur une étude à phases (`avec_phases`), rien ne dit qui a raison : reporter les phases dans
    HubSpot depuis la carte, ou les corriger, dont le bouton est proposé, ou les frais ; sans
    phases, le montant ou les frais. Un épisode consigné sans ses valeurs se dit sans chiffres."""
    comparaison: list[LigneComparaison] = []
    constats: list[str] = []
    paire = _valeurs(details, CONTROLE_MONTANT_TRANSACTION) or {}
    composantes = paire.get("composantes")
    if isinstance(composantes, Mapping):
        libelle = libelles.libelle(libelles.CHAMPS_JSON_ETUDE, "transaction.montant")
        comparaison.append(
            _ligne(libelle, _montant(paire.get("etic_docs")), _montant(paire.get("hubspot")))
        )
        termes = [
            f"{texte} ({_montant(composantes.get(champ)) or NON_RENSEIGNE})"
            for champ, texte in _COMPOSANTES_MONTANT.items()
        ]
        constats.append(
            f"Le montant total devrait valoir {termes[0]}, plus {enumeration(termes[1:])}."
        )
    lignes = _valeurs(details, CONTROLE_MONTANT_LIGNES)
    if lignes:
        constats.append(
            f"Le montant total ({_montant(lignes.get('hubspot'))}) ne vaut pas la "
            f"somme de ses lignes ({_montant(lignes.get('etic_docs'))})."
        )
    frais = (_valeurs(details, CONTROLE_FRAIS_LIGNES) or {}).get("frais")
    for champ, ecart in (frais or {}).items():
        texte = _COMPOSANTES_MONTANT.get(champ, champ)
        verbe = "ne valent pas leur" if texte.startswith("les ") else "ne vaut pas sa"
        constats.append(
            _phrase(
                f"{texte} de la transaction ({_montant(ecart.get('transaction')) or NON_RENSEIGNE})"
                f" {verbe} ligne ({_montant(ecart.get('lignes')) or 'aucune'})"
            )
        )
    if not constats:
        constats.append("Le montant total ne vaut pas le montant total sans frais plus les frais.")
    # Une étude à phases (consigné avec le constat) : elles peuvent être fausses, et le montant
    # juste. Sans phases, la correction du contenu n'aurait rien à corriger.
    aux_phases = details.get("avec_phases") is True
    return Redaction(
        comparaison,
        " ".join([*constats, _CONSIGNE_MONTANT_PHASES if aux_phases else _CONSIGNE_MONTANT]),
        CorrectionContenu(_LIBELLE_CONTENU, [("phase", None)], []) if aux_phases else None,
    )


# --- Vérification des montants impossible (§15.37) : un avertissement, pas une incohérence ---

#: Valeur absente (`coherence_json.montants_non_renseignes`) → (féminin, pluriel), pour l'accord
#: de « non renseigné » ; masculin singulier par défaut.
_ACCORDS: Final[dict[str, tuple[bool, bool]]] = {
    "montant_frais_gestion": (False, True),
    "montant_eco_participation": (True, False),
    "lignes": (True, True),
}


def _valeur_absente(valeur: str) -> str:
    """Une valeur absente sous son libellé : un champ du bloc `transaction`, ou ses lignes."""
    if valeur == "lignes":
        libelle = libelles.libelle(libelles.CONTROLES_PHASAGE, CONTROLE_LIGNES_PHASES)
    else:
        libelle = libelles.libelle(libelles.CHAMPS_JSON_ETUDE, f"transaction.{valeur}")
    return minuscule_initiale(libelle)


def verification_montants(manques: Sequence[str]) -> VerificationMontantsOut | None:
    """L'avertissement de `coherence_json.montants_non_renseignes`, en clair — « Vérification
    des montants impossible : frais de gestion et éco-participation non renseignés dans
    HubSpot. » ; `None` si rien ne manque."""
    if not manques:
        return None
    accords = [_ACCORDS.get(valeur, (False, False)) for valeur in manques]
    feminin = all(f for f, _ in accords)
    pluriel = len(manques) > 1 or accords[0][1]
    accord = "renseigné" + ("e" if feminin else "") + ("s" if pluriel else "")
    liste = enumeration([_valeur_absente(valeur) for valeur in manques])
    return VerificationMontantsOut(
        message=f"Vérification des montants impossible : {liste} non {accord} dans HubSpot."
    )


def livrable_cite(livrable: Mapping[str, Any]) -> str:
    """`L2 « Maquette »` : le numéro du livrable (sa position, MET-20) et son nom."""
    nom = livrable.get("nom")
    return f"L{livrable.get('position', '?')}{_cite(nom)}"


def _livrables_sans_phase(livrables: object) -> str:
    cites = [
        livrable_cite(livrable)
        for livrable in (livrables if isinstance(livrables, list) else [])
        if isinstance(livrable, Mapping)
    ]
    if len(cites) == 1:
        return f"Le livrable {cites[0]} n'est rattaché à aucune phase de l'étude."
    if cites:
        return f"Les livrables {enumeration(cites)} ne sont rattachés à aucune phase de l'étude."
    return "Des livrables ne sont rattachés à aucune phase de l'étude."


def _elements_client_sans_phase(elements: object) -> str:
    noms = [
        f"« {element.get('nom')} »"
        for element in (elements if isinstance(elements, list) else [])
        if isinstance(element, Mapping) and element.get("nom")
    ]
    if len(noms) == 1:
        return (
            f"L'élément à fournir par le client {noms[0]} n'est rattaché à aucune phase de l'étude."
        )
    if noms:
        return (
            f"Les éléments à fournir par le client {enumeration(noms)} ne sont rattachés à aucune "
            "phase de l'étude."
        )
    return "Des éléments à fournir par le client ne sont rattachés à aucune phase de l'étude."


def _livrables_a_rattacher(details: Mapping[str, Any]) -> Redaction:
    """Rien ne se compare à HubSpot : les documents en cause se disent en phrase, puis où les
    rattacher — l'onglet « Documents », où le bouton de l'incohérence mène (`destination`). Ni
    refus : la nature ne bloque que la régénération d'un document dont le livrable a disparu
    (MET-20)."""
    constats: list[str] = []
    consignes: list[str] = []
    plusieurs = False
    for controle in _cles(details, "controles"):
        valeurs = _valeurs(details, controle) or {}
        if controle == CONTROLE_LIVRABLE_PVFR_ORPHELIN:
            documents = valeurs.get("documents")
            noms = [
                f"« {document.get('nom_fichier')} »"
                for document in documents or []
                if isinstance(document, Mapping) and document.get("nom_fichier")
            ]
            plusieurs = len(noms) > 1
            if len(noms) == 1:
                constats.append(f"Le livrable du document {noms[0]} n'est plus dans l'étude.")
            elif noms:
                constats.append(
                    f"Les livrables des documents {enumeration(noms)} ne sont plus dans l'étude."
                )
            else:
                constats.append("Le livrable d'un document n'est plus dans l'étude.")
            consignes.append(
                "Rattachez-les à un autre livrable, ou rétablissez leur livrable dans le JSON "
                "d'étude : ils ne peuvent pas être régénérés d'ici là."
                if plusieurs
                else "Rattachez-le à un autre livrable, ou rétablissez son livrable dans le JSON "
                "d'étude : il ne peut pas être régénéré d'ici là."
            )
    if not consignes:
        consignes.append(
            "Rattachez le document à un livrable de l'étude : il ne peut pas être régénéré d'ici "
            "là."
        )
    libelle = "Rattacher les documents" if plusieurs else "Rattacher le document"
    return Redaction(
        [],
        " ".join([*constats, *consignes]),
        destination=DestinationOut(libelle=libelle, onglet="documents"),
    )


def _numero_divergent(details: Mapping[str, Any]) -> Redaction:
    en_base = details.get("numero_en_base")
    derive = details.get("numero_derive")
    if derive:
        return Redaction(
            [_ligne("Identifiant", en_base, derive)],
            _SUIVRE_OU_CORRIGER.format(
                action="renumérotez l'étude", correction="renommez la transaction"
            ),
        )
    return Redaction(
        [_ligne("Identifiant", en_base, "Illisible dans le nom")],
        f"Le nom de la transaction{_cite(details.get('dealname'))} doit commencer par "
        "l'identifiant (« NNNN - libellé », ou « NNNN - BC n » pour un bon de commande) : "
        "corrigez-le dans HubSpot.",
    )


def _type_contradictoire(details: Mapping[str, Any]) -> Redaction:
    en_base = _type(details.get("type_en_base"))
    brut = details.get("type_hubspot")
    raison = details.get("raison")
    # Le type de l'étude, écrit dans HubSpot, la ferait concorder (`alignement_hubspot`).
    ecrire = (
        f" Si c'est ETIC Docs qui est juste, écrivez « {en_base} » dans HubSpot : "
        f"« {libelles.BOUTON_ECRIRE_HUBSPOT} »."
        if type_ecrivable(details)
        else ""
    )
    if raison == CODE_INVALID_CONTRACT_TYPE:
        return Redaction(
            [_ligne("Type de contrat", en_base, f"Inconnu (« {brut} »)" if brut else None)],
            "Renseignez le type de contrat de la transaction dans HubSpot." + ecrire,
        )
    if raison:
        return Redaction(
            [_ligne("Type de contrat", en_base, _type(brut) or brut)],
            "Le type de contrat de la transaction ne correspond pas à la forme de son nom"
            f"{_cite(details.get('dealname'))} : corrigez l'un ou l'autre dans HubSpot." + ecrire,
        )
    if ecrire:
        return Redaction(
            [_ligne("Type de contrat", en_base, _type(brut))],
            "Si HubSpot est juste, alignez l'étude depuis la carte HubSpot." + ecrire,
        )
    return Redaction(
        [_ligne("Type de contrat", en_base, _type(brut))],
        _SUIVRE_OU_CORRIGER.format(
            action="alignez l'étude", correction="corrigez le type de contrat"
        ),
    )


def type_ecrivable(details: Mapping[str, Any]) -> bool:
    """Vrai si écrire dans HubSpot le type de contrat de l'étude la ferait concorder : le nom
    de la transaction consigné, avec ce type, dérive exactement l'identifiant de l'étude. Un bon
    de commande dont le nom n'a pas la forme « NNNN - BC n » ne l'est pas — c'est alors le nom
    qui est à corriger."""
    try:
        identifiant = numero_etude.deriver_identifiant(
            details.get("dealname"), details.get("type_en_base")
        )
    except AppError:
        return False
    return identifiant.numero == details.get("numero_en_base")


# --- Écarts d'une analyse de phasage -------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RedactionEcart:
    """Un écart d'analyse tel qu'il se lit, sur le modèle d'une incohérence : son titre, la
    comparaison — une ligne pour un total, vide sinon —, la consigne, et les issues qui le
    lèvent (`constants.ISSUES_ECART`), la principale d'abord."""

    libelle: str
    comparaison: list[LigneComparaison]
    consigne: str
    issues: tuple[str, ...]


#: Pourquoi une répartition saisie est à revoir (`phasage_resultat.REPARTITION_*`).
_MOTIFS_REPARTITION: Final[Mapping[str, str]] = {
    "phases_modifiees": "Les JEH des phases ont changé depuis la saisie : reprenez la répartition.",
    "contact_desassocie": (
        "Elle donne des JEH à un contact qui n'est plus intervenant de la transaction : "
        "reprenez la répartition."
    ),
    "intervenant_omis": (
        "Elle ne cite pas un intervenant de la transaction, même à 0 JEH : reprenez la répartition."
    ),
}

#: Consigne d'un écart de totaux, après le constat de la différence.
_SI_MAL_LU: Final[str] = (
    "corrigez {propriete} dans HubSpot puis revérifiez, ou complétez l'analyse si le document "
    "a été mal lu."
)


def _repartition_a_saisir(libelle: str, motif: object, intervenants: object) -> RedactionEcart:
    """Valeurs posées par `phasage_resultat.completer` : le motif, le nombre d'intervenants."""
    revoir = _MOTIFS_REPARTITION.get(str(motif))
    if revoir:
        return RedactionEcart("Répartition des JEH à revoir", [], revoir, (ISSUE_REPARTIR,))
    consigne = (
        f"La transaction compte {intervenants} intervenants : saisissez les JEH de chacun, "
        "phase par phase."
        if isinstance(intervenants, int)
        else "Saisissez les JEH de chaque intervenant, phase par phase."
    )
    return RedactionEcart(libelle, [], consigne, (ISSUE_REPARTIR,))


def rediger_prix_jeh_defaut(prix_jeh: float, phases: Sequence[int]) -> str:
    """L'avertissement d'une analyse dont des phases ont reçu le prix du JEH par défaut (PHA-04,
    ADM-04) : le prix et les phases, nommées par leur numéro. Non bloquant : il dit d'où vient
    le prix, que l'aperçu corrige phase par phase."""
    numeros = enumeration([str(numero) for numero in phases])
    cible = f"aux phases {numeros}" if len(phases) > 1 else f"à la phase {numeros}"
    prix = montant_ecran(prix_jeh)
    return (
        f"Prix du JEH par défaut ({prix}) appliqué {cible}, dont le phasage ne donne pas le prix."
    )


def _difference(controle: str, etic_docs: object, hubspot: object) -> str | None:
    """`Le phasage compte 2 JEH de plus que la transaction`, ou `None` sans deux nombres."""
    if not (est_un_nombre(etic_docs) and est_un_nombre(hubspot)):
        return None
    ecart = float(etic_docs) - float(hubspot)  # type: ignore[arg-type]
    sens = "de plus" if ecart > 0 else "de moins"
    if controle == CONTROLE_TOTAL_JEH:
        return f"Le phasage compte {_nombre(abs(ecart))}{INSECABLE}JEH {sens} que la transaction"
    return f"Les phases totalisent {_montant(abs(ecart))} {sens} que la transaction"


def _ecart_de_total(
    controle: str, libelle: str, etic_docs: object, hubspot: object
) -> RedactionEcart:
    consigne = _SI_MAL_LU.format(propriete=_propriete(_PROPRIETE_DU_TOTAL[controle]))
    difference = _difference(controle, etic_docs, hubspot)
    return RedactionEcart(
        libelle,
        [_ligne(libelle, *_totaux(controle, etic_docs, hubspot))],
        f"{difference} : {consigne}" if difference else _phrase(consigne),
        (ISSUE_REVERIFIER, ISSUE_COMPLETER),
    )


def rediger_ecart(ecart: str, valeurs: Mapping[str, Any]) -> RedactionEcart:
    """Un écart d'analyse (PHA-04) rédigé pour l'affichage : un tableau seulement quand il
    compare deux valeurs, une consigne toujours.

    Les écarts de totaux sont les contrôles mêmes de `contenu_incoherent` (MET-17) : leurs
    valeurs se mettent en forme par les mêmes fonctions que la comparaison de l'incohérence
    qu'ils ouvriraient. Les autres disent ce qui manque pour compléter le phasage, et où le
    régler. L'admin et la carte affichent le tout tel quel.
    """
    libelle = libelles.libelle(libelles.ECARTS_PHASAGE, ecart)
    etic_docs, hubspot = valeurs.get("etic_docs"), valeurs.get("hubspot")
    if ecart in _PROPRIETE_DU_TOTAL:
        return _ecart_de_total(ecart, libelle, etic_docs, hubspot)
    if ecart == ECART_REPARTITION_A_SAISIR:
        return _repartition_a_saisir(libelle, etic_docs, hubspot)
    if ecart == CONTROLE_REPARTITION_JEH_PHASE:
        # Même rédaction que l'incohérence qu'il ouvrirait : depuis le détail chiffré.
        consigne = " ".join([*_phrases_repartition(valeurs), "Reprenez la répartition des JEH."])
        return RedactionEcart(libelle, [], consigne, (ISSUE_REPARTIR,))
    if ecart == ECART_AUCUN_INTERVENANT:
        return RedactionEcart(
            libelle,
            [],
            "Associez chaque intervenant à la transaction dans HubSpot avec le libellé "
            f"« {_libelle_intervenant()} », puis revérifiez.",
            (ISSUE_REVERIFIER,),
        )
    # Un contrôle que cette rédaction ne connaît pas encore : une consigne générale plutôt
    # qu'une consigne précise et fausse.
    return RedactionEcart(
        libelle, [], "Corrigez la transaction dans HubSpot, puis revérifiez.", (ISSUE_REVERIFIER,)
    )


def issues_analyse(
    etat: str,
    ecarts: Sequence[RedactionEcart],
    *,
    repartition_possible: bool,
    bloquants: bool,
) -> list[str]:
    """Issues qui lèvent l'attente d'une analyse, la principale d'abord (PHA-05).

    La principale est celle qui lève un écart, dans l'ordre de `constants.ISSUES_ECART` : la
    répartition d'abord — c'est la saisie qu'on attend, et elle revérifie aussi —, puis la
    revérification. Sans écart, compléter pour une analyse `incomplete` (le document ne dit pas
    tout), revérifier pour une attente sans confrontation (HubSpot n'a pas répondu). Vide hors
    de ces deux états : il n'y a rien à lever. Répartir n'en est une que si la saisie est
    proposée (`repartition_possible`) : un bouton mis en avant doit être à l'écran.

    `bloquants` : faux pour une analyse `incomplete` à qui il ne reste aucun manque bloquant —
    conservée avant que les manques ne soient classés (PHA-10) : revérifier la recalcule, sans
    appel à l'IA, et passe d'abord.
    """
    if etat not in (ETAT_ANALYSE_INCOMPLETE, ETAT_ANALYSE_EN_ATTENTE):
        return []
    proposees = [
        [issue for issue in redaction.issues if repartition_possible or issue != ISSUE_REPARTIR]
        for redaction in ecarts
    ]
    premieres = {issues[0] for issues in proposees if issues}
    incomplete = etat == ETAT_ANALYSE_INCOMPLETE and bloquants
    principale = next(
        (issue for issue in ISSUES_ECART if issue in premieres),
        ISSUE_COMPLETER if incomplete else ISSUE_REVERIFIER,
    )
    autres = [issue for issues in proposees for issue in issues]
    if etat == ETAT_ANALYSE_INCOMPLETE:
        autres.append(ISSUE_COMPLETER)
    return list(dict.fromkeys([principale, *autres]))


def rediger(
    nature: str, details: Mapping[str, Any], *, hubspot_deal_id: str | None = None
) -> Redaction:
    """Comparaison et message d'une incohérence, depuis sa nature et ses détails."""
    if nature == INCOHERENCE_IDENTIFIANT_EN_DOUBLE:
        return _identifiant_en_double(details)
    if nature == INCOHERENCE_TRANSACTION_INTROUVABLE:
        return _transaction_introuvable(details, hubspot_deal_id)
    if nature == INCOHERENCE_JSON_DIVERGENT:
        return _json_divergent(details)
    if nature == INCOHERENCE_CONTENU_INCOHERENT:
        return _contenu_incoherent(details)
    if nature == INCOHERENCE_LIVRABLES_A_RATTACHER:
        return _livrables_a_rattacher(details)
    if nature == INCOHERENCE_MONTANT_INCOHERENT:
        return _montant_incoherent(details)
    if nature == INCOHERENCE_NUMERO_DIVERGENT:
        return _numero_divergent(details)
    return _type_contradictoire(details)
