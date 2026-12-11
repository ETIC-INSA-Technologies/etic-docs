/**
 * `useGeneration` — la correction de la fenêtre de génération (GEN-17), et l'accord de générer
 * sans la photo ETIC Members d'un contact ETIC (GEN-19).
 *
 * Décision du 2026-10-21 : une correction dont la répartition omet un intervenant ajouté dans
 * HubSpot pendant que la fenêtre était ouverte est refusée sans rien écrire
 * (`correction_incoherente`). La fenêtre relance alors l'aperçu, qui sert le nouvel intervenant à
 * l'éditeur, et garde le refus affiché.
 */

import { Text } from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { describe, expect, it, vi } from 'vitest';

import {
  corrigerAvantGeneration,
  genererDocument,
  simulerGeneration,
} from '../api/client.ts';
import {
  CODE_CONFLICT,
  CODE_VALIDATION_ERROR,
  RAISON_CORRECTION_INCOHERENTE,
  RAISON_ETUDE_INCOHERENTE,
  TYPE_CONFIRMATION_REQUISE,
  type ApercuGeneration,
  type DemandeSansPhoto,
} from '../api/types.ts';
import {
  apercuGeneration,
  contexteCarte,
  erreurApi,
} from '../test-utils/fabriques.ts';
import { useGeneration, type EtatGeneration } from './useGeneration.ts';

vi.mock('../api/client.ts', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api/client.ts')>()),
  simulerGeneration: vi.fn(),
  corrigerAvantGeneration: vi.fn(),
  genererDocument: vi.fn(),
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
  return apercuGeneration({
    cible: {
      type_document_id: 3,
      hubspot_contact_id: null,
      livrable_id: null,
      signataire_contact_id: null,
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
  });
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
  ],
};

function apercuSansPhoto(): ApercuGeneration {
  return apercuGeneration({ demandes: [SANS_PHOTO] });
}

describe('génération sans photo ETIC Members (GEN-19)', () => {
  it('ne génère qu’après l’accord, et n’envoie sans_photo qu’avec lui', async () => {
    vi.mocked(simulerGeneration)
      .mockReset()
      .mockResolvedValue(apercuSansPhoto());
    vi.mocked(genererDocument).mockReset().mockResolvedValue(contexteCarte());
    const { etat } = rendreHook();

    etat().choisirType(5);
    await vi.waitFor(() => expect(etat().apercu).not.toBeNull());
    expect(etat().generable).toBe(false);

    etat().accepterSansPhoto(true);
    await vi.waitFor(() => expect(etat().generable).toBe(true));
    expect(await etat().generer()).toBe(true);

    expect(genererDocument).toHaveBeenCalledWith(
      'DEAL-1',
      apercuSansPhoto().cible,
      { confirmation: false, sansPhoto: true, forcer: false },
    );
  });

  it('oublie l’accord quand l’aperçu change', async () => {
    vi.mocked(simulerGeneration)
      .mockReset()
      .mockResolvedValue(apercuSansPhoto());
    const { etat } = rendreHook();

    etat().choisirType(5);
    await vi.waitFor(() => expect(etat().apercu).not.toBeNull());
    etat().accepterSansPhoto(true);
    await vi.waitFor(() => expect(etat().sansPhotoAccepte).toBe(true));

    etat().resimuler();
    await vi.waitFor(() => expect(etat().sansPhotoAccepte).toBe(false));
    expect(etat().generable).toBe(false);
  });

  it('n’envoie pas sans_photo quand l’aperçu ne le demande pas', async () => {
    vi.mocked(simulerGeneration)
      .mockReset()
      .mockResolvedValue(apercuGeneration());
    vi.mocked(genererDocument).mockReset().mockResolvedValue(contexteCarte());
    const { etat } = rendreHook();

    etat().choisirType(5);
    await vi.waitFor(() => expect(etat().generable).toBe(true));
    etat().accepterSansPhoto(true);
    await vi.waitFor(() => expect(etat().sansPhotoAccepte).toBe(true));
    await etat().generer();

    expect(genererDocument).toHaveBeenCalledWith(
      'DEAL-1',
      apercuGeneration().cible,
      { confirmation: false, sansPhoto: false, forcer: false },
    );
  });

  it('revérifie l’aperçu sur un refus de sans_photo, refus gardé', async () => {
    vi.mocked(simulerGeneration)
      .mockReset()
      .mockResolvedValueOnce(apercuGeneration())
      .mockResolvedValueOnce(apercuSansPhoto());
    const refus = erreurApi(CODE_VALIDATION_ERROR, {
      statut: 422,
      message: 'Une photo de contact ETIC manque.',
      details: {
        errors: [
          {
            loc: ['body', 'sans_photo'],
            type: TYPE_CONFIRMATION_REQUISE,
            msg: 'Une photo de contact ETIC manque.',
          },
        ],
        photos: SANS_PHOTO.photos,
      },
    });
    vi.mocked(genererDocument).mockReset().mockRejectedValue(refus);
    const { etat } = rendreHook();

    etat().choisirType(5);
    await vi.waitFor(() => expect(etat().generable).toBe(true));
    expect(await etat().generer()).toBe(false);

    expect(simulerGeneration).toHaveBeenCalledTimes(2);
    await vi.waitFor(() =>
      expect(etat().apercu?.demandes).toEqual([SANS_PHOTO]),
    );
    expect(etat().erreur).toBe(refus);
    expect(etat().generable).toBe(false);
  });
});

describe('génération forcée (GEN-21)', () => {
  const MANQUANTE = {
    cle: 'client_nom',
    libelle: 'Nom du client',
    message: 'Renseignez le nom du contact « Client.e » dans HubSpot.',
    origine: 'hubspot',
    origine_libelle: 'HubSpot',
    source: 'client.nom',
    destination: null,
  };

  it('ne propose de forcer que si le serveur le dit, et envoie forcer', async () => {
    vi.mocked(simulerGeneration)
      .mockReset()
      .mockResolvedValue(
        apercuGeneration({
          generation_possible: false,
          generation_forcable: true,
          donnees_manquantes: [MANQUANTE],
        }),
      );
    vi.mocked(genererDocument).mockReset().mockResolvedValue(contexteCarte());
    const { etat } = rendreHook();

    etat().choisirType(5);
    await vi.waitFor(() => expect(etat().forcageDisponible).toBe(true));
    expect(etat().generable).toBe(false);
    expect(await etat().generer(true)).toBe(true);

    expect(genererDocument).toHaveBeenCalledWith(
      'DEAL-1',
      apercuGeneration().cible,
      { confirmation: false, sansPhoto: false, forcer: true },
    );
  });

  it('ne propose pas de forcer un aperçu que le serveur ne dit pas forçable', async () => {
    vi.mocked(simulerGeneration)
      .mockReset()
      .mockResolvedValue(
        apercuGeneration({
          generation_possible: false,
          donnees_manquantes: [MANQUANTE],
        }),
      );
    const { etat } = rendreHook();

    etat().choisirType(5);
    await vi.waitFor(() => expect(etat().apercu).not.toBeNull());
    expect(etat().forcable).toBe(false);
    expect(etat().forcageDisponible).toBe(false);
  });
});
