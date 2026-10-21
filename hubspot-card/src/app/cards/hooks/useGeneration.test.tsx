/**
 * `useGeneration` — la correction de la fenêtre de génération (GEN-17).
 *
 * Décision du 2026-10-21 : une correction dont la répartition omet un intervenant ajouté dans
 * HubSpot pendant que la fenêtre était ouverte est refusée sans rien écrire
 * (`correction_incoherente`). La fenêtre relance alors l'aperçu, qui sert le nouvel intervenant à
 * l'éditeur, et garde le refus affiché.
 */

import { Text } from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { describe, expect, it, vi } from 'vitest';

import { corrigerAvantGeneration, simulerGeneration } from '../api/client.ts';
import {
  CODE_CONFLICT,
  RAISON_CORRECTION_INCOHERENTE,
  RAISON_ETUDE_INCOHERENTE,
  type ApercuGeneration,
} from '../api/types.ts';
import { erreurApi } from '../test-utils/fabriques.ts';
import { useGeneration, type EtatGeneration } from './useGeneration.ts';

vi.mock('../api/client.ts', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api/client.ts')>()),
  simulerGeneration: vi.fn(),
  corrigerAvantGeneration: vi.fn(),
}));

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

function apercu(intervenants: string[]): ApercuGeneration {
  return {
    etude_id: 42,
    cible: {
      type_document_id: 3,
      hubspot_contact_id: null,
      livrable_id: null,
      document_parent_id: null,
    },
    type_document_id: 3,
    type_code: 'PC',
    type_code_affiche: 'PC',
    type_libelle: 'Proposition commerciale',
    famille: 'commercial',
    famille_libelle: 'Commercial',
    nom_fichier: '0421_PC',
    demandes: [{ sorte: 'phases', phases: [PHASE], intervenants }],
    generation_possible: true,
    donnees_manquantes: [],
    incoherences_ouvertes: [],
    regeneration: null,
    sources_indisponibles: [],
  };
}

/** Rend le hook dans un composant minimal, et en expose le dernier état. */
function rendreHook(): { etat: () => EtatGeneration } {
  let dernier: EtatGeneration | null = null;
  function Harnais() {
    dernier = useGeneration('DEAL-1', {
      hubspotContactId: null,
      documentParentId: null,
      onContexte: () => undefined,
    });
    return <Text>harnais</Text>;
  }
  createRenderer('crm.record.sidebar').render(<Harnais />);
  return {
    etat: () => {
      if (dernier === null) throw new Error('hook non rendu');
      return dernier;
    },
  };
}

describe('correction de la fenêtre de génération (GEN-17)', () => {
  it('relance l’aperçu sur un intervenant ajouté dans HubSpot, refus gardé', async () => {
    vi.mocked(simulerGeneration)
      .mockResolvedValueOnce(apercu(['101']))
      .mockResolvedValueOnce(apercu(['101', '102']));
    const refus = erreurApi(CODE_CONFLICT, {
      statut: 409,
      message: 'Les intervenants de la transaction HubSpot ont changé.',
      details: {
        raison: RAISON_CORRECTION_INCOHERENTE,
        ecarts: ['repartition_a_saisir'],
      },
    });
    vi.mocked(corrigerAvantGeneration).mockRejectedValue(refus);
    const { etat } = rendreHook();

    etat().choisirType(3);
    await vi.waitFor(() => expect(etat().apercu).not.toBeNull());
    const enregistree = await etat().corriger({ phases: [] });

    expect(enregistree).toBe(false);
    expect(simulerGeneration).toHaveBeenCalledTimes(2);
    await vi.waitFor(() => {
      const phases = etat().apercu?.demandes[0];
      expect(phases?.sorte === 'phases' && phases.intervenants).toEqual([
        '101',
        '102',
      ]);
    });
    expect(etat().erreur).toBe(refus);
  });

  it('garde l’aperçu sur un autre refus de la correction', async () => {
    vi.mocked(simulerGeneration).mockResolvedValue(apercu(['101']));
    vi.mocked(corrigerAvantGeneration).mockRejectedValue(
      erreurApi('validation_error', { statut: 422 }),
    );
    const { etat } = rendreHook();

    etat().choisirType(3);
    await vi.waitFor(() => expect(etat().apercu).not.toBeNull());
    await etat().corriger({ phases: [] });

    expect(simulerGeneration).toHaveBeenCalledTimes(1);
  });

  it('garde l’aperçu sur une étude devenue incohérente, refus affiché', async () => {
    const servi = apercu(['101']);
    vi.mocked(simulerGeneration).mockResolvedValue(servi);
    const refus = erreurApi(CODE_CONFLICT, {
      statut: 409,
      details: { raison: RAISON_ETUDE_INCOHERENTE },
    });
    vi.mocked(corrigerAvantGeneration).mockRejectedValue(refus);
    const { etat } = rendreHook();

    etat().choisirType(3);
    await vi.waitFor(() => expect(etat().apercu).not.toBeNull());
    const enregistree = await etat().corriger({ phases: [] });

    expect(enregistree).toBe(false);
    expect(simulerGeneration).toHaveBeenCalledTimes(1);
    await vi.waitFor(() => expect(etat().erreur).toBe(refus));
    expect(etat().apercu).toEqual(servi);
  });
});
