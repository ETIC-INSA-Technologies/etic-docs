/**
 * Rendu d'un point d'entrée de carte dans l'exécuteur du SDK, pour l'un ou l'autre emplacement
 * (`crm.record.sidebar`, `crm.record.tab`), et les aides de recherche qui vont avec.
 */

import { createRenderer } from '@hubspot/ui-extensions/testing';
import type { ComponentType } from 'react';
import { vi } from 'vitest';

import type { EmplacementCarte, ProprietesExtension } from '../extension.ts';

let transactions = 0;

/**
 * Rend `Composant` comme HubSpot le monterait à `emplacement`, avec le contexte et les actions
 * simulés du SDK (`rendu.mocks`).
 *
 * Une transaction par rendu : le SDK ne démonte jamais un renderer, et l'appel tardif d'une carte
 * d'un test précédent ne doit pas compter pour celle-ci (`appelsPour`).
 */
export function rendreCarte<TEmplacement extends EmplacementCarte>(
  Composant: ComponentType<ProprietesExtension<TEmplacement>>,
  emplacement: TEmplacement,
) {
  const rendu = createRenderer(emplacement);
  transactions += 1;
  rendu.mocks.context.crm.objectId = transactions;
  // Les espions sont des actions (le SDK le vérifie pour un emplacement donné) ; le générique
  // empêche TypeScript de le déduire, d'où la conversion.
  const actions = rendu.mocks
    .actions as ProprietesExtension<TEmplacement>['actions'];
  rendu.render(<Composant context={rendu.mocks.context} actions={actions} />);
  return rendu;
}

export type RenduCarte = ReturnType<typeof rendreCarte>;

/** La transaction affichée, telle que la carte la lit dans le contexte simulé. */
export function transactionDe(rendu: RenduCarte): string {
  return String(rendu.mocks.context.crm.objectId);
}

/**
 * Nombre d'appels d'une fonction simulée du client (`vi.mock` de `api/client.ts`) pour la
 * transaction de `rendu` : son premier argument est l'identifiant de la transaction.
 */
export function appelsPour(
  simulee: (transaction: string, ...reste: never[]) => unknown,
  rendu: RenduCarte,
): number {
  return vi
    .mocked(simulee)
    .mock.calls.filter(([transaction]) => transaction === transactionDe(rendu))
    .length;
}

/** Prédicat de recherche : l'élément dont le texte est exactement `texte`. */
export function avecTexte(texte: string) {
  return (noeud: { text: string | null }) => noeud.text === texte;
}
