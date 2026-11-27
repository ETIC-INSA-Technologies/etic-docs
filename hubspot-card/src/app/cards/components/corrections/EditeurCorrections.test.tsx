/**
 * `EditeurCorrections` — chaque phase, livrable ou élément est un bloc replié dont le titre résume
 * la saisie ; un bloc ajouté, ou un livrable ou élément à corriger, s'ouvre de lui-même ; une
 * phase servie reste repliée.
 */

import {
  Accordion,
  Button,
  LoadingButton,
  MultiSelect,
  NumberInput,
  Select,
  StepperInput,
  Text,
} from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { describe, expect, it, vi } from 'vitest';

import { EditeurCorrections } from './EditeurCorrections.tsx';

const PHASE = {
  numero: 1,
  titre: 'Réalisation',
  description: null,
  offerte: true,
  optionnelle: false,
  nb_jeh: 30,
  semaine_debut: 1,
  semaine_fin: 6,
  intervenants: [{ hubspot_contact_id: '101', nb_jeh: 30 }],
};

const LIVRABLE = {
  nom: 'Application',
  format: 'Code source',
  fonctionnalites: null,
  utilisation: null,
  ressources: null,
  phase: 1,
};

function rendre(
  prixJeh: { defaut: number | null; phases: number[] } | null = null,
  onEnregistrer = vi.fn(),
) {
  const rendu = createRenderer('crm.record.sidebar');
  rendu.render(
    <EditeurCorrections
      phases={[{ ...PHASE, prix_jeh: 450 }]}
      prixJeh={prixJeh}
      livrables={[LIVRABLE, { ...LIVRABLE, nom: '', phase: null }]}
      elementsClient={[]}
      optionsPhases={[]}
      intervenants={['101']}
      nomsIntervenants={new Map()}
      repartitionStricte
      avertissement="Rien n’est écrit."
      libelleEnregistrer="Corriger l’aperçu"
      enregistrement={false}
      occupe={false}
      onEnregistrer={onEnregistrer}
      onAnnuler={vi.fn()}
    />,
  );
  return rendu;
}

function titres(rendu: ReturnType<typeof rendre>) {
  return rendu.findAll(Accordion).map((bloc) => ({
    titre: bloc.props.title,
    ouvert: bloc.props.defaultOpen,
  }));
}

describe('blocs repliables de l’éditeur de corrections', () => {
  it('résume chaque bloc et n’ouvre que celui à corriger', () => {
    expect(titres(rendre())).toEqual([
      {
        titre: 'Phase 1 · Réalisation · 30 JEH · sem. 1 à 6 · Offerte',
        ouvert: false,
      },
      { titre: 'L1 · Application · Code source · phase 1', ouvert: false },
      { titre: 'L2 · sans nom · Code source · à corriger', ouvert: true },
    ]);
  });

  it('rattache un élément aux phases choisies dans le menu', async () => {
    const rendu = rendre();
    rendu
      .find(Button, (noeud) => noeud.text === 'Ajouter un élément')
      .trigger('onClick');
    await rendu.waitFor(() => rendu.find(MultiSelect, { label: 'Phases' }));
    const menu = rendu.find(MultiSelect, { label: 'Phases' });
    expect(menu.props.options).toEqual([
      { label: '1. Réalisation', value: '1' },
    ]);
    menu.trigger('onChange', ['1'] as never);
    await rendu.waitFor(() =>
      expect(titres(rendu).at(-1)?.titre).toBe(
        'Élément 1 · sans nom · phase 1 · à corriger',
      ),
    );
  });

  it('ne propose le prix du JEH que s’il se corrige (aperçu d’une analyse)', () => {
    expect(
      rendre().maybeFind(NumberInput, { label: 'Prix du JEH (€)' }),
    ).toBeNull();

    const champ = rendre({ defaut: 450, phases: [1] }).find(NumberInput, {
      label: 'Prix du JEH (€)',
    });
    // La phase reçoit le prix par défaut : le champ part vide, le défaut en indication.
    expect(champ.props.value).toBeUndefined();
    expect(champ.props.placeholder).toBe('Par défaut : 450 €');
  });

  it('omet le prix inchangé : la phase garde le sien', () => {
    const onEnregistrer = vi.fn();
    const rendu = rendre({ defaut: 450, phases: [1] }, onEnregistrer);
    rendu.find(LoadingButton).trigger('onClick');
    expect('prix_jeh' in onEnregistrer.mock.calls[0][0].phases[0]).toBe(false);
  });

  it('envoie le prix saisi, et le champ vidé sous `null` (le prix par défaut)', async () => {
    const onEnregistrer = vi.fn();
    const rendu = rendre({ defaut: 450, phases: [] }, onEnregistrer);
    const prix = () => rendu.find(NumberInput, { label: 'Prix du JEH (€)' });
    expect(prix().props.value).toBe(450);

    prix().trigger('onChange', 480.555 as never);
    await rendu.waitFor(() => expect(prix().props.value).toBe(480.56));
    rendu.find(LoadingButton).trigger('onClick');
    expect(onEnregistrer.mock.calls[0][0].phases[0].prix_jeh).toBe(480.56);

    prix().trigger('onChange', undefined as never);
    await rendu.waitFor(() => expect(prix().props.value).toBeUndefined());
    rendu.find(LoadingButton).trigger('onClick');
    expect(onEnregistrer.mock.calls[1][0].phases[0].prix_jeh).toBeNull();
  });

  it('propose de passer en « Offerte » une phase mise à 0 JEH (GEN-16)', async () => {
    const rendu = rendre();
    const conseil = () => rendu.maybeFind(Text, { testId: 'phase-1-gratuite' });
    // Offerte, la phase à 0 JEH ne dit rien ; facturée, elle propose de l'être.
    rendu
      .find(Select, { label: 'Statut' })
      .trigger('onChange', 'facturee' as never);
    rendu.find(StepperInput, { label: 'JEH' }).trigger('onChange', 0 as never);
    await rendu.waitFor(() => expect(conseil()).not.toBeNull());
    rendu
      .find(Select, { label: 'Statut' })
      .trigger('onChange', 'offerte' as never);
    await rendu.waitFor(() => expect(conseil()).toBeNull());
  });

  it('signale et ouvre un livrable rattaché à aucune phase (GEN-16)', () => {
    const rendu = createRenderer('crm.record.sidebar');
    rendu.render(
      <EditeurCorrections
        phases={[{ ...PHASE, prix_jeh: 450 }]}
        livrables={[{ ...LIVRABLE, phase: null }]}
        optionsPhases={[]}
        intervenants={['101']}
        nomsIntervenants={new Map()}
        repartitionStricte
        avertissement="Rien n’est écrit."
        libelleEnregistrer="Corriger l’aperçu"
        enregistrement={false}
        occupe={false}
        onEnregistrer={vi.fn()}
        onAnnuler={vi.fn()}
      />,
    );

    expect(titres(rendu).at(-1)).toEqual({
      titre: 'L1 · Application · Code source · à corriger',
      ouvert: true,
    });
    const menu = rendu.find(Select, { label: 'Phase' });
    expect(menu.props.error).toBe(true);
    expect(menu.props.validationMessage).toBe(
      'Rattachez-le à la phase qui le produit.',
    );
  });

  it('rattache un élément à toutes les phases d’un clic', async () => {
    const rendu = rendre();
    rendu
      .find(Button, (noeud) => noeud.text === 'Ajouter un élément')
      .trigger('onClick');
    await rendu.waitFor(() =>
      rendu.find(Button, (noeud) => noeud.text === 'Toutes les phases'),
    );
    rendu
      .find(Button, (noeud) => noeud.text === 'Toutes les phases')
      .trigger('onClick');

    await rendu.waitFor(() =>
      expect(titres(rendu).at(-1)?.titre).toBe(
        'Élément 1 · sans nom · phase 1 · à corriger',
      ),
    );
    expect(
      rendu.find(Button, (noeud) => noeud.text === 'Toutes les phases').props
        .disabled,
    ).toBe(true);
  });

  it('laisse repliée une phase servie, même à corriger', () => {
    const rendu = createRenderer('crm.record.sidebar');
    rendu.render(
      <EditeurCorrections
        phases={[{ ...PHASE, titre: '', prix_jeh: 450 }]}
        livrables={[]}
        optionsPhases={[]}
        intervenants={['101']}
        nomsIntervenants={new Map()}
        repartitionStricte
        avertissement="Rien n’est écrit."
        libelleEnregistrer="Corriger l’aperçu"
        enregistrement={false}
        occupe={false}
        onEnregistrer={vi.fn()}
        onAnnuler={vi.fn()}
      />,
    );

    expect(titres(rendu)[0]).toEqual({
      titre:
        'Phase 1 · sans titre · 30 JEH · sem. 1 à 6 · Offerte · à corriger',
      ouvert: false,
    });
  });

  it('ouvre l’élément ajouté', async () => {
    const rendu = rendre();
    rendu
      .find(Button, (noeud) => noeud.text === 'Ajouter un élément')
      .trigger('onClick');
    await rendu.waitFor(() =>
      expect(titres(rendu).at(-1)).toEqual({
        titre: 'Élément 1 · sans nom · à corriger',
        ouvert: true,
      }),
    );
  });
});
