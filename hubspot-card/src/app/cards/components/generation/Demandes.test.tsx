/**
 * `Demandes` — la synthèse d'une convention cadre (GEN-20) : les consignes du serveur, un champ par
 * objectif qu'on ajoute ou retire, et « Enregistrer » qui n'envoie qu'une saisie complète.
 */

import {
  Button,
  Input,
  LoadingButton,
  StatusTag,
  Text,
  TextArea,
} from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { describe, expect, it, vi } from 'vitest';

import type { ApercuGeneration, DemandeSyntheseCc } from '../../api/types.ts';
import type { EtatGeneration } from '../../hooks/useGeneration.ts';
import { Demandes } from './Demandes.tsx';

const CONSIGNES = [
  'Reste assez général pour laisser la possibilité de réaliser plusieurs missions répondant au besoin énoncé ici.',
  'Ne détaille pas le BC, décris uniquement l’objectif de la CC.',
];

function generation(demande: DemandeSyntheseCc): EtatGeneration {
  return {
    apercu: { demandes: [demande] } as unknown as ApercuGeneration,
    actionEnCours: null,
    enregistrerSyntheseCc: vi.fn(),
  } as unknown as EtatGeneration;
}

function avecTexte(texte: string) {
  return (noeud: { text: string | null }) => noeud.text === texte;
}

function saisir(
  rendu: ReturnType<typeof createRenderer>,
  composant: typeof Input | typeof TextArea,
  name: string,
  valeur: string,
) {
  // `trigger` passe son argument au gestionnaire, mais le SDK le type comme le gestionnaire
  // lui-même : la valeur saisie doit être forcée.
  rendu.find(composant, { name }).trigger('onInput', valeur as never);
}

describe('synthèse d’une convention cadre (GEN-20)', () => {
  it('affiche les consignes et n’enregistre qu’une saisie complète, un objectif par champ', async () => {
    const etat = generation({
      sorte: 'synthese_cc',
      description: null,
      objectifs: [],
      enregistre: false,
      consignes: CONSIGNES,
    });
    const rendu = createRenderer('crm.record.sidebar');
    rendu.render(
      <Demandes
        generation={etat}
        nomsIntervenants={new Map()}
        occupe={false}
      />,
    );

    for (const consigne of CONSIGNES) {
      rendu.find(Text, avecTexte(consigne));
    }
    const enregistrer = () =>
      rendu.find(LoadingButton, avecTexte('Enregistrer'));
    expect(enregistrer().props.disabled).toBe(true);

    saisir(
      rendu,
      TextArea,
      'synthese-cc-description',
      ' Moderniser les outils ',
    );
    saisir(rendu, Input, 'synthese-cc-objectif-0', 'Auditer');
    rendu.find(Button, avecTexte('Ajouter un objectif')).trigger('onClick');
    await rendu.waitFor(() =>
      rendu.find(Input, { name: 'synthese-cc-objectif-1' }),
    );
    // Un objectif vide bloque l'enregistrement.
    expect(enregistrer().props.disabled).toBe(true);
    saisir(rendu, Input, 'synthese-cc-objectif-1', ' Prototyper ');
    await rendu.waitFor(() => expect(enregistrer().props.disabled).toBe(false));

    enregistrer().trigger('onClick');

    expect(etat.enregistrerSyntheseCc).toHaveBeenCalledWith({
      description: 'Moderniser les outils',
      objectifs: ['Auditer', 'Prototyper'],
    });
  });

  it('se pré-remplit de la synthèse enregistrée, et retire un objectif', async () => {
    const etat = generation({
      sorte: 'synthese_cc',
      description: 'Moderniser les outils',
      objectifs: ['Auditer', 'Prototyper'],
      enregistre: true,
      consignes: CONSIGNES,
    });
    const rendu = createRenderer('crm.record.sidebar');
    rendu.render(
      <Demandes
        generation={etat}
        nomsIntervenants={new Map()}
        occupe={false}
      />,
    );

    expect(
      rendu.find(Input, { name: 'synthese-cc-objectif-1' }).props.value,
    ).toBe('Prototyper');
    rendu.find(StatusTag, avecTexte('Enregistré'));

    rendu.findAll(Button, avecTexte('Retirer'))[0].trigger('onClick');
    await rendu.waitFor(() =>
      expect(
        rendu.maybeFind(Input, { name: 'synthese-cc-objectif-0' }),
      ).toBeNull(),
    );
    expect(
      rendu.find(Input, { name: 'synthese-cc-objectif-1' }).props.label,
    ).toBe('Objectif 1');
    rendu.find(LoadingButton, avecTexte('Enregistrer')).trigger('onClick');
    expect(etat.enregistrerSyntheseCc).toHaveBeenCalledWith({
      description: 'Moderniser les outils',
      objectifs: ['Prototyper'],
    });
  });
});
