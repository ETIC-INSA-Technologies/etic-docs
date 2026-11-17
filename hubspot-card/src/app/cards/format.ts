/**
 * Mise en forme des valeurs affichées par la carte.
 *
 * Aucun libellé ici : statuts et natures d'incohérence arrivent rédigés par le
 * serveur (`*_libelle`), qui tient la seule table de traduction des valeurs stockées en ASCII
 * (`backend/app/core/libelles.py`). Restent les dates et les montants, que seule la carte sait
 * formater dans la locale de l'utilisateur, et la couleur d'une étiquette, qui est une affaire
 * de rendu.
 *
 * Le bac à sable des UI Extensions n'offre aucune garantie de locale : en cas d'échec, on
 * retombe sur la valeur brute plutôt que d'afficher « Invalid Date ».
 */

import type { StatutDocument, ValiditeIntervenant } from './api/types.ts';

function formaterInstant(
  iso: string,
  options: Intl.DateTimeFormatOptions,
): string {
  try {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) {
      return iso;
    }
    return new Intl.DateTimeFormat('fr-FR', options).format(date);
  } catch {
    return iso;
  }
}

/** Horodatage lisible (MET-08, affiché par HUB-04). */
export function formaterHorodatage(iso: string): string {
  return formaterInstant(iso, { dateStyle: 'short', timeStyle: 'short' });
}

/**
 * Date seule (`YYYY-MM-DD`) des phases du phasage : `formaterHorodatage` y ajouterait une heure
 * que le document ne donne pas.
 */
export function formaterDate(iso: string): string {
  // `YYYY-MM-DD` se lit en UTC (minuit UTC) : l'afficher dans le fuseau local donnerait la veille
  // à l'ouest de Greenwich. Un instant complet, lui, s'affiche à l'heure locale.
  const jourSeul = /^\d{4}-\d{2}-\d{2}$/.test(iso);
  return formaterInstant(iso, {
    dateStyle: 'short',
    ...(jourSeul ? { timeZone: 'UTC' } : {}),
  });
}

/** Durée en secondes, à la seconde : « 23 s », « 1 min 05 s » (durée d'une analyse, NFR-10). */
export function formaterDuree(secondes: number): string {
  const total = Math.round(secondes);
  if (total < 1) return "moins d'une seconde";
  if (total < 60) return `${total} s`;
  return `${Math.floor(total / 60)} min ${String(total % 60).padStart(2, '0')} s`;
}

/** Nombre à la française, décimales comprises quand il y en a (JEH entiers, montants non). */
function formaterNombre(valeur: number): string {
  try {
    return new Intl.NumberFormat('fr-FR', {
      maximumFractionDigits: 2,
    }).format(valeur);
  } catch {
    return String(valeur);
  }
}

/** Arrondi au centime, demi vers le haut sur l'écriture à 9 décimales : la règle du serveur
 *  (`core/typographie.au_centime`, `backend/tests/parite_frais.json`) ; montants et
 *  pourcentages saisis. */
export function arrondirCentime(valeur: number): number {
  // Au-delà, un flottant n'a plus de centimes (et `toFixed` passe en notation exponentielle).
  if (!Number.isFinite(valeur) || Math.abs(valeur) >= 1e15) return valeur;
  return (
    (Math.sign(valeur) *
      Math.round(Number(`${Math.abs(valeur).toFixed(9)}e2`))) /
    100
  );
}

/** Montant en euros — les prix du JSON d'étude sont tous en euros (§5.4.1) : « 1 234 € »
 *  s'il est rond, « 1 234,50 € » sinon, comme `formaterMontant` de l'admin. */
export function formaterMontant(valeur: number): string {
  try {
    return `${new Intl.NumberFormat('fr-FR', {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
      trailingZeroDisplay: 'stripIfInteger',
    }).format(arrondirCentime(valeur))} €`;
  } catch {
    return `${valeur} €`;
  }
}

/** Pourcentage à la française : 15 → « 15 % », 2.5 → « 2,5 % ». */
export function formaterPourcentage(valeur: number): string {
  return `${formaterNombre(valeur)} %`;
}

/** Un nombre et son mot accordé : 1 → « 1 phase », 3 → « 3 phases ». */
export function pluriel(
  nombre: number,
  singulier: string,
  plurielDuMot: string,
): string {
  return `${nombre} ${nombre > 1 ? plurielDuMot : singulier}`;
}

/** Variante visuelle du `StatusTag` associée à un statut (DATA-03). */
export function varianteStatut(
  statut: StatutDocument,
): 'default' | 'info' | 'success' {
  switch (statut) {
    case 'signe':
      return 'success';
    case 'envoye':
      return 'info';
    case 'brouillon':
      return 'default';
  }
}

/** Variante visuelle du `StatusTag` d'une validité d'intervenant. */
export function varianteValidite(
  validite: ValiditeIntervenant,
): 'success' | 'default' | 'danger' {
  switch (validite) {
    case 'valide':
      return 'success';
    case 'alumni':
      return 'default';
    case 'invalide':
      return 'danger';
  }
}

/**
 * Nom affiché d'un intervenant (HUB-03) : celui que le serveur vient de lire dans HubSpot, ou, à
 * défaut — HubSpot muet, contact sans prénom ni nom —, son identifiant de contact.
 */
export function nomIntervenant(
  nom: string | null | undefined,
  hubspotContactId: string,
): string {
  return nom ?? `Contact ${hubspotContactId}`;
}

/** `A`, `A et B`, `A, B et C`. */
export function enumerer(termes: readonly string[]): string {
  if (termes.length <= 1) {
    return termes.join('');
  }
  return `${termes.slice(0, -1).join(', ')} et ${termes[termes.length - 1]}`;
}
