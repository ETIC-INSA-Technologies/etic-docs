/**
 * `ContexteAnalyse` — le contexte de l'étude, un seul et commun à tous (PHA-05) : le champ se
 * pré-remplit de celui de l'étude, et ce qui est envoyé le remplace.
 */

import { LoadingButton, TextArea } from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { describe, expect, it, vi } from 'vitest';

import { ContexteAnalyse } from './ContexteAnalyse.tsx';

function relancer(rendu: ReturnType<typeof createRenderer>) {
  return rendu.find(
    LoadingButton,
    (noeud: { text: string | null }) =>
      noeud.text === 'Relancer l’analyse avec ce contexte',
  );
}

describe('contexte de l’étude (PHA-05)', () => {
  it('se pré-remplit du contexte de l’étude, et envoie le texte modifié', async () => {
    const onCompleter = vi.fn();
    const rendu = createRenderer('crm.record.sidebar');
    rendu.render(
      <ContexteAnalyse
        contexteEtude="La phase 2 est offerte."
        actionEnCours={null}
        principale
        placeholder=""
        onCompleter={onCompleter}
      />,
    );

    const champ = () => rendu.find(TextArea, { name: 'contexte-phasage' });
    expect(champ().props.value).toBe('La phase 2 est offerte.');

    // `trigger` passe son argument au gestionnaire, mais le SDK le type comme le gestionnaire
    // lui-même : la valeur saisie doit être forcée.
    champ().trigger(
      'onInput',
      'La phase 2 est offerte. Jeanne fait 5 JEH.  ' as never,
    );
    await rendu.waitFor(() =>
      expect(
        rendu.find(TextArea, { name: 'contexte-phasage' }).props.value,
      ).toBe('La phase 2 est offerte. Jeanne fait 5 JEH.  '),
    );
    relancer(rendu).trigger('onClick');

    expect(onCompleter).toHaveBeenCalledWith(
      'La phase 2 est offerte. Jeanne fait 5 JEH.',
    );
  });

  it('sans contexte, le champ est vide et la relance attend un texte', () => {
    const rendu = createRenderer('crm.record.sidebar');
    rendu.render(
      <ContexteAnalyse
        contexteEtude={null}
        actionEnCours={null}
        principale
        placeholder=""
        onCompleter={vi.fn()}
      />,
    );

    expect(rendu.find(TextArea, { name: 'contexte-phasage' }).props.value).toBe(
      '',
    );
    expect(relancer(rendu).props.disabled).toBe(true);
  });
});
