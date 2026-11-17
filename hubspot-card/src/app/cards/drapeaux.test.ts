import { describe, expect, it } from 'vitest';

import {
  ACTION_APERCU,
  ACTION_PHASAGE,
  type ActionMet10,
} from './api/types.ts';
import { PERMISSION_WRITE } from './config.ts';
import { drapeauxEcriture } from './drapeaux.ts';
import { contexteCarte } from './test-utils/fabriques.ts';

/** Contexte d'un compte `write` dont une incohérence ouverte ferme `actions_fermees`. */
function avecIncoherence(actions_fermees: ActionMet10[]) {
  return contexteCarte({
    incoherences: [
      {
        id: 1,
        nature_libelle: 'Incohérence',
        comparaison: [],
        message: '',
        actions_fermees,
        reparation_contenu: null,
        destination: null,
        resynchronisable: false,
        contacts_a_associer: [],
      },
    ],
  });
}

describe('drapeauxEcriture', () => {
  it('ferme tout sans contexte (défaut fermé)', () => {
    expect(drapeauxEcriture(null)).toEqual({
      peutEcrire: false,
      verificationEnCours: false,
      synchroOuverte: false,
      ecritureOuverte: false,
      generationOuverte: false,
      phasageOuvert: false,
    });
  });

  it('ferme tout à un compte en lecture seule, même sans incohérence', () => {
    expect(
      drapeauxEcriture(contexteCarte({ permissions: ['eticdocs.read'] })),
    ).toEqual({
      peutEcrire: false,
      verificationEnCours: false,
      synchroOuverte: false,
      ecritureOuverte: false,
      generationOuverte: false,
      phasageOuvert: false,
    });
  });

  it('ferme tout à un compte en lecture seule, incohérence comprise', () => {
    expect(
      drapeauxEcriture({
        ...avecIncoherence([]),
        permissions: [],
      }),
    ).toEqual({
      peutEcrire: false,
      verificationEnCours: false,
      synchroOuverte: false,
      ecritureOuverte: false,
      generationOuverte: false,
      phasageOuvert: false,
    });
  });

  it('ouvre tout à un compte `write` sans incohérence', () => {
    expect(
      drapeauxEcriture(contexteCarte({ permissions: [PERMISSION_WRITE] })),
    ).toEqual({
      peutEcrire: true,
      verificationEnCours: false,
      synchroOuverte: true,
      ecritureOuverte: true,
      generationOuverte: true,
      phasageOuvert: true,
    });
  });

  it('ferme tout tant que le contexte lu en base n’est pas vérifié', () => {
    expect(
      drapeauxEcriture(
        contexteCarte({ permissions: [PERMISSION_WRITE], verifie: false }),
      ),
    ).toEqual({
      peutEcrire: true,
      verificationEnCours: true,
      synchroOuverte: false,
      ecritureOuverte: false,
      generationOuverte: false,
      phasageOuvert: false,
    });
  });

  // Une ligne par combinaison d'`actions_fermees`, pour un compte `write`.
  it.each<{
    cas: string;
    actions: ActionMet10[];
    ecriture: boolean;
    generation: boolean;
    phasage: boolean;
  }>([
    {
      cas: 'aucune action fermée (livrable à rattacher)',
      actions: [],
      ecriture: true,
      generation: true,
      phasage: true,
    },
    {
      cas: 'l’aperçu fermé',
      actions: [ACTION_APERCU],
      ecriture: false,
      generation: false,
      phasage: true,
    },
    {
      cas: 'le phasage fermé',
      actions: [ACTION_PHASAGE],
      ecriture: false,
      generation: true,
      phasage: false,
    },
    {
      cas: 'l’aperçu et le phasage fermés',
      actions: [ACTION_APERCU, ACTION_PHASAGE],
      ecriture: false,
      generation: false,
      phasage: false,
    },
    {
      cas: 'une autre action fermée (rétribution)',
      actions: ['retribution'],
      ecriture: false,
      generation: true,
      phasage: true,
    },
  ])('$cas', ({ actions, ecriture, generation, phasage }) => {
    expect(drapeauxEcriture(avecIncoherence(actions))).toEqual({
      peutEcrire: true,
      verificationEnCours: false,
      synchroOuverte: true,
      ecritureOuverte: ecriture,
      generationOuverte: generation,
      phasageOuvert: phasage,
    });
  });
});
