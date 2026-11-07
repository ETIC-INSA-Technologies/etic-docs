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
- **Arrondis** : l'acompte est arrondi au centime, **demi vers le haut** comme tout montant
  imprimé (1 234,125 € → 1 234,13 €), le solde est le **reste** — acompte et solde
  font toujours exactement le total. Même règle pour les montants TTC : le total TTC est
  arrondi, l'acompte TTC aussi, le solde TTC en est la différence.
- **TVA** : aucun paramètre ne la règle ; les montants TTC, indicatifs, appliquent
  `TAUX_TVA_POURCENT` (20 %, `core/constants.py`, seule constante du taux). Sur la même base,
  `montants_etude` rend le total de l'étude hors taxe, sa TVA et son total TTC (balises
  `etude.montant_ht`, `etude.montant_tva`, `etude.montant_ttc`).
- **Sans acompte**, l'acompte vaut zéro et le solde porte le total (GEN-18).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from app.core.constants import TAUX_TVA_POURCENT
from app.core.typographie import au_centime
from app.schemas.etude_json import EtudeJsonV7, arrondir_montant

#: Coefficient hors taxe → toutes taxes comprises.
_COEFFICIENT_TTC: Final[float] = 1 + TAUX_TVA_POURCENT / 100


def _au_centime(montant: float) -> float:
    """Un montant arrondi au centime, demi vers le haut (`typographie.au_centime`)."""
    return float(au_centime(montant))


@dataclass(frozen=True, slots=True)
class MontantsAcompte:
    """Acompte et solde d'une étude, hors taxe et, à titre indicatif, toutes taxes comprises."""

    total_ht: float
    acompte_ht: float
    solde_ht: float
    acompte_ttc: float
    solde_ttc: float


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


def total_ht(modele: EtudeJsonV7) -> float | None:
    """Montant total hors taxe de l'étude, frais compris, ou `None` s'il n'est pas connu.

    Base : `prix_sans_frais`. Sans phase réalisée, une base nulle la rend inconnue — un acompte
    sur 0 € imprimerait un document faux —, quand un frais nul compte pour zéro. Le prix de
    phases réalisées toutes gratuites, lui, est un vrai 0 (GEN-16) ; un prix de phase inconnu la
    rend inconnue."""
    transaction = modele.transaction
    prix = prix_sans_frais(modele)
    frais = (transaction.montant_frais_gestion, transaction.montant_eco_participation)
    if prix is None or (not prix and not modele.phases_realisees) or any(m is None for m in frais):
        return None
    return arrondir_montant(prix + sum(montant or 0.0 for montant in frais))


@dataclass(frozen=True, slots=True)
class MontantsEtude:
    """Montant total de l'étude, frais compris : hors taxe, TVA et toutes taxes comprises.
    `total_ht + tva == total_ttc`, au centime : la TVA est la différence des deux totaux."""

    total_ht: float
    tva: float
    total_ttc: float


def _total_ttc(total: float) -> float:
    """Le total TTC d'un total HT, arrondi au centime — le même pour l'étude et l'acompte."""
    return _au_centime(total * _COEFFICIENT_TTC)


def montants_etude(modele: EtudeJsonV7) -> MontantsEtude | None:
    """HT, TVA et TTC de l'étude sur la base de l'acompte (`total_ht`), `None` si elle n'est
    pas connue. Ne dépend d'aucun choix d'acompte : un document sans acompte les imprime."""
    total = total_ht(modele)
    if total is None:
        return None
    ttc = _total_ttc(total)
    return MontantsEtude(total_ht=total, tva=_au_centime(ttc - total), total_ttc=ttc)


def calculer(total: float, *, actif: bool, pourcentage: float) -> MontantsAcompte:
    """Acompte et solde d'un total hors taxe — sans acompte, le solde porte le total. Arrondis
    demi vers le haut (`_au_centime`) ; le solde est le reste."""
    acompte_ht = _au_centime(total * pourcentage / 100) if actif else 0.0
    total_ttc = _total_ttc(total)
    acompte_ttc = _au_centime(acompte_ht * _COEFFICIENT_TTC)
    return MontantsAcompte(
        total_ht=total,
        acompte_ht=acompte_ht,
        solde_ht=_au_centime(total - acompte_ht),
        acompte_ttc=acompte_ttc,
        solde_ttc=_au_centime(total_ttc - acompte_ttc),
    )


def montants(modele: EtudeJsonV7, *, actif: bool, pourcentage: float) -> MontantsAcompte | None:
    """Les montants d'un choix d'acompte sur cette étude, `None` si sa base n'est pas connue."""
    total = total_ht(modele)
    return None if total is None else calculer(total, actif=actif, pourcentage=pourcentage)
