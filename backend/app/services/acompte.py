"""Acompte et solde d'une PC, CE ou BC — GEN-18 (cahier §5.7).

Module **pur** : ni base, ni réseau. Il lit le JSON d'étude validé et rend les montants que
la fenêtre d'acompte affiche (`generation/demandes.py`) et que les balises impriment
(`resolution_balises`, racines `acompte` et `solde`). Un seul calcul pour les deux : la fenêtre
ne peut pas annoncer un acompte que le document imprimerait autrement.

L'enregistrement du choix, lui, vit dans `generation/acompte.py` : il resynchronise, écrit et
journalise.

------------------------------------------------------------------------------------------
Base, arrondis, TVA
------------------------------------------------------------------------------------------

- **Base** : le montant total hors taxe de l'étude, **frais compris** (GEN-18) — le prix des
  phases (le total signé sans frais de la transaction, à défaut le prix des phases facturées,
  comme pour les frais, `prix_sans_frais`, seule définition de cette base) plus les frais de
  gestion et l'éco-participation **effectifs** du bloc `transaction` (§5.4.4). Un prix à `0`
  rend la base inconnue — un total signé à `0` ne retombe pas sur le prix des phases, comme
  pour les frais ; un frais à `0` est un montant négocié et compte pour zéro. Sans prix ou avec un
  frais inconnu, la base est inconnue : la génération refuse la donnée manquante (GEN-04).
- **Composition** : l'acompte facture d'abord **tous les frais** (frais de gestion, puis
  éco-participation), puis un **nombre entier de JEH facturés**, à leur prix, choisi pour que
  l'acompte soit le **plus petit montant qui atteint** le pourcentage demandé — un plancher,
  que l'acompte égale ou dépasse de moins d'un JEH. Il reste toujours au moins un JEH au
  solde : un acompte ne facture pas toute l'étude ; si le plancher demandait tous les JEH,
  l'acompte est, par exception, le plus grand montant en dessous. Sans frais, il facture au
  moins un JEH : un acompte n'est pas nul. Les JEH se comptent par prix, sans regarder la
  phase ni l'intervenant ; à montant égal, ceux des premiers prix du phasage d'abord. Sans
  JEH à retenir — avant le phasage, phases toutes gratuites, ou un seul JEH sans frais —, un
  acompte actif n'a pas de composition : ses montants sont inconnus et la génération refuse
  la donnée manquante (GEN-04).
- **Pourcentage réel** : celui que l'acompte obtenu représente du total, au centième ; c'est
  lui que les documents impriment, et le solde en est le complément à 100.
- **Arrondis** : frais et prix du JEH sont au centime, l'acompte aussi ; le solde est le
  **reste** — acompte et solde font toujours exactement le total. Les montants TTC sont
  arrondis **demi vers le haut** comme tout montant imprimé : le total TTC, l'acompte TTC, et
  le solde TTC en est la différence.
- **TVA** : aucun paramètre ne la règle ; les montants TTC, indicatifs, appliquent
  `TAUX_TVA_POURCENT` (20 %, `core/constants.py`, seule constante du taux). Sur la même base,
  `montants_etude` rend le total de l'étude hors taxe, sa TVA et son total TTC (balises
  `etude.montant_ht`, `etude.montant_tva`, `etude.montant_ttc`).
- **Sans acompte**, l'acompte vaut zéro et le solde porte le total (GEN-18).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from app.core.constants import TAUX_TVA_POURCENT
from app.core.typographie import au_centime
from app.schemas.etude_json import EtudeJsonV7, arrondir_montant

#: Coefficient hors taxe → toutes taxes comprises.
_COEFFICIENT_TTC: Final[float] = 1 + TAUX_TVA_POURCENT / 100


#: Bornes de `_jeh_au_plus_pres` : la taille du champ des montants atteignables, en pas du plus
#: grand diviseur commun des prix — 10 millions d'euros de JEH à des prix en euros entiers,
#: 100 000 € à des prix au centime sans diviseur commun —, et le nombre de JEH, que la remontée
#: parcourt. Au-delà — un JSON édité à la main —, l'acompte est dit démesuré plutôt que calculé
#: sans borne de mémoire ni de temps.
_PAS_MAXIMUM: Final[int] = 10_000_000
_JEH_MAXIMUM: Final[int] = 100_000


class SansMontants(StrEnum):
    """Pourquoi un choix d'acompte n'a pas de montants."""

    #: Le total hors taxe de l'étude n'est pas connu (`total_ht`).
    SANS_TOTAL = "sans_total"
    #: Acompte actif sans JEH facturé à retenir : aucun, ou un seul et pas de frais.
    SANS_JEH = "sans_jeh"
    #: Étude hors des bornes du calcul (`_PAS_MAXIMUM`, `_JEH_MAXIMUM`).
    DEMESURE = "demesure"


@dataclass(frozen=True, slots=True)
class JehAcompte:
    """Des JEH d'un même prix : ceux que l'étude facture, ou ceux qu'un acompte en retient."""

    nb_jeh: int
    prix_jeh: float


@dataclass(frozen=True, slots=True)
class MontantsAcompte:
    """Acompte et solde d'une étude, hors taxe et, à titre indicatif, toutes taxes comprises."""

    total_ht: float
    acompte_ht: float
    solde_ht: float
    acompte_ttc: float
    solde_ttc: float
    #: Ce que l'acompte représente du total, au centième : 30.06 pour 30,06 %. 0 sans acompte.
    pourcentage_reel: float
    #: Frais de gestion et éco-participation, que l'acompte facture en entier. 0 sans acompte.
    frais_ht: float
    #: Les JEH que l'acompte facture, par prix, dans l'ordre du phasage. Vide sans acompte.
    jeh: tuple[JehAcompte, ...]
    #: Les JEH facturés qui restent au solde : tous sans acompte.
    nb_jeh_solde: int

    @property
    def nb_jeh_acompte(self) -> int:
        return sum(lot.nb_jeh for lot in self.jeh)


def prix_sans_frais(modele: EtudeJsonV7) -> float | None:
    """Prix de l'étude sans les frais : le prix des phases facturées, à défaut — avant le
    phasage — le total signé de la transaction (§15.39).

    Les phases d'abord : c'est leur prix que le tableau de budget d'un document additionne, et
    le total HT imprimé doit en être la somme, frais compris. Le total signé ne s'en écarte que
    de l'arrondi au centime du prix du JEH, sans quoi l'étude est incohérente (PHA-04) et ne se
    génère pas.

    Seule définition de cette base : les frais (`frais.py`) et l'acompte (`total_ht`) la
    partagent. Ici, dans le module pur, parce que les balises (`resolution_balises`) importent
    l'acompte sans rien tirer de la base ni du réseau.
    """
    if modele.phases:
        return modele.totaux.prix_total
    return modele.transaction.montant_total_sans_frais


def _frais(modele: EtudeJsonV7) -> float | None:
    """Frais de gestion et éco-participation effectifs de la transaction, `None` si l'un des
    deux n'est pas connu ; un frais à 0 est un montant."""
    transaction = modele.transaction
    frais = (transaction.montant_frais_gestion, transaction.montant_eco_participation)
    if any(montant is None for montant in frais):
        return None
    return arrondir_montant(sum(montant or 0.0 for montant in frais))


def total_ht(modele: EtudeJsonV7) -> float | None:
    """Montant total hors taxe de l'étude, frais compris, ou `None` s'il n'est pas connu.

    Base : `prix_sans_frais`. Sans phase réalisée, une base nulle la rend inconnue — un acompte
    sur 0 € imprimerait un document faux —, quand un frais nul compte pour zéro. Le prix de
    phases réalisées toutes gratuites, lui, est un vrai 0 (GEN-16) ; un prix de phase inconnu la
    rend inconnue."""
    prix = prix_sans_frais(modele)
    frais = _frais(modele)
    if prix is None or (not prix and not modele.phases_realisees) or frais is None:
        return None
    return arrondir_montant(prix + frais)


@dataclass(frozen=True, slots=True)
class MontantsEtude:
    """Montant total de l'étude, frais compris : hors taxe, TVA et toutes taxes comprises.
    `total_ht + tva == total_ttc`, au centime : la TVA est la différence des deux totaux."""

    total_ht: float
    tva: float
    total_ttc: float


def _total_ttc(total: float) -> float:
    """Le total TTC d'un total HT, arrondi au centime — le même pour l'étude et l'acompte."""
    return arrondir_montant(total * _COEFFICIENT_TTC)


def montants_etude(modele: EtudeJsonV7) -> MontantsEtude | None:
    """HT, TVA et TTC de l'étude sur la base de l'acompte (`total_ht`), `None` si elle n'est
    pas connue. Ne dépend d'aucun choix d'acompte : un document sans acompte les imprime."""
    total = total_ht(modele)
    if total is None:
        return None
    ttc = _total_ttc(total)
    return MontantsEtude(total_ht=total, tva=arrondir_montant(ttc - total), total_ttc=ttc)


def _centimes(montant: float) -> int:
    return int(au_centime(montant) * 100)


def jeh_factures(modele: EtudeJsonV7) -> tuple[JehAcompte, ...]:
    """Les JEH que l'étude facture, regroupés par prix dans l'ordre de leur première phase :
    ceux des phases facturées, ni offertes ni optionnelles, à un prix non nul (GEN-16)."""
    par_prix: dict[float, int] = {}
    for phase in modele.phases:
        if phase.retribuee and phase.prix_jeh is not None:
            par_prix[phase.prix_jeh] = par_prix.get(phase.prix_jeh, 0) + phase.nb_jeh
    return tuple(JehAcompte(nb_jeh=nb, prix_jeh=prix) for prix, nb in par_prix.items())


def _jeh_au_plus_pres(
    factures: Sequence[tuple[int, int]], *, frais: int, total: int, centiemes: int
) -> list[int] | SansMontants:
    """Combien de JEH de chaque prix retenir pour que `frais` plus ces JEH soit le plus petit
    montant à atteindre `centiemes / 10 000` du `total`, à défaut le plus grand en dessous — le
    problème de la somme de sous-ensembles, bornée.

    `factures` : (prix en centimes, nombre de JEH) par prix, non vide ; `centiemes` : le
    pourcentage cible en centièmes de pour cent. Tout est entier, donc exact.

    Programmation dynamique sur un champ de bits : le bit `s` d'une étape dit que `s` pas de
    JEH sont atteignables avec les prix déjà vus (le pas est le plus grand diviseur commun
    des prix). Les `n` JEH d'un prix s'ajoutent par lots de 1, 2, 4… : `log n` décalages au
    lieu de `n`. Un calcul glouton, lui, manquerait l'optimum dès le deuxième prix.
    """
    pas = math.gcd(*(prix for prix, _ in factures))
    tous = sum(prix * nb for prix, nb in factures) // pas
    if tous > _PAS_MAXIMUM or sum(nb for _, nb in factures) > _JEH_MAXIMUM:
        return SansMontants.DEMESURE
    etapes = [1]
    for prix, nb in factures:
        atteignables = etapes[-1]
        reste, lot = nb, 1
        while reste:
            pris = min(lot, reste)
            atteignables |= atteignables << (pris * prix // pas)
            reste -= pris
            lot *= 2
        etapes.append(atteignables)
    # Jamais tous les JEH : seule leur totalité atteint ce bit, les prix étant non nuls.
    atteignables = etapes[-1] & ~(1 << tous)
    if not frais:
        atteignables &= ~1  # ni un acompte à 0 € : sans frais, au moins un JEH
    if not atteignables:
        return SansMontants.SANS_JEH

    # Le plus petit montant atteignable qui atteint la cible : `seuil` est le premier nombre de
    # pas de JEH à l'atteindre avec les frais (0 si les frais y suffisent). Faute d'en avoir un
    # — il faudrait tous les JEH —, le plus grand en dessous.
    manque = centiemes * total - 10_000 * frais
    seuil = min(tous, max(0, -(-manque // (10_000 * pas))))
    au_dela = atteignables >> seuil
    if au_dela:
        retenu = seuil + (au_dela & -au_dela).bit_length() - 1
    else:
        retenu = atteignables.bit_length() - 1
    # Remontée, du dernier prix au premier, en y prenant le moins possible : à montant égal,
    # les JEH des premiers prix du phasage d'abord.
    # Chaque étape est lue en octets : tester un bit n'y recopie pas tout le champ.
    nombres = [0] * len(factures)
    for rang in range(len(factures) - 1, -1, -1):
        prix, nb = factures[rang]
        octets = etapes[rang].to_bytes(tous // 8 + 1, "little")
        for pris in range(nb + 1):
            avant = retenu - pris * prix // pas
            if avant >= 0 and octets[avant >> 3] >> (avant & 7) & 1:
                nombres[rang], retenu = pris, avant
                break
    return nombres


def calculer(
    total: float,
    *,
    frais: float,
    jeh: Sequence[JehAcompte],
    actif: bool,
    pourcentage: float,
) -> MontantsAcompte | SansMontants:
    """Acompte et solde d'un total hors taxe : les `frais`, puis un nombre entier des `jeh`
    facturés, pour atteindre `pourcentage` du total (voir l'en-tête). Sans acompte, le solde
    porte le total. Un acompte actif sans composition rend le motif (`SansMontants`)."""
    jeh = [lot for lot in jeh if lot.nb_jeh > 0 and _centimes(lot.prix_jeh) > 0]
    retenus: tuple[JehAcompte, ...] = ()
    acompte_ht = 0.0
    if actif:
        if not jeh:
            return SansMontants.SANS_JEH
        nombres = _jeh_au_plus_pres(
            [(_centimes(lot.prix_jeh), lot.nb_jeh) for lot in jeh],
            frais=_centimes(frais),
            total=_centimes(total),
            centiemes=round(pourcentage * 100),
        )
        if isinstance(nombres, SansMontants):
            return nombres
        retenus = tuple(
            JehAcompte(nb_jeh=nb, prix_jeh=lot.prix_jeh)
            for lot, nb in zip(jeh, nombres, strict=True)
            if nb
        )
        acompte_ht = arrondir_montant(frais + sum(lot.nb_jeh * lot.prix_jeh for lot in retenus))
    total_ttc = _total_ttc(total)
    acompte_ttc = arrondir_montant(acompte_ht * _COEFFICIENT_TTC)
    return MontantsAcompte(
        total_ht=total,
        acompte_ht=acompte_ht,
        solde_ht=arrondir_montant(total - acompte_ht),
        acompte_ttc=acompte_ttc,
        solde_ttc=arrondir_montant(total_ttc - acompte_ttc),
        # Ni 0 % ni 100 % pour un acompte qui n'est ni nul ni total, si petit ou grand soit-il.
        pourcentage_reel=(
            min(99.99, max(0.01, arrondir_montant(acompte_ht * 100 / total))) if acompte_ht else 0.0
        ),
        frais_ht=frais if actif else 0.0,
        jeh=retenus,
        nb_jeh_solde=sum(lot.nb_jeh for lot in jeh) - sum(lot.nb_jeh for lot in retenus),
    )


def montants(
    modele: EtudeJsonV7, *, actif: bool, pourcentage: float
) -> MontantsAcompte | SansMontants:
    """Les montants d'un choix d'acompte sur cette étude, ou pourquoi il n'en a pas : base
    inconnue, ou acompte actif sans composition (`calculer`)."""
    total, frais = total_ht(modele), _frais(modele)
    if total is None or frais is None:
        return SansMontants.SANS_TOTAL
    return calculer(
        total,
        frais=frais,
        jeh=jeh_factures(modele),
        actif=actif,
        pourcentage=pourcentage,
    )
