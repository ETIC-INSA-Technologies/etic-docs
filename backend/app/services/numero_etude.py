"""Identifiant d'étude — MET-13, MET-14, MET-15 et cahier §5.1.1.

**Ce module est LA voie unique d'attribution de l'identifiant d'étude dans tout le code.**
C'est un critère d'acceptation vérifiable par recherche : aucune autre fonction, aucun
formulaire, aucune migration, aucun endpoint ne produit, ne saisit ni ne modifie un identifiant
d'étude. ETIC Docs ne possède **aucune séquence interne** et ne demande **aucune saisie
manuelle** (§15.1 tranchée) : l'identifiant est *dérivé*, jamais *choisi*.

Règle (§5.1.1, qui amende MET-13) — deux entrées, lues dans HubSpot :

- la propriété obligatoire **`type_de_contrat`** : `CE` (convention d'étude), `CC` (convention
  cadre) ou `BC` (bon de commande encadré par une CC) ;
- le **nom de la transaction** (`dealname`).

| Type | Nom de transaction | Identifiant |
|---|---|---|
| CE | `3732 - Audit de l'infrastructure …` | `3732` |
| CC | `4117 - EDF …` | `4117` |
| BC | `4117 - BC 1 - Etude de …` | `41171` (`BC 12` → `411712`) |

Le nom d'un BC n'est reconnu que sous la **forme stricte** `NNNN - BC n`, éventuellement suivie
de ` - <libellé>`. Un type qui contredit la forme du nom (BC sans `BC n`, CE ou CC avec `BC n`)
est refusé : deviner lequel des deux se trompe reviendrait à choisir un identifiant au hasard.

Trois échecs sont possibles, et aucun n'est silencieux :

- **MET-14** — le nom ne commence pas par 4 chiffres : `invalid_deal_name` (400) ;
- **§5.1.1** — `type_de_contrat` absent ou inconnu : `invalid_contract_type` (400) ; type et nom
  contradictoires : `contract_type_mismatch` (409) ;
- **MET-15** — l'identifiant dérivé diffère de celui de l'étude existante : **aucune
  renumérotation automatique**. L'écart est constaté par `constater_ecarts` et suivi comme
  incohérence (`services/incoherences.py`) ; il se corrige dans HubSpot, ou, si HubSpot est
  juste, par un alignement explicite de l'étude (`services/alignement_hubspot.py`), qui
  redérive l'identifiant par ce module.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Final

from app.core import libelles
from app.core.constants import (
    INCOHERENCE_NUMERO_DIVERGENT,
    INCOHERENCE_TYPE_CONTRADICTOIRE,
    LONGUEUR_NUMERO_CONVENTION,
    MOTIF_NUMERO_CONVENTION,
    MOTIF_NUMERO_ETUDE,
    TYPE_CONTRAT_BC,
    TYPES_CONTRAT,
)
from app.core.errors import (
    CODE_CONTRACT_TYPE_MISMATCH,
    CODE_INVALID_CONTRACT_TYPE,
    CODE_INVALID_DEAL_NAME,
    CODE_STUDY_NUMBER_MISMATCH,
    AppError,
)
from app.integrations.hubspot import PROPRIETE_TYPE_CONTRAT, TypeContratPortail

#: Forme **stricte** du nom d'un bon de commande : `NNNN - BC n`, éventuellement suivi de
#: ` - <libellé>`. Les espaces de tête et de fin sont retirés avant comparaison, comme pour
#: les autres noms ; rien d'autre n'est toléré (§5.1.1).
_MOTIF_NOM_BC: Final[re.Pattern[str]] = re.compile(
    r"\A(?P<convention>[0-9]{4}) - BC (?P<bc>[1-9][0-9]*)(?: - (?P<titre>.*))?\Z", re.DOTALL
)
#: Indice d'un nom « qui ressemble » à un BC sans en respecter la forme stricte. Sert
#: uniquement à refuser un type CE/CC dont le nom porte manifestement un numéro de BC.
_MOTIF_MENTION_BC: Final[re.Pattern[str]] = re.compile(r"\A[0-9]{4}\s*-?\s*BC\s*[0-9]")

#: Séparateur entre l'identifiant d'une CE ou d'une CC et son libellé (`3732 - Audit`) : la
#: forme n'est pas imposée à ces noms, d'où un tiret et des espaces facultatifs.
_MOTIF_SEPARATEUR_TITRE: Final[re.Pattern[str]] = re.compile(r"\A\s*-?\s*")

#: Le nom de transaction est réinjecté dans un message d'erreur : on le borne pour ne pas
#: renvoyer une charge arbitraire au client ni polluer les journaux.
_LONGUEUR_MAX_NOM_CITE: Final[int] = 120

#: Ré-exportés pour les appelants qui ne manipulent qu'un identifiant déjà dérivé.
__all__ = [
    "MOTIF_NUMERO_ETUDE",
    "PROPRIETE_TYPE_CONTRAT",
    "Ecart",
    "IdentifiantEtude",
    "constater_ecarts",
    "deriver_identifiant",
    "lire_type_contrat",
]


@dataclass(frozen=True, slots=True)
class IdentifiantEtude:
    """Identifiant d'étude dérivé d'une transaction (§5.1.1)."""

    #: Identifiant unique de l'étude : `3732`, `4117`, `41171`.
    numero: str
    #: `CE`, `CC` ou `BC`.
    type_contrat: str
    #: Les 4 chiffres de tête : l'étude elle-même pour une CE ou une CC, sa CC pour un BC.
    numero_convention: str
    #: Numéro du bon de commande pour un BC, `None` sinon.
    numero_bc: int | None = None
    #: Nom de la transaction sans son préfixe d'identifiant (`4123 - BC 3 - Refonte` →
    #: `Refonte`), `None` s'il ne reste rien. Libellé d'affichage : n'entre pas dans l'identifiant.
    titre: str | None = None

    @property
    def est_bc(self) -> bool:
        return self.type_contrat == TYPE_CONTRAT_BC


@dataclass(frozen=True, slots=True)
class Ecart:
    """Écart constaté entre une étude et sa transaction — non levant, pour l'affichage.

    `erreur` est l'erreur qu'une opération d'**écriture** doit lever face à cet écart : la
    carte affiche un bandeau, la resynchronisation refuse.
    """

    nature: str
    erreur: AppError
    details: dict[str, Any] = field(default_factory=dict)


def _citer(dealname: object) -> str:
    """Représentation courte et sûre du nom de transaction pour un message d'erreur."""
    texte = "" if dealname is None else str(dealname)
    if len(texte) > _LONGUEUR_MAX_NOM_CITE:
        texte = texte[:_LONGUEUR_MAX_NOM_CITE] + "…"
    return texte


def _erreur_nom_transaction(dealname: object, raison: str) -> AppError:
    """Erreur MET-14 : explicite, citant le nom de transaction fautif."""
    nom_cite = _citer(dealname)
    return AppError(
        CODE_INVALID_DEAL_NAME,
        f"Le nom de la transaction HubSpot « {nom_cite} » ne permet pas de dériver "
        f"l'identifiant de l'étude : {raison} Le nom doit commencer par les "
        f"{LONGUEUR_NUMERO_CONVENTION} chiffres du numéro (forme « NNNN - libellé »), ou, "
        "pour un bon de commande, prendre la forme « NNNN - BC n ». "
        "Corrigez le nom de la transaction dans HubSpot, puis réessayez.",
        400,
        details={
            "dealname": nom_cite,
            "raison": raison,
            "attendu": (
                f"{LONGUEUR_NUMERO_CONVENTION} chiffres en tête du nom, ou « NNNN - BC n » "
                "pour un bon de commande"
            ),
        },
    )


def _erreur_type_contradictoire(dealname: object, type_contrat: str, raison: str) -> AppError:
    return AppError(
        CODE_CONTRACT_TYPE_MISMATCH,
        f"Le type de contrat de la transaction HubSpot ({libelles.TYPES_CONTRAT[type_contrat]}) "
        f"ne correspond pas à son nom « {_citer(dealname)} » : {raison} Corrigez le type de "
        "contrat ou le nom de la transaction dans HubSpot.",
        409,
        details={"dealname": _citer(dealname), "type_contrat": type_contrat, "raison": raison},
    )


def _brut(valeur: object, portail: TypeContratPortail | None) -> str:
    """Type de contrat tel que la transaction le porte : la valeur du portail quand le client
    HubSpot n'a pas pu la traduire, la valeur reçue sinon."""
    if portail is not None:
        return portail.valeur or ""
    return valeur.strip() if isinstance(valeur, str) else ""


def lire_type_contrat(valeur: object, *, portail: TypeContratPortail | None = None) -> str:
    """Code du type de contrat (`CE`, `CC`, `BC`) validé, ou `invalid_contract_type` (400).

    Le client HubSpot rend la propriété déjà traduite en code ; quand il n'a pas pu, `portail`
    porte ce que le portail en dit (`hubspot.TypeContratPortail`), et le refus le cite tel quel :
    nom de la propriété, valeur, valeurs attendues. La propriété est obligatoire dans HubSpot :
    son absence est une erreur explicite, jamais un repli sur « CE » — un repli ferait d'une
    convention cadre une étude à part entière.
    """
    brut = _brut(valeur, portail)
    if portail is None and brut in TYPES_CONTRAT:
        return brut
    nom = PROPRIETE_TYPE_CONTRAT if portail is None else portail.propriete
    valeurs = {code: code for code in TYPES_CONTRAT} if portail is None else portail.valeurs
    attendu = ", ".join(
        f"« {valeurs[code]} » ({libelles.TYPES_CONTRAT[code].lower()})" for code in TYPES_CONTRAT
    )
    raise AppError(
        CODE_INVALID_CONTRACT_TYPE,
        f"La propriété « {nom} » (type de contrat) de la transaction HubSpot est "
        + ("vide" if not brut else f"inconnue (« {_citer(brut)} »)")
        + f" : elle doit valoir {attendu}. Renseignez-la dans HubSpot, puis réessayez.",
        400,
        details={
            "propriete": nom,
            "valeur": _citer(brut) or None,
            "attendu": [valeurs[code] for code in TYPES_CONTRAT],
        },
    )


def _titre(reste: str | None) -> str | None:
    """Libellé restant après l'identifiant, ou `None` s'il est vide."""
    titre = (reste or "").strip()
    return titre or None


def deriver_identifiant(
    dealname: object, type_contrat: object, *, portail: TypeContratPortail | None = None
) -> IdentifiantEtude:
    """Dérive l'identifiant d'étude du nom et du type de contrat de la transaction (§5.1.1).

    **Fonction unique** d'attribution (MET-13) : la création, la resynchronisation et le
    contrôle de cohérence passent tous par elle. `portail` : voir `lire_type_contrat`.

    Seule normalisation appliquée : les **espaces de tête et de fin sont retirés**. Ils sont
    invisibles à l'écran, non sémantiques, et introduits par simple copier-coller dans
    HubSpot. Rien d'autre n'est normalisé : ni les caractères Unicode ressemblant à des
    chiffres, ni un séparateur manquant, ni la casse.
    """
    type_valide = lire_type_contrat(type_contrat, portail=portail)

    if not isinstance(dealname, str):
        raise _erreur_nom_transaction(dealname, "le nom de la transaction est absent.")
    nom = dealname.strip()
    if not nom:
        raise _erreur_nom_transaction(dealname, "le nom de la transaction est vide.")

    forme_bc = _MOTIF_NOM_BC.match(nom)

    if type_valide == TYPE_CONTRAT_BC:
        if forme_bc is None:
            raise _erreur_type_contradictoire(
                dealname,
                type_valide,
                "le nom d'un bon de commande doit prendre la forme « NNNN - BC n », où NNNN "
                "est le numéro de la convention cadre et n celui du bon de commande, "
                "éventuellement suivie de « - libellé ».",
            )
        convention = forme_bc.group("convention")
        numero_bc = int(forme_bc.group("bc"))
        return IdentifiantEtude(
            numero=f"{convention}{numero_bc}",
            type_contrat=type_valide,
            numero_convention=convention,
            numero_bc=numero_bc,
            titre=_titre(forme_bc.group("titre")),
        )

    if forme_bc is not None or _MOTIF_MENTION_BC.match(nom):
        raise _erreur_type_contradictoire(
            dealname,
            type_valide,
            "le nom porte un numéro de bon de commande.",
        )

    if len(nom) < LONGUEUR_NUMERO_CONVENTION:
        raise _erreur_nom_transaction(
            dealname,
            f"le nom est trop court ({len(nom)} caractère(s) pour "
            f"{LONGUEUR_NUMERO_CONVENTION} attendus).",
        )
    candidat = nom[:LONGUEUR_NUMERO_CONVENTION]
    if not MOTIF_NUMERO_CONVENTION.match(candidat):
        raise _erreur_nom_transaction(
            dealname,
            f"ses {LONGUEUR_NUMERO_CONVENTION} premiers caractères « {candidat} » ne sont pas "
            f"{LONGUEUR_NUMERO_CONVENTION} chiffres.",
        )
    return IdentifiantEtude(
        numero=candidat,
        type_contrat=type_valide,
        numero_convention=candidat,
        titre=_titre(_MOTIF_SEPARATEUR_TITRE.sub("", nom[LONGUEUR_NUMERO_CONVENTION:])),
    )


def constater_ecarts(
    *,
    numero_en_base: str,
    type_en_base: str,
    dealname: object,
    type_contrat: object,
    portail: TypeContratPortail | None = None,
) -> list[Ecart]:
    """Écarts entre une étude existante et l'état actuel de sa transaction — **non levant**.

    Liste vide : l'étude et sa transaction concordent. Sinon, chaque écart porte l'erreur
    qu'une écriture doit lever. Rien n'est jamais renuméroté (MET-15) : cette fonction
    constate, elle ne corrige pas. `portail` : voir `lire_type_contrat`.
    """
    try:
        identifiant = deriver_identifiant(dealname, type_contrat, portail=portail)
    except AppError as erreur:
        nature = (
            INCOHERENCE_NUMERO_DIVERGENT
            if erreur.code == CODE_INVALID_DEAL_NAME
            else INCOHERENCE_TYPE_CONTRADICTOIRE
        )
        return [
            Ecart(
                nature=nature,
                erreur=erreur,
                details={
                    "numero_en_base": numero_en_base,
                    "type_en_base": type_en_base,
                    "dealname": _citer(dealname),
                    "type_hubspot": _citer(_brut(type_contrat, portail)) or None,
                    "raison": erreur.code,
                },
            )
        ]

    ecarts: list[Ecart] = []
    if identifiant.type_contrat != type_en_base:
        ecarts.append(
            Ecart(
                nature=INCOHERENCE_TYPE_CONTRADICTOIRE,
                erreur=AppError(
                    CODE_CONTRACT_TYPE_MISMATCH,
                    f"Type de contrat : {libelles.TYPES_CONTRAT[type_en_base]} dans ETIC Docs, "
                    f"{libelles.TYPES_CONTRAT[identifiant.type_contrat]} dans HubSpot. Si HubSpot "
                    "est juste, alignez l'étude depuis la carte HubSpot ; sinon, corrigez le type "
                    "de contrat dans HubSpot.",
                    409,
                    details={
                        "type_en_base": type_en_base,
                        "type_hubspot": identifiant.type_contrat,
                    },
                ),
                details={
                    "numero_en_base": numero_en_base,
                    "type_en_base": type_en_base,
                    "type_hubspot": identifiant.type_contrat,
                    "dealname": _citer(dealname),
                },
            )
        )
    if identifiant.numero != numero_en_base:
        ecarts.append(
            Ecart(
                nature=INCOHERENCE_NUMERO_DIVERGENT,
                erreur=AppError(
                    CODE_STUDY_NUMBER_MISMATCH,
                    f"Identifiant : {numero_en_base} dans ETIC Docs, {identifiant.numero} dans "
                    "HubSpot. Si HubSpot est juste, renumérotez l'étude depuis la carte HubSpot ; "
                    "sinon, renommez la transaction dans HubSpot.",
                    409,
                    details={
                        "numero_en_base": numero_en_base,
                        "numero_derive": identifiant.numero,
                        "dealname": _citer(dealname),
                    },
                ),
                details={
                    "numero_en_base": numero_en_base,
                    "numero_derive": identifiant.numero,
                    "dealname": _citer(dealname),
                },
            )
        )
    return ecarts
