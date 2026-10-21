/**
 * `Correction` — l'éditeur de la fenêtre de génération (GEN-17) garde la saisie quand l'aperçu
 * relancé apporte un intervenant ajouté dans HubSpot : il l'ajoute à la répartition de chaque
 * phase et dit d'y saisir sa part, sans rien remettre à zéro.
 */

import { Button, Input, StepperInput, Text } from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import type { DemandePhases } from '../../api/types.ts';
import type { EtatGeneration } from '../../hooks/useGeneration.ts';
import { Correction } from './Correction.tsx';

const PHASE = {
  numero: 1,
  titre: 'Réalisation',
  description: null,
  offerte: false,
  optionnelle: false,
  nb_jeh: 30,
  semaine_debut: 1,
  semaine_fin: 6,
  intervenants: [{ hubspot_contact_id: '101', nb_jeh: 30 }],
};

const NOMS = new Map([
  ['101', 'Jeanne Martin'],
  ['102', 'Paul Durand'],
]);

const AJOUTER = 'Paul rejoint la transaction';
const MESSAGE =
  'Un intervenant a été ajouté à la transaction : saisissez sa part des JEH.';

function generation(): EtatGeneration {
  return {
    incoherencesCreees: null,
    actionEnCours: null,
    corriger: vi.fn(() => Promise.resolve(false)),
  } as unknown as EtatGeneration;
}

/** L'aperçu servi, puis celui que relance un refus : Paul (102) y est intervenant. */
function Harnais() {
  const [intervenants, setIntervenants] = useState(['101']);
  const phases: DemandePhases = {
    sorte: 'phases',
    phases: [PHASE],
    intervenants,
  };
  return (
    <>
      <Button
        onClick={() => {
          setIntervenants(['101', '102']);
        }}
      >
        {AJOUTER}
      </Button>
      <Correction
        phases={phases}
        livrables={null}
        elementsClient={null}
        generation={generation()}
        nomsIntervenants={NOMS}
        occupe={false}
      />
    </>
  );
}

function avecTexte(texte: string) {
  return (noeud: { text: string | null }) => noeud.text === texte;
}

describe('correction de la fenêtre de génération (GEN-17)', () => {
  it('garde la saisie et ajoute l’intervenant servi par l’aperçu relancé', async () => {
    const rendu = createRenderer('crm.record.sidebar');
    rendu.render(<Harnais />);

    rendu.find(Button, avecTexte('Corriger les phases')).trigger('onClick');
    await rendu.waitFor(() => rendu.find(Input, { name: 'phase-1-titre' }));
    expect(
      rendu.maybeFind(StepperInput, { name: 'phase-1-jeh-102' }),
    ).toBeNull();
    expect(rendu.maybeFind(Text, avecTexte(MESSAGE))).toBeNull();
    // `trigger` passe son argument au gestionnaire, mais le SDK le type comme le gestionnaire
    // lui-même : la valeur saisie doit être forcée.
    rendu
      .find(Input, { name: 'phase-1-titre' })
      .trigger('onInput', 'Réalisation revue' as never);
    await rendu.waitFor(() =>
      expect(rendu.find(Input, { name: 'phase-1-titre' }).props.value).toBe(
        'Réalisation revue',
      ),
    );

    rendu.find(Button, avecTexte(AJOUTER)).trigger('onClick');

    await rendu.waitFor(() =>
      rendu.find(StepperInput, { name: 'phase-1-jeh-102' }),
    );
    expect(rendu.find(Input, { name: 'phase-1-titre' }).props.value).toBe(
      'Réalisation revue',
    );
    expect(
      rendu.find(StepperInput, { name: 'phase-1-jeh-101' }).props.value,
    ).toBe(30);
    expect(
      rendu.find(StepperInput, { name: 'phase-1-jeh-102' }).props.value,
    ).toBe(0);
    rendu.find(Text, avecTexte(MESSAGE));
  });
});
