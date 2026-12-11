/**
 * `Demandes` — la synthèse d'une convention cadre (GEN-20) : les consignes du serveur, un champ par
 * objectif qu'on ajoute ou retire, et « Enregistrer » qui n'envoie qu'une saisie complète ; les
 * photos ETIC Members absentes (GEN-19), et la case qui assume de générer sans elles.
 */

import {
  Alert,
  Button,
  Checkbox,
  Input,
  LoadingButton,
  Select,
  StatusTag,
  Text,
  TextArea,
  Toggle,
} from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { describe, expect, it, vi } from 'vitest';

import type {
  ApercuGeneration,
  DemandeGeneration,
  DemandeRecettes,
  DemandeSansPhoto,
  DemandeSignataire,
} from '../../api/types.ts';
import type { EtatGeneration } from '../../hooks/useGeneration.ts';
import { Demandes } from './Demandes.tsx';

const CONSIGNES = [
  'Reste assez général pour laisser la possibilité de réaliser plusieurs missions répondant au besoin énoncé ici.',
  'Ne détaille pas le BC, décris uniquement l’objectif de la CC.',
];

function generation(
  demande: DemandeGeneration,
  surcharges: Partial<EtatGeneration> = {},
): EtatGeneration {
  return {
    apercu: { demandes: [demande] } as unknown as ApercuGeneration,
    actionEnCours: null,
    enregistrerSyntheseCc: vi.fn(),
    ...surcharges,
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

const SANS_PHOTO: DemandeSansPhoto = {
  sorte: 'sans_photo',
  photos: [
    {
      cle: 'photo_president',
      libelle: 'Photo du président',
      message:
        'Alice Martin n’a pas de photo : ajoutez-la sur sa fiche ETIC Members.',
      origine: 'members',
      origine_libelle: 'ETIC Members',
      source: null,
      destination: null,
    },
    {
      cle: 'photo_chef_projet',
      libelle: 'Photo du chef de projet',
      message:
        'Bruno Petit n’a pas de photo : ajoutez-la sur sa fiche ETIC Members.',
      origine: 'members',
      origine_libelle: 'ETIC Members',
      source: null,
      destination: null,
    },
  ],
};

describe('photos ETIC Members absentes (GEN-19)', () => {
  it('liste chaque photo et ne coche l’accord que sur le clic de l’utilisateur', () => {
    const etat = generation(SANS_PHOTO, {
      sansPhotoAccepte: false,
      accepterSansPhoto: vi.fn(),
    });
    const rendu = createRenderer('crm.record.sidebar');
    rendu.render(
      <Demandes
        generation={etat}
        nomsIntervenants={new Map()}
        occupe={false}
      />,
    );

    expect(rendu.find(Alert).props.variant).toBe('warning');
    for (const photo of SANS_PHOTO.photos) {
      rendu.find(Text, avecTexte(photo.message));
    }
    const accord = rendu.find(Checkbox, { name: 'generation-sans-photo' });
    expect(accord.props.checked).toBe(false);

    accord.trigger('onChange', true as never);

    expect(etat.accepterSansPhoto).toHaveBeenCalledWith(true);
  });

  it('montre l’accord donné, en lecture seule pendant une écriture', () => {
    const etat = generation(SANS_PHOTO, {
      sansPhotoAccepte: true,
      accepterSansPhoto: vi.fn(),
    });
    const rendu = createRenderer('crm.record.sidebar');
    rendu.render(
      <Demandes generation={etat} nomsIntervenants={new Map()} occupe />,
    );

    const accord = rendu.find(Checkbox, { name: 'generation-sans-photo' });
    expect(accord.props.checked).toBe(true);
    expect(accord.props.readOnly).toBe(true);
  });
});

describe('plusieurs contacts « Signataire »', () => {
  const SIGNATAIRE: DemandeSignataire = {
    sorte: 'signataire',
    signataire_contact_id: null,
    options: [
      {
        hubspot_contact_id: '11',
        nom_complet: 'Alice MARTIN',
        email: 'alice@client.fr',
      },
      { hubspot_contact_id: '12', nom_complet: null, email: null },
    ],
  };

  it('fait choisir sans présélection, et relance la simulation sur le choix', () => {
    const etat = generation(SIGNATAIRE, { choisirSignataire: vi.fn() });
    const rendu = createRenderer('crm.record.sidebar');
    rendu.render(
      <Demandes
        generation={etat}
        nomsIntervenants={new Map()}
        occupe={false}
      />,
    );

    const liste = rendu.find(Select, { name: 'signataire' });
    expect(liste.props.value).toBeUndefined();
    expect(liste.props.options).toEqual([
      { label: 'Alice MARTIN (alice@client.fr)', value: '11' },
      { label: 'Contact 12', value: '12' },
    ]);

    liste.trigger('onChange', '12' as never);

    expect(etat.choisirSignataire).toHaveBeenCalledWith('12');
  });

  it('montre le choix fait, en lecture seule pendant une écriture', () => {
    const etat = generation(
      { ...SIGNATAIRE, signataire_contact_id: '11' },
      { choisirSignataire: vi.fn() },
    );
    const rendu = createRenderer('crm.record.sidebar');
    rendu.render(
      <Demandes generation={etat} nomsIntervenants={new Map()} occupe />,
    );

    const liste = rendu.find(Select, { name: 'signataire' });
    expect(liste.props.value).toBe('11');
    expect(liste.props.readOnly).toBe(true);
  });
});

describe('lignes de recette de l’échéancier (GEN-13)', () => {
  const RECETTES: DemandeRecettes = {
    sorte: 'recettes',
    recettes: true,
    enregistre: false,
  };

  it('montre le choix du serveur et enregistre la bascule', () => {
    const etat = generation(RECETTES, { enregistrerRecettes: vi.fn() });
    const rendu = createRenderer('crm.record.sidebar');
    rendu.render(
      <Demandes
        generation={etat}
        nomsIntervenants={new Map()}
        occupe={false}
      />,
    );

    const interrupteur = rendu.find(Toggle, { name: 'recettes-echeancier' });
    expect(interrupteur.props.checked).toBe(true);
    expect(interrupteur.props.readOnly).toBe(false);

    interrupteur.trigger('onChange', false as never);

    expect(etat.enregistrerRecettes).toHaveBeenCalledWith(false);
  });

  it('reste en lecture seule pendant une écriture', () => {
    const etat = generation(
      { ...RECETTES, recettes: false, enregistre: true },
      { enregistrerRecettes: vi.fn() },
    );
    const rendu = createRenderer('crm.record.sidebar');
    rendu.render(
      <Demandes generation={etat} nomsIntervenants={new Map()} occupe />,
    );

    const interrupteur = rendu.find(Toggle, { name: 'recettes-echeancier' });
    expect(interrupteur.props.checked).toBe(false);
    expect(interrupteur.props.readOnly).toBe(true);
  });
});
