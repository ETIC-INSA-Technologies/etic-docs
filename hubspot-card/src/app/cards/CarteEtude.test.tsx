import {
  Accordion,
  Alert,
  Button,
  Dropdown,
  ErrorState,
  Heading,
  Link,
  LoadingButton,
  Modal,
  NumberInput,
  Select,
  StatusTag,
  Tab,
  Tabs,
  Tag,
  Text,
  TextArea,
  Toggle,
  Tooltip,
} from '@hubspot/ui-extensions';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import {
  agirSignature,
  apercevoirSignature,
  chargerCanalSlack,
  chargerContenu,
  chargerContexte,
  chargerContexteEnBase,
  chargerDossierDrive,
  chargerPhasage,
  confirmerRetribution,
  corriger,
  corrigerContenu,
  creerCanalSlack,
  creerEtude,
  demanderLienDepot,
  exporterPdf,
  fixerAcompte,
  fixerFrais,
  fixerTypeClient,
  lireAcompteClient,
  lireFrais,
  lireRetribution,
  rattacherLivrable,
  resynchroniser,
  simulerGeneration,
  supprimerDocument,
} from './api/client.ts';
import {
  ACTION_APERCU,
  ACTION_PHASAGE,
  CODE_CONFLICT,
  CODE_EXTERNAL_SERVICE_UNAVAILABLE,
  CODE_FORBIDDEN,
  ETAT_ANALYSE_APPLIQUEE,
  ETAT_ANALYSE_EN_COURS,
  ETAT_ANALYSE_INCOMPLETE,
  type ActionMet10,
  type ElementACorriger,
  type ReparationContenu,
  type AnalysePhasage,
  type AcompteClient,
  type ApercuSignature,
  type ContenuEtude,
  type ContexteCarte,
  type CorrectionsContenu,
  type DocumentCarte,
  type DonneeManquante,
  type FenetreRetribution,
  type FraisEtude,
  type IntervenantCarte,
  type SignatureDocument,
  type TypeGenerable,
} from './api/types.ts';
import { CarteEtude } from './CarteEtude.tsx';
import { LIBELLES } from './milieu/onglets/OngletTresorerie.tsx';
import {
  apercuGeneration as apercu,
  contexteCarte,
  contexteSansEtude,
  documentCarte,
  erreurApi,
  etatPhasageVide,
} from './test-utils/fabriques.ts';
import {
  appelsPour,
  avecTexte,
  rendreCarte,
  transactionDe,
  type RenduCarte,
} from './test-utils/rendu.tsx';

// Les hooks tournent pour de vrai ; seul le client réseau est simulé.
vi.mock('./api/client.ts', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./api/client.ts')>()),
  chargerCanalSlack: vi.fn(),
  creerCanalSlack: vi.fn(),
  chargerContenu: vi.fn(),
  corrigerContenu: vi.fn(),
  chargerContexte: vi.fn(),
  chargerContexteEnBase: vi.fn(),
  chargerDossierDrive: vi.fn(),
  chargerPhasage: vi.fn(),
  corriger: vi.fn(),
  creerEtude: vi.fn(),
  demanderLienDepot: vi.fn(),
  resynchroniser: vi.fn(),
  simulerGeneration: vi.fn(),
  lireRetribution: vi.fn(),
  confirmerRetribution: vi.fn(),
  lireFrais: vi.fn(),
  fixerFrais: vi.fn(),
  exporterPdf: vi.fn(),
  apercevoirSignature: vi.fn(),
  agirSignature: vi.fn(),
  supprimerDocument: vi.fn(),
  rattacherLivrable: vi.fn(),
  lireAcompteClient: vi.fn(),
  fixerAcompte: vi.fn(),
  fixerTypeClient: vi.fn(),
}));

const RM: TypeGenerable = {
  id: 5,
  code: 'RM',
  code_affiche: 'RM',
  libelle: 'Récapitulatif de mission',
  cible: 'intervenant',
};
const PC: TypeGenerable = {
  id: 3,
  code: 'PC',
  code_affiche: 'PC',
  libelle: 'Proposition commerciale',
  cible: 'etude',
};
const CE: TypeGenerable = {
  id: 4,
  code: 'CE',
  code_affiche: 'CE',
  libelle: 'Convention d’étude',
  cible: 'etude',
};

const ALICE: IntervenantCarte = {
  hubspot_contact_id: '101',
  nom: 'Alice Martin',
  validite: 'valide',
  validite_libelle: 'Valide',
  nb_jeh: 10,
  documents: [],
};

const ID_FENETRE_ALICE = 'etic-docs-generation-intervenant-101';

const TAUX_MANQUANT: DonneeManquante = {
  cle: 'taux_retribution',
  source: null,
  libelle: 'Taux de rétribution',
  origine: 'retribution',
  origine_libelle: 'Rétribution des intervenants',
  message: 'Le taux de rétribution n’est pas fixé.',
  destination: { libelle: 'Régler les taux', onglet: 'intervenants' },
};

function fenetreRetribution(taux: number, inhabituel: boolean) {
  return {
    etude_id: 42,
    taux: [
      {
        hubspot_contact_id: '101',
        taux_pourcent: taux,
        nb_jeh: 10,
        inhabituel,
      },
    ],
    seuil_usuel_min_pourcent: 50,
    seuil_usuel_max_pourcent: 60,
    message_inhabituel: 'Taux hors de l’intervalle usuel.',
  } satisfies FenetreRetribution;
}

const FRAIS: FraisEtude = {
  prix_sans_frais: 1000,
  source_prix_sans_frais: 'phasage',
  montant_transaction: 1000,
  regles_enregistrees: false,
  frais_gestion: {
    montant: null,
    pourcentage_defaut: 15,
    regle: { mode: 'pourcentage', valeur: 15, provenance: 'defaut' },
  },
  eco_participation: {
    montant: null,
    pourcentage_defaut: 3,
    regle: { mode: 'pourcentage', valeur: 3, provenance: 'defaut' },
  },
};

const ACOMPTE_CLIENT: AcompteClient = {
  acompte: {
    sorte: 'acompte',
    actif: true,
    pourcentage: 30,
    enregistre: false,
    montants: null,
    sans_montants: 'Montant total de l’étude inconnu.',
  },
  type_client: {
    sorte: 'type_client',
    type_client: 'particulier',
    enregistre: false,
  },
};

const INDISPONIBLE = erreurApi(CODE_EXTERNAL_SERVICE_UNAVAILABLE, {
  statut: 503,
  details: { service_libelle: 'Google Drive' },
});

/** Titre de l'alerte d'`INDISPONIBLE`. */
const TITRE_INDISPONIBLE = { title: 'Service externe indisponible' };

function documentsDe(
  surcharges: Partial<ContexteCarte['documents']>,
): ContexteCarte['documents'] {
  return {
    commerciaux: [],
    contractuels: [],
    tresorerie: [],
    autres: [],
    total: 1,
    tronque: false,
    ...surcharges,
  };
}

/** Analyse de phasage déposée, que le serveur n'a pas fini d'analyser (PHA-03). */
const ANALYSE_EN_COURS: AnalysePhasage = {
  id: 1,
  etude_id: 1,
  etat: ETAT_ANALYSE_EN_COURS,
  etat_libelle: 'En cours',
  fichier: 'phasage.pdf',
  lien_drive: 'https://drive.google.com/open?id=phasage',
  source: 'phasage',
  source_libelle: 'Phasage technique',
  document_id: null,
  resultat: null,
  manques: [],
  ecarts: [],
  issues: [],
  prix_jeh_defaut: null,
  erreur: null,
  contexte: null,
  repartition: null,
  duree_analyse_s: null,
  applique_le: null,
  avertissement: null,
  created_at: '2026-10-20T08:30:00Z',
  updated_at: '2026-10-20T08:30:00Z',
  apercu: null,
};

function incoherence(
  actions_fermees: ActionMet10[],
  reparation_contenu: ReparationContenu | null = null,
) {
  return {
    id: 1,
    nature_libelle: 'Transaction renommée',
    comparaison: [],
    message: 'Corrigez le nom de la transaction dans HubSpot.',
    actions_fermees,
    reparation_contenu,
    destination: null,
    resynchronisable: false,
    contacts_a_associer: [],
  };
}

/** Le bouton « Rattacher aux phases » d'une incohérence de rattachement (GEN-16). */
const rattacher = (...elements: ElementACorriger[]): ReparationContenu => ({
  libelle: 'Rattacher aux phases',
  elements,
  phases: [],
});

beforeEach(() => {
  vi.mocked(chargerPhasage).mockResolvedValue(etatPhasageVide());
  vi.mocked(chargerDossierDrive).mockResolvedValue({ lien: null });
  vi.mocked(lireAcompteClient).mockResolvedValue(ACOMPTE_CLIENT);
  // Le contexte lu en base seule ne répond pas : la carte suit le seul contexte vérifié, sauf
  // dans les tests de l'affichage progressif.
  vi.mocked(chargerContexteEnBase).mockReturnValue(
    new Promise(() => undefined),
  );
});

const rendre = () => rendreCarte(CarteEtude, 'crm.record.tab');

async function rendreEtude(rendu = rendre()) {
  await rendu.waitFor(() => rendu.findByTestId(Heading, 'titre-etude'));
  return rendu;
}

/** Une phase, un livrable, un élément client — sans synthèse, dont le bloc n'apparaît pas. */
const CONTENU: ContenuEtude = {
  synthese: { description: null, objectifs: null, limites: null },
  phases: [
    {
      numero: 1,
      titre: 'Cadrage',
      description: null,
      nb_jeh: 3,
      prix_jeh: 300,
      prix_phase: 900,
      semaine_debut: 1,
      semaine_fin: 2,
      date_debut: null,
      date_fin: null,
      intervenants: [],
      offerte: false,
      optionnelle: false,
    },
  ],
  livrables: [
    {
      nom: 'Site',
      fonctionnalites: null,
      utilisation: null,
      ressources: null,
      limites: null,
      format: null,
      phase: 1,
    },
  ],
  elements_client: [
    {
      nom: 'Charte graphique',
      fonctionnalites: null,
      utilisation: null,
      ressources: null,
      format: null,
      phases: [1],
    },
  ],
  totaux: { prix_total: 900, nb_jeh_total: 3, jeh_par_intervenant: [] },
};

/** Ce que « Corriger » pré-remplit pour `CONTENU`, livrable avec son identifiant (MET-20). */
const CORRECTIONS: CorrectionsContenu = {
  phases: [
    {
      numero: 1,
      titre: 'Cadrage',
      description: null,
      offerte: false,
      optionnelle: false,
      nb_jeh: 3,
      semaine_debut: 1,
      semaine_fin: 2,
      intervenants: [],
      prix_jeh: 300,
    },
  ],
  livrables: [
    {
      id: 'L-1',
      nom: 'Site',
      format: null,
      fonctionnalites: null,
      utilisation: null,
      ressources: null,
      limites: null,
      phase: 1,
    },
  ],
  elements_client: [],
  intervenants: [],
  prix_jeh_defaut: 350,
};

function choisirOnglet(rendu: RenduCarte, onglet: string) {
  // Le type du SDK attend le gestionnaire lui-même ; l'hôte, lui, lui passe l'identifiant.
  rendu.find(Tabs).trigger('onSelectedChange', onglet as never);
}

const onglet = (rendu: RenduCarte, tabId: string) => rendu.find(Tab, { tabId });

const alerteContexteManquant = (rendu: RenduCarte) =>
  rendu
    .findAll(Alert)
    .find((alerte) => alerte.props.title === 'Contexte manquant');

/*
 * `rendu.waitFor` attend un rendu ; un appel simulé s'attend par `vi.waitFor`, revérifié à
 * intervalle.
 */
describe('aiguillage d’états de la carte d’étude (NFR-06)', () => {
  // Indicateur d'attente et liage : communs aux deux cartes, éprouvés par
  // `components/AiguillageCarte.test.tsx` ; ici, ce qui est propre à la carte d'étude.
  it('bloque sur une erreur sans rien afficher d’autre', async () => {
    vi.mocked(chargerContexte).mockRejectedValue(
      erreurApi(CODE_FORBIDDEN, { statut: 403 }),
    );

    const rendu = rendre();
    await rendu.waitFor(() => rendu.find(ErrorState));

    expect(rendu.find(ErrorState).props.title).toBe('Accès refusé');
    expect(rendu.maybeFindByTestId(Heading, 'titre-etude')).toBeNull();
    expect(rendu.maybeFind(Tabs)).toBeNull();
    expect(appelsPour(chargerPhasage, rendu)).toBe(0);
  });

  it('offre la création de l’étude à un gestionnaire (HUB-06)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteSansEtude());
    vi.mocked(creerEtude).mockResolvedValue(contexteCarte());

    const rendu = rendre();
    await rendu.waitFor(() => rendu.findByTestId(LoadingButton, 'creer-etude'));
    expect(appelsPour(chargerPhasage, rendu)).toBe(0);

    rendu.findByTestId(LoadingButton, 'creer-etude').trigger('onClick');

    expect(creerEtude).toHaveBeenCalledWith(transactionDe(rendu));
    await rendreEtude(rendu);
  });

  it('ne propose pas la création à un compte en lecture seule, et dit pourquoi', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteSansEtude({ permissions: ['eticdocs.read'] }),
    );

    const rendu = rendre();
    await rendu.waitFor(() => rendu.findByTestId(Text, 'motif-actions'));

    expect(rendu.maybeFindByTestId(LoadingButton, 'creer-etude')).toBeNull();
    expect(rendu.maybeFind(LoadingButton)).toBeNull();
  });
});

describe('carte d’étude', () => {
  it('affiche l’étude en cinq onglets, sans lire le phasage (HUB-07)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());

    const rendu = await rendreEtude();

    expect(rendu.findAll(Tab).map((tab) => tab.props.tabId)).toEqual([
      'documents',
      'intervenants',
      'contenu',
      'phasage',
      'tresorerie',
    ]);
    expect(rendu.find(Tabs).props.selected).toBe('documents');
    rendu.findByTestId(LoadingButton, 'rafraichir-synchro');
    expect(rendu.maybeFindByTestId(Text, 'motif-actions')).toBeNull();
    // Le phasage, le contenu et les réglages en place ne sont lus qu'à l'affichage de leur
    // onglet.
    expect(chargerPhasage).not.toHaveBeenCalled();
    expect(chargerContenu).not.toHaveBeenCalled();
    expect(lireFrais).not.toHaveBeenCalled();
    expect(lireRetribution).not.toHaveBeenCalled();
    expect(alerteContexteManquant(rendu)).toBeUndefined();
  });

  it('signale le contexte manquant et mène à l’onglet Analyse', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ contexte_manquant: true }),
    );

    const rendu = await rendreEtude();

    expect(alerteContexteManquant(rendu)).toBeDefined();
    rendu.findByTestId(Button, 'importer-contexte').trigger('onClick');
    await vi.waitFor(() => expect(appelsPour(chargerPhasage, rendu)).toBe(1));
    expect(rendu.find(Tabs).props.selected).toBe('phasage');
    // L'onglet Analyse, qui importe le contexte, ne le redit pas.
    expect(alerteContexteManquant(rendu)).toBeUndefined();
  });

  it('récapitule ce qu’une génération forcée n’a pas rempli (GEN-21)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        balises_non_remplacees: [
          {
            cle: 'client_nom',
            libelle: 'Nom du client',
            message: 'Renseignez le nom du contact « Client.e » dans HubSpot.',
            origine: 'hubspot',
            origine_libelle: 'HubSpot',
            source: 'client.nom',
            destination: null,
          },
        ],
      }),
    );

    const rendu = await rendreEtude();

    const alerte = rendu
      .findAll(Alert)
      .find(
        (a) =>
          a.props.title ===
          'Document généré avec des informations non remplies',
      );
    expect(alerte).toBeDefined();
    const textes = alerte!.findAll(Text).map((t) => t.text);
    expect(textes).toContain('Nom du client');
    expect(textes).toContain('{{client_nom}}');
  });

  it('signale le contexte manquant sans bouton à qui ne peut pas écrire', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ contexte_manquant: true, permissions: [] }),
    );

    const rendu = await rendreEtude();

    expect(alerteContexteManquant(rendu)).toBeDefined();
    expect(rendu.maybeFindByTestId(Button, 'importer-contexte')).toBeNull();
  });

  it('tait le contexte manquant pendant une analyse ouverte', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ contexte_manquant: true }),
    );
    vi.mocked(chargerPhasage).mockResolvedValue({
      ...etatPhasageVide(),
      analyse: ANALYSE_EN_COURS,
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'phasage');
    await vi.waitFor(() => expect(appelsPour(chargerPhasage, rendu)).toBe(1));
    choisirOnglet(rendu, 'documents');

    await rendu.waitFor(() =>
      expect(alerteContexteManquant(rendu)).toBeUndefined(),
    );
  });

  it('ouvre le dossier Drive de l’étude depuis l’onglet Documents (INT-03)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ documents: documentsDe({}) }),
    );
    vi.mocked(chargerDossierDrive).mockResolvedValue({
      lien: 'https://drive.google.com/open?id=d-3732',
    });

    const rendu = await rendreEtude();

    await rendu.waitFor(() => rendu.findByTestId(Link, 'dossier-drive'));
    expect(rendu.findByTestId(Link, 'dossier-drive').props.href).toEqual({
      url: 'https://drive.google.com/open?id=d-3732',
      external: true,
    });
    expect(appelsPour(chargerDossierDrive, rendu)).toBe(1);
  });

  it('ne cherche le dossier Drive qu’une fois un document déposé', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ documents: documentsDe({ total: 0 }) }),
    );
    vi.mocked(resynchroniser).mockResolvedValue(
      contexteCarte({ documents: documentsDe({ total: 1 }) }),
    );
    vi.mocked(chargerDossierDrive).mockResolvedValue({
      lien: 'https://drive.google.com/open?id=d-3732',
    });
    const rendu = await rendreEtude();
    expect(appelsPour(chargerDossierDrive, rendu)).toBe(0);

    rendu.findByTestId(LoadingButton, 'rafraichir-synchro').trigger('onClick');

    await rendu.waitFor(() => rendu.findByTestId(Link, 'dossier-drive'));
    expect(appelsPour(chargerDossierDrive, rendu)).toBe(1);
  });

  it('propose « Rafraîchir la synchro » dans l’alerte qu’une synchronisation lève', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        incoherences: [
          {
            ...incoherence(['generation_document']),
            nature_libelle: 'JSON d’étude corrigé, divergent de HubSpot',
            resynchronisable: true,
          },
        ],
      }),
    );
    vi.mocked(resynchroniser).mockResolvedValue(contexteCarte());
    const rendu = await rendreEtude();

    rendu
      .findByTestId(LoadingButton, 'resynchroniser-incoherence')
      .trigger('onClick');

    await vi.waitFor(() => expect(resynchroniser).toHaveBeenCalled());
    await rendu.waitFor(() =>
      expect(
        rendu.maybeFindByTestId(LoadingButton, 'resynchroniser-incoherence'),
      ).toBeNull(),
    );
  });

  it('mène à l’onglet où l’incohérence se corrige', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        incoherences: [
          {
            ...incoherence([]),
            nature_libelle: 'Document à rattacher',
            destination: {
              libelle: 'Rattacher le document',
              onglet: 'documents',
            },
          },
        ],
      }),
    );
    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'tresorerie');

    const bouton = rendu.findByTestId(Button, 'aller-correction');
    expect(bouton.text).toBe('Rattacher le document');
    bouton.trigger('onClick');

    expect(rendu.find(Tabs).props.selected).toBe('documents');
  });

  it('ne mène pas à une correction un compte qui ne fait que lire', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        permissions: ['eticdocs.read'],
        incoherences: [
          {
            ...incoherence([]),
            destination: {
              libelle: 'Rattacher le document',
              onglet: 'documents',
            },
          },
        ],
      }),
    );
    const rendu = await rendreEtude();

    expect(rendu.maybeFindByTestId(Button, 'aller-correction')).toBeNull();
  });

  it('nomme les contacts à associer, par leur identifiant à défaut de nom', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        incoherences: [
          {
            ...incoherence(['generation_document']),
            nature_libelle:
              'Intervenant des phases non associé à la transaction',
            contacts_a_associer: [
              { hubspot_contact_id: '7', nom: 'Marie Dupont' },
              { hubspot_contact_id: '8', nom: null },
            ],
          },
        ],
      }),
    );

    const rendu = await rendreEtude();

    rendu
      .find(Alert, {
        title: 'Intervenant des phases non associé à la transaction',
      })
      .find(Text, avecTexte('À associer : Marie Dupont, Contact 8'));
  });

  it('dit des autres alertes qu’elles sont levées par la même correction', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        incoherences: [
          {
            ...incoherence(['generation_document']),
            id: 1,
            nature_libelle: 'Montant total incohérent',
          },
          {
            ...incoherence(['generation_document']),
            id: 2,
            nature_libelle:
              'Nombre de JEH et prix des phases différents de HubSpot',
          },
        ],
        corrections: [
          {
            action: 'aligner_montants',
            libelle: 'Écrire dans HubSpot',
            detail: null,
            incoherences_levees: [1, 2],
          },
        ],
      }),
    );
    const rendu = await rendreEtude();

    const contenu = rendu.find(Alert, {
      title: 'Nombre de JEH et prix des phases différents de HubSpot',
    });
    expect(contenu.maybeFind(LoadingButton)).toBeNull();
    expect(
      contenu.find(
        Text,
        avecTexte('Levée aussi par « Écrire dans HubSpot », plus haut.'),
      ),
    ).toBeDefined();
    const montant = rendu.find(Alert, { title: 'Montant total incohérent' });
    expect(
      montant.maybeFind(
        Text,
        avecTexte('Levée aussi par « Écrire dans HubSpot », plus haut.'),
      ),
    ).toBeNull();
  });

  it('place la correction du serveur dans l’alerte qu’elle lève', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        incoherences: [
          { ...incoherence(['generation_document']), id: 1 },
          {
            // Les deux sens : les phases si le montant est juste, le montant sinon.
            ...incoherence(['generation_document'], {
              libelle: 'Corriger le contenu',
              elements: [{ type: 'phase', rang: null }],
              phases: [],
            }),
            id: 2,
            nature_libelle: 'Montant total incohérent',
          },
        ],
        corrections: [
          {
            action: 'aligner_montants',
            libelle: 'Écrire dans HubSpot',
            detail:
              'Sera écrit dans HubSpot : montant total 13 670 € → 15 840 €.',
            incoherences_levees: [2],
          },
        ],
      }),
    );
    const rendu = await rendreEtude();

    const alerte = rendu.find(Alert, {
      title: 'Montant total incohérent',
    });
    // Le libellé reste court, le détail va en texte : un bouton ne passe pas à la ligne.
    expect(
      alerte.find(LoadingButton, avecTexte('Écrire dans HubSpot')),
    ).toBeDefined();
    expect(
      alerte.find(
        Text,
        avecTexte(
          'Sera écrit dans HubSpot : montant total 13 670 € → 15 840 €.',
        ),
      ),
    ).toBeDefined();
    expect(alerte.find(Button, { testId: 'reparer-contenu' }).text).toBe(
      'Corriger le contenu',
    );
    const renommee = rendu.find(Alert, { title: 'Transaction renommée' });
    expect(renommee.maybeFind(LoadingButton)).toBeNull();
    expect(
      renommee.maybeFind(
        Text,
        avecTexte(
          'Sera écrit dans HubSpot : montant total 13 670 € → 15 840 €.',
        ),
      ),
    ).toBeNull();
  });

  it('propose les deux sens d’une même incohérence, chaque bouton avec sa propre action', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        incoherences: [
          {
            ...incoherence(['generation_document']),
            id: 1,
            nature_libelle: 'Type de contrat contradictoire',
          },
        ],
        corrections: [
          {
            action: 'aligner_etude',
            libelle: 'Passer l’étude en convention d’étude',
            detail: null,
            incoherences_levees: [1],
          },
          {
            action: 'ecrire_type_hubspot',
            libelle: 'Écrire dans HubSpot',
            detail: 'Sera écrit dans HubSpot : type de contrat → Étude.',
            incoherences_levees: [1],
          },
        ],
      }),
    );
    vi.mocked(corriger).mockResolvedValue(contexteCarte());
    const rendu = await rendreEtude();

    const alerte = rendu.find(Alert, {
      title: 'Type de contrat contradictoire',
    });
    expect(alerte.findAll(LoadingButton).map((bouton) => bouton.text)).toEqual([
      'Passer l’étude en convention d’étude',
      'Écrire dans HubSpot',
    ]);
    expect(
      alerte.find(
        Text,
        avecTexte('Sera écrit dans HubSpot : type de contrat → Étude.'),
      ),
    ).toBeDefined();

    rendu
      .findByTestId(LoadingButton, 'corriger-ecrire_type_hubspot')
      .trigger('onClick');
    await vi.waitFor(() =>
      expect(corriger).toHaveBeenCalledWith(
        expect.any(String),
        'ecrire_type_hubspot',
      ),
    );
    expect(corriger).toHaveBeenCalledTimes(1);
  });

  it('affiche ce que porte HubSpot au-dessus des phases quand la réparation les y reprend', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        incoherences: [
          incoherence(['generation_document'], {
            libelle: 'Reprendre HubSpot dans les phases',
            elements: [{ type: 'phase', rang: null }],
            phases: [],
            cible: 'HubSpot : 12 JEH facturés, 4 200 € sans frais.',
          }),
        ],
      }),
    );
    vi.mocked(chargerContenu).mockResolvedValue({
      contenu: CONTENU,
      corrections: CORRECTIONS,
    });
    const rendu = await rendreEtude();
    rendu.findByTestId(Button, 'reparer-contenu').trigger('onClick');

    await rendu.waitFor(() =>
      rendu.find(LoadingButton, avecTexte('Enregistrer la correction')),
    );
    expect(
      rendu.find(
        Text,
        avecTexte('HubSpot : 12 JEH facturés, 4 200 € sans frais.'),
      ),
    ).toBeDefined();
  });

  it('cherche de nouveau un dossier Drive absent quand les documents changent', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ documents: documentsDe({ total: 1 }) }),
    );
    vi.mocked(resynchroniser).mockResolvedValue(
      contexteCarte({ documents: documentsDe({ total: 2 }) }),
    );
    const rendu = await rendreEtude();
    await vi.waitFor(() =>
      expect(appelsPour(chargerDossierDrive, rendu)).toBe(1),
    );
    expect(rendu.maybeFindByTestId(Link, 'dossier-drive')).toBeNull();

    vi.mocked(chargerDossierDrive).mockResolvedValue({
      lien: 'https://drive.google.com/open?id=d-3732',
    });
    rendu.findByTestId(LoadingButton, 'rafraichir-synchro').trigger('onClick');

    await rendu.waitFor(() => rendu.findByTestId(Link, 'dossier-drive'));
    expect(appelsPour(chargerDossierDrive, rendu)).toBe(2);
  });

  it('lit le phasage au premier affichage de son onglet, puis le suit (HUB-07)', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
      vi.mocked(chargerPhasage).mockResolvedValue({
        ...etatPhasageVide(),
        analyse: ANALYSE_EN_COURS,
        depot_possible: false,
      });

      const rendu = await rendreEtude();
      choisirOnglet(rendu, 'phasage');
      await vi.waitFor(() =>
        expect(chargerPhasage).toHaveBeenCalledWith(transactionDe(rendu)),
      );
      expect(appelsPour(chargerPhasage, rendu)).toBe(1);

      // Quitter l'onglet n'arrête pas le suivi de l'analyse en cours.
      choisirOnglet(rendu, 'documents');
      await vi.advanceTimersByTimeAsync(6_000);
      await vi.waitFor(() => expect(appelsPour(chargerPhasage, rendu)).toBe(2));
    } finally {
      vi.useRealTimers();
    }
  });

  it('dit combien de temps a pris l’analyse terminée (NFR-10)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(chargerPhasage).mockResolvedValue({
      ...etatPhasageVide(),
      analyse: {
        ...ANALYSE_EN_COURS,
        etat: ETAT_ANALYSE_INCOMPLETE,
        etat_libelle: 'Incomplète',
        duree_analyse_s: 83.4,
      },
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'phasage');

    await vi.waitFor(() =>
      expect(
        rendu
          .findAll(Text)
          .some((texte) => texte.text?.includes('analysé en 1 min 23 s')),
      ).toBe(true),
    );
  });

  it('remplace la date de dépôt par celle de l’application', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(chargerPhasage).mockResolvedValue({
      ...etatPhasageVide(),
      analyse: {
        ...ANALYSE_EN_COURS,
        etat: ETAT_ANALYSE_INCOMPLETE,
        etat_libelle: 'Incomplète',
        applique_le: '2026-10-27T22:38:00Z',
      },
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'phasage');

    await vi.waitFor(() => {
      const textes = rendu.findAll(Text).map((texte) => texte.text ?? '');
      expect(textes.some((texte) => texte.startsWith('Appliqué le '))).toBe(
        true,
      );
      expect(textes.some((texte) => texte.includes('Déposé le'))).toBe(false);
    });
  });

  it('dit quand la synchronisation n’a pas suivi le phasage écrit dans HubSpot (§15.39)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(chargerPhasage).mockResolvedValue({
      ...etatPhasageVide(),
      analyse: {
        ...ANALYSE_EN_COURS,
        etat: ETAT_ANALYSE_APPLIQUEE,
        etat_libelle: 'Appliquée',
        applique_le: '2026-11-02T10:00:00Z',
        avertissement: 'Le phasage est appliqué et ses montants sont écrits…',
      },
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'phasage');

    await rendu.waitFor(() =>
      rendu.find(Alert, { title: 'Synchronisation en retard' }),
    );
  });

  it('garde les onglets Analyse et Contenu d’une convention cadre, et y lit son analyse (§5.6)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ phasage_attendu: false }),
    );

    const rendu = await rendreEtude();

    expect(rendu.findAll(Tab).map((tab) => tab.props.tabId)).toEqual([
      'documents',
      'intervenants',
      'contenu',
      'phasage',
      'tresorerie',
    ]);
    expect(chargerPhasage).not.toHaveBeenCalled();
    choisirOnglet(rendu, 'phasage');
    await vi.waitFor(() => expect(appelsPour(chargerPhasage, rendu)).toBe(1));
    await rendu.waitFor(() =>
      rendu.findByTestId(LoadingButton, 'deposer-phasage'),
    );
    expect(rendu.findByTestId(LoadingButton, 'deposer-phasage').text).toBe(
      'Déposer la convention cadre',
    );

    // La page de dépôt s'ouvre sous le nom de ce qu'on y dépose.
    vi.mocked(demanderLienDepot).mockResolvedValue({
      url: 'https://docs.example/depot',
    });
    rendu.findByTestId(LoadingButton, 'deposer-phasage').trigger('onClick');
    await vi.waitFor(() =>
      expect(rendu.mocks.actions.openIframeModal.calls).toHaveLength(1),
    );
    expect(rendu.mocks.actions.openIframeModal.calls[0]?.[0]).toMatchObject({
      title: 'Déposer la convention cadre',
    });
  });

  it('ne montre que la synthèse d’une convention cadre dans l’onglet Contenu', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ phasage_attendu: false }),
    );
    vi.mocked(chargerContenu).mockResolvedValue({
      contenu: {
        ...CONTENU,
        synthese: {
          description: 'Accompagner le client.',
          objectifs: 'Auditer\nPrototyper',
          limites: null,
        },
        phases: [],
        livrables: [],
        elements_client: [],
        totaux: { prix_total: 0, nb_jeh_total: 0, jeh_par_intervenant: [] },
      },
      corrections: null,
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'contenu');

    await rendu.waitFor(() =>
      rendu.find(Text, avecTexte('Accompagner le client.')),
    );
    rendu.find(Text, avecTexte('Prototyper'));
    expect(onglet(rendu, 'contenu').maybeFind(Accordion)).toBeNull();
    expect(onglet(rendu, 'contenu').maybeFind(Tag)).toBeNull();
  });

  it('dit qu’une convention cadre n’a pas encore de synthèse', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ phasage_attendu: false }),
    );
    vi.mocked(chargerContenu).mockResolvedValue({
      contenu: null,
      corrections: null,
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'contenu');

    await rendu.waitFor(() =>
      rendu.find(Text, avecTexte('Aucune description, aucun objectif.')),
    );
  });

  it('montre le contenu en vigueur à l’affichage de son onglet, blocs fermés', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(chargerContenu).mockResolvedValue({
      contenu: CONTENU,
      corrections: null,
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'contenu');

    await rendu.waitFor(() => rendu.find(Accordion, { title: 'Phases (1)' }));
    expect(appelsPour(chargerContenu, rendu)).toBe(1);
    expect(rendu.findAll(Accordion).map((bloc) => bloc.props.title)).toEqual([
      'Phases (1)',
      'Livrables (1)',
      'Éléments à fournir par le client (1)',
    ]);
    expect(
      rendu.findAll(Accordion).some((bloc) => bloc.props.defaultOpen),
    ).toBe(false);

    // Chaque affichage de l'onglet relit le contenu : un phasage a pu être appliqué entre-temps.
    choisirOnglet(rendu, 'documents');
    choisirOnglet(rendu, 'contenu');
    await vi.waitFor(() => expect(appelsPour(chargerContenu, rendu)).toBe(2));
  });

  it('dit qu’aucun phasage n’est appliqué quand l’étude n’a pas de JSON', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(chargerContenu).mockResolvedValue({
      contenu: null,
      corrections: null,
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'contenu');

    await rendu.waitFor(() =>
      rendu.find(
        Text,
        avecTexte(
          'Aucune phase, aucun livrable : aucune analyse n’a encore été appliquée.',
        ),
      ),
    );
    expect(rendu.maybeFind(Accordion)).toBeNull();
  });

  it('corrige le contenu en vigueur depuis son onglet, puis relit le contexte (GEN-17)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(chargerContenu).mockResolvedValue({
      contenu: CONTENU,
      corrections: CORRECTIONS,
    });
    vi.mocked(corrigerContenu).mockResolvedValue({
      contenu: CONTENU,
      corrections: CORRECTIONS,
      incoherences_creees: [],
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'contenu');
    await rendu.waitFor(() => rendu.findByTestId(Button, 'corriger-contenu'));
    const lecturesContexte = appelsPour(chargerContexte, rendu);
    rendu.findByTestId(Button, 'corriger-contenu').trigger('onClick');
    await rendu.waitFor(() =>
      rendu.find(LoadingButton, avecTexte('Enregistrer la correction')),
    );
    // L'éditeur remplace les blocs pendant la saisie.
    expect(rendu.maybeFind(Accordion, { title: 'Phases (1)' })).toBeNull();
    rendu
      .find(LoadingButton, avecTexte('Enregistrer la correction'))
      .trigger('onClick');

    await rendu.waitFor(() =>
      rendu.find(Text, avecTexte('Correction enregistrée.')),
    );
    expect(vi.mocked(corrigerContenu).mock.calls[0]?.[1].livrables).toEqual([
      expect.objectContaining({ id: 'L-1', nom: 'Site', phase: 1 }),
    ]);
    // Inchangée, la synthèse ne part pas.
    expect(vi.mocked(corrigerContenu).mock.calls[0]?.[1]).not.toHaveProperty(
      'synthese',
    );
    rendu.find(Accordion, { title: 'Phases (1)' });
    await vi.waitFor(() =>
      expect(appelsPour(chargerContexte, rendu)).toBe(lecturesContexte + 1),
    );
  });

  it('« Rattacher aux phases » ouvre l’élément en cause dans l’onglet Contenu (GEN-16)', async () => {
    const tableSage = {
      nom: 'Table Sage',
      format: null,
      fonctionnalites: null,
      utilisation: null,
      ressources: null,
      phases: [],
    };
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        incoherences: [
          {
            ...incoherence(
              ['generation_document'],
              rattacher({ type: 'element_client', rang: 0 }),
            ),
            nature_libelle: 'Rattachement aux phases incomplet',
          },
        ],
      }),
    );
    vi.mocked(chargerContenu).mockResolvedValue({
      contenu: CONTENU,
      corrections: { ...CORRECTIONS, elements_client: [tableSage] },
    });
    vi.mocked(corrigerContenu).mockResolvedValue({
      contenu: CONTENU,
      corrections: CORRECTIONS,
      incoherences_creees: [],
    });

    const rendu = await rendreEtude();
    const bouton = rendu.findByTestId(Button, 'reparer-contenu');
    expect(bouton.text).toBe('Rattacher aux phases');
    bouton.trigger('onClick');

    await rendu.waitFor(() =>
      rendu.find(LoadingButton, avecTexte('Enregistrer la correction')),
    );
    expect(rendu.find(Tabs).props.selected).toBe('contenu');
    // L'élément seul, ouvert : ni les phases ni les livrables.
    expect(rendu.findAll(Accordion).map((bloc) => bloc.props.title)).toEqual([
      'Élément 1 · Table Sage · à corriger',
    ]);
    rendu.find(Button, avecTexte('Toutes les phases')).trigger('onClick');
    rendu
      .find(LoadingButton, avecTexte('Enregistrer la correction'))
      .trigger('onClick');

    await vi.waitFor(() => expect(corrigerContenu).toHaveBeenCalled());
    const envoye = vi.mocked(corrigerContenu).mock.calls[0]?.[1];
    expect(envoye?.elements_client).toEqual([
      expect.objectContaining({ nom: 'Table Sage', phases: [1] }),
    ]);
    // Les listes que l'éditeur ne montre pas ne partent pas : des phases renvoyées seraient
    // écrites dans HubSpot et contrôlées sans être vues.
    expect(envoye?.phases).toBeUndefined();
    expect(envoye?.livrables).toBeUndefined();
  });

  it('sous l’onglet Contenu déjà lu, « Rattacher aux phases » ouvre l’éditeur sur la relecture', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        incoherences: [
          incoherence(
            ['generation_document'],
            rattacher({ type: 'livrable', rang: 0 }),
          ),
        ],
      }),
    );
    // Chaque lecture rend un nouvel objet, comme le réseau : la première date d'avant l'édition.
    vi.mocked(chargerContenu)
      .mockResolvedValueOnce({ contenu: CONTENU, corrections: CORRECTIONS })
      .mockResolvedValue({
        contenu: CONTENU,
        corrections: {
          ...CORRECTIONS,
          livrables: [
            { ...CORRECTIONS.livrables[0]!, nom: 'Relu', phase: null },
          ],
        },
      });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'contenu');
    await rendu.waitFor(() => rendu.findByTestId(Button, 'corriger-contenu'));
    rendu.findByTestId(Button, 'reparer-contenu').trigger('onClick');

    await rendu.waitFor(() =>
      expect(rendu.findAll(Accordion).map((bloc) => bloc.props.title)).toEqual([
        'L1 · Relu · à corriger',
      ]),
    );
    expect(appelsPour(chargerContenu, rendu)).toBe(2);
  });

  it('grise « Rattacher aux phases » quand une autre incohérence ferme le phasage', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        incoherences: [
          // Un renommage ferme toutes les actions, le phasage compris.
          { ...incoherence(['generation_document', 'analyse_phasage']), id: 1 },
          {
            ...incoherence(
              ['generation_document'],
              rattacher({ type: 'livrable', rang: 0 }),
            ),
            id: 2,
            nature_libelle: 'Rattachement aux phases incomplet',
          },
        ],
      }),
    );

    const rendu = await rendreEtude();

    const bouton = rendu.findByTestId(Button, 'reparer-contenu');
    expect(bouton.props.disabled).toBe(true);
    // Le motif nomme l'incohérence qui bloque, sous le titre de son alerte.
    rendu.find(
      Text,
      avecTexte('Disponible après correction de « Transaction renommée ».'),
    );
  });

  it('ne propose pas de rattacher aux phases sans droit d’écriture', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        permissions: [],
        incoherences: [
          incoherence(
            ['generation_document'],
            rattacher({ type: 'element_client', rang: 0 }),
          ),
        ],
      }),
    );

    const rendu = await rendreEtude();

    rendu.find(Alert, { title: 'Transaction renommée' });
    expect(rendu.maybeFindByTestId(Button, 'reparer-contenu')).toBeNull();
  });

  it('« Corriger la répartition des JEH » ouvre les phases, la phase fausse à corriger', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        incoherences: [
          incoherence(['generation_document'], {
            libelle: 'Corriger la répartition des JEH',
            elements: [{ type: 'phase', rang: null }],
            phases: [1, 2],
          }),
        ],
      }),
    );
    const phase = CORRECTIONS.phases[0]!;
    const partage = [
      { hubspot_contact_id: '11', nb_jeh: 1 },
      { hubspot_contact_id: '12', nb_jeh: 1 },
    ];
    vi.mocked(chargerContenu).mockResolvedValue({
      contenu: CONTENU,
      corrections: {
        ...CORRECTIONS,
        phases: [
          // 2 JEH répartis sur 3 : l'éditeur le voit.
          { ...phase, intervenants: partage },
          // 11 cité deux fois : l'éditeur n'en lit qu'une, le compte lui semble juste ; c'est
          // l'incohérence qui la signale.
          {
            ...phase,
            numero: 2,
            titre: 'Réalisation',
            nb_jeh: 2,
            intervenants: [{ hubspot_contact_id: '11', nb_jeh: 1 }, ...partage],
          },
          {
            ...phase,
            numero: 3,
            titre: 'Recette',
            nb_jeh: 2,
            intervenants: partage,
          },
        ],
        intervenants: ['11', '12'],
      },
    });

    const rendu = await rendreEtude();
    const bouton = rendu.findByTestId(Button, 'reparer-contenu');
    expect(bouton.text).toBe('Corriger la répartition des JEH');
    bouton.trigger('onClick');

    await rendu.waitFor(() =>
      rendu.find(LoadingButton, avecTexte('Enregistrer la correction')),
    );
    // Les phases seules ; les fausses s'ouvrent, à corriger.
    expect(rendu.findAll(Accordion).map((bloc) => bloc.props.title)).toEqual([
      'Phase 1 · Cadrage · 3 JEH · sem. 1 à 2 · à corriger',
      'Phase 2 · Réalisation · 2 JEH · sem. 1 à 2 · à corriger',
      'Phase 3 · Recette · 2 JEH · sem. 1 à 2',
    ]);
  });

  it('garde l’éditeur ouvert sur un refus, et l’efface à l’annulation', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(chargerContenu).mockResolvedValue({
      contenu: CONTENU,
      corrections: CORRECTIONS,
    });
    vi.mocked(corrigerContenu).mockRejectedValue(
      erreurApi(CODE_EXTERNAL_SERVICE_UNAVAILABLE, { statut: 502 }),
    );

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'contenu');
    await rendu.waitFor(() => rendu.findByTestId(Button, 'corriger-contenu'));
    rendu.findByTestId(Button, 'corriger-contenu').trigger('onClick');
    await rendu.waitFor(() =>
      rendu.find(LoadingButton, avecTexte('Enregistrer la correction')),
    );
    rendu
      .find(LoadingButton, avecTexte('Enregistrer la correction'))
      .trigger('onClick');

    await rendu.waitFor(() => rendu.find(Alert));
    rendu.find(LoadingButton, avecTexte('Enregistrer la correction'));
    rendu.find(Button, avecTexte('Annuler')).trigger('onClick');

    await rendu.waitFor(() => rendu.find(Accordion, { title: 'Phases (1)' }));
    expect(rendu.maybeFind(Alert)).toBeNull();
  });

  it('ajoute une phase depuis l’onglet Contenu, au prix par défaut, avec son origine', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(chargerContenu).mockResolvedValue({
      contenu: CONTENU,
      corrections: {
        ...CORRECTIONS,
        phases: [{ ...CORRECTIONS.phases[0]!, prix_jeh: 400 }],
        prix_jeh_defaut: 350,
      },
    });
    vi.mocked(corrigerContenu).mockResolvedValue({
      contenu: CONTENU,
      corrections: CORRECTIONS,
      incoherences_creees: [],
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'contenu');
    await rendu.waitFor(() => rendu.findByTestId(Button, 'corriger-contenu'));
    rendu.findByTestId(Button, 'corriger-contenu').trigger('onClick');
    await rendu.waitFor(() =>
      rendu.find(Button, avecTexte('Ajouter une phase')),
    );
    rendu.find(Button, avecTexte('Ajouter une phase')).trigger('onClick');

    // La phase ajoutée attend son titre, ses JEH et ses semaines : on n'envoie que la première,
    // pour lire ce que l'éditeur envoie d'une phase en place.
    expect(rendu.findAll(Accordion).map((b) => b.props.title)[1]).toContain(
      'Phase 2 (ajoutée)',
    );
  });

  it('envoie depuis l’éditeur complet l’origine de chaque phase, sans le prix inchangé', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(chargerContenu).mockResolvedValue({
      contenu: CONTENU,
      corrections: {
        ...CORRECTIONS,
        phases: [{ ...CORRECTIONS.phases[0]!, prix_jeh: 400 }],
        prix_jeh_defaut: 350,
      },
    });
    vi.mocked(corrigerContenu).mockResolvedValue({
      contenu: CONTENU,
      corrections: CORRECTIONS,
      incoherences_creees: [],
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'contenu');
    await rendu.waitFor(() => rendu.findByTestId(Button, 'corriger-contenu'));
    rendu.findByTestId(Button, 'corriger-contenu').trigger('onClick');
    await rendu.waitFor(() =>
      rendu.find(LoadingButton, avecTexte('Enregistrer la correction')),
    );
    rendu
      .find(LoadingButton, avecTexte('Enregistrer la correction'))
      .trigger('onClick');

    await vi.waitFor(() => expect(corrigerContenu).toHaveBeenCalled());
    const phases = vi.mocked(corrigerContenu).mock.calls[0]?.[1].phases;
    expect(phases).toEqual([expect.objectContaining({ origine: 1 })]);
    // Omis, le prix reste celui de la phase (400 €) ; `null` le ramènerait au défaut.
    expect(phases?.[0]).not.toHaveProperty('prix_jeh');
  });

  it('corrige la synthèse avec les listes, par le seul « Corriger » de l’onglet Contenu', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(chargerContenu).mockResolvedValue({
      contenu: {
        ...CONTENU,
        synthese: {
          description: 'Site',
          objectifs: null,
          limites: 'Hors hébergement',
        },
      },
      corrections: CORRECTIONS,
    });
    vi.mocked(corrigerContenu).mockResolvedValue({
      contenu: CONTENU,
      corrections: CORRECTIONS,
      incoherences_creees: [],
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'contenu');
    await rendu.waitFor(() => rendu.findByTestId(Button, 'corriger-contenu'));
    expect(
      rendu.maybeFind(Button, avecTexte('Corriger la synthèse')),
    ).toBeNull();
    rendu.findByTestId(Button, 'corriger-contenu').trigger('onClick');
    await rendu.waitFor(() =>
      rendu.find(TextArea, { name: 'synthese-objectifs' }),
    );
    rendu
      .find(TextArea, { name: 'synthese-objectifs' })
      .trigger('onInput', 'Gagner en visibilité' as never);
    rendu
      .find(LoadingButton, avecTexte('Enregistrer la correction'))
      .trigger('onClick');

    await vi.waitFor(() => expect(corrigerContenu).toHaveBeenCalled());
    const corps = vi.mocked(corrigerContenu).mock.calls[0]?.[1];
    expect(corps?.synthese).toEqual({
      description: 'Site',
      objectifs: 'Gagner en visibilité',
      limites: 'Hors hébergement',
    });
    // Un seul enregistrement : les listes partent avec la synthèse.
    expect(corps?.livrables).toEqual([
      expect.objectContaining({ id: 'L-1', nom: 'Site', phase: 1 }),
    ]);
    await rendu.waitFor(() => rendu.find(Accordion, { title: 'Phases (1)' }));
  });

  it('ne propose pas de corriger le contenu sans droit d’écriture', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ permissions: [] }),
    );
    vi.mocked(chargerContenu).mockResolvedValue({
      contenu: CONTENU,
      corrections: CORRECTIONS,
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'contenu');

    await rendu.waitFor(() => rendu.find(Accordion, { title: 'Phases (1)' }));
    expect(rendu.maybeFindByTestId(Button, 'corriger-contenu')).toBeNull();
  });

  it('propose de relire le contenu après un échec de lecture (NFR-06)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(chargerContenu)
      .mockRejectedValueOnce(erreurApi(CODE_EXTERNAL_SERVICE_UNAVAILABLE))
      .mockResolvedValue({ contenu: CONTENU, corrections: null });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'contenu');

    await rendu.waitFor(() => rendu.findByTestId(Button, 'relire-contenu'));
    rendu.findByTestId(Button, 'relire-contenu').trigger('onClick');

    await rendu.waitFor(() => rendu.find(Accordion, { title: 'Phases (1)' }));
    expect(rendu.maybeFindByTestId(Button, 'relire-contenu')).toBeNull();
  });

  it('masque les écritures pendant une incohérence, et dit pourquoi (§7.1)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        incoherences: [
          incoherence([ACTION_APERCU, ACTION_PHASAGE, 'frais_etude']),
        ],
        types_generables: [PC, CE],
      }),
    );

    const rendu = rendre();
    await rendu.waitFor(() =>
      rendu.find(Alert, { title: 'Transaction renommée' }),
    );

    // La synchro reste offerte : c'est elle qui lève une incohérence corrigée dans HubSpot.
    rendu.findByTestId(LoadingButton, 'rafraichir-synchro');
    expect(
      rendu.maybeFindByTestId(Button, 'nouveau-document-etude'),
    ).toBeNull();
    expect(rendu.findByTestId(Text, 'motif-actions').text).toBe(
      'Modifications suspendues tant que l’incohérence n’est pas levée, sauf la synchro.',
    );
  });

  it('s’affiche avec le contexte lu en base, écritures masquées jusqu’à la vérification', async () => {
    let verifier: (contexte: ContexteCarte) => void = () => undefined;
    vi.mocked(chargerContexte).mockReturnValue(
      new Promise((resolve) => {
        verifier = resolve;
      }),
    );
    vi.mocked(chargerContexteEnBase).mockResolvedValue(
      contexteCarte({ verifie: false, types_generables: [PC, CE] }),
    );

    const rendu = rendre();
    await rendu.waitFor(() => rendu.findByTestId(Heading, 'titre-etude'));

    expect(rendu.findByTestId(Text, 'motif-actions').text).toBe(
      'Vérification avec HubSpot en cours…',
    );
    expect(
      rendu.maybeFindByTestId(LoadingButton, 'rafraichir-synchro'),
    ).toBeNull();
    expect(
      rendu.maybeFindByTestId(Button, 'nouveau-document-etude'),
    ).toBeNull();

    verifier(contexteCarte({ types_generables: [PC, CE] }));
    await rendu.waitFor(() =>
      rendu.findByTestId(LoadingButton, 'rafraichir-synchro'),
    );
    expect(rendu.maybeFindByTestId(Text, 'motif-actions')).toBeNull();
    rendu.findByTestId(Button, 'nouveau-document-etude');
  });

  it('ignore le contexte lu en base arrivé après le contexte vérifié', async () => {
    let lireEnBase: (contexte: ContexteCarte) => void = () => undefined;
    vi.mocked(chargerContexteEnBase).mockReturnValue(
      new Promise((resolve) => {
        lireEnBase = resolve;
      }),
    );
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());

    const rendu = rendre();
    await rendu.waitFor(() =>
      rendu.findByTestId(LoadingButton, 'rafraichir-synchro'),
    );
    lireEnBase(contexteCarte({ verifie: false }));
    await new Promise((fin) => setTimeout(fin, 0));

    rendu.findByTestId(LoadingButton, 'rafraichir-synchro');
    expect(rendu.maybeFindByTestId(Text, 'motif-actions')).toBeNull();
  });

  it('avertit d’une vérification des montants impossible sans rien suspendre (§15.37)', async () => {
    const message =
      'Vérification des montants impossible : frais de gestion et éco-participation ' +
      'non renseignés dans HubSpot.';
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        verification_montants: { message },
        types_generables: [PC, CE],
      }),
    );

    const rendu = await rendreEtude();

    const alerte = rendu.find(Alert, { title: 'Montants non vérifiés' });
    expect(alerte.props.variant).toBe('warning');
    expect(alerte.text).toContain(message);
    // Pas une incohérence : les écritures restent offertes, sans motif de suspension.
    rendu.findByTestId(Button, 'nouveau-document-etude');
    expect(rendu.maybeFindByTestId(Text, 'motif-actions')).toBeNull();
  });

  it('laisse le phasage et la fenêtre de génération ouverts sur un contenu incohérent (MET-10)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        incoherences: [incoherence(['retribution', 'frais_etude'])],
        types_generables: [PC, CE],
      }),
    );

    const rendu = await rendreEtude();

    rendu.findByTestId(LoadingButton, 'rafraichir-synchro');
    rendu.findByTestId(Button, 'nouveau-document-etude');
    // La fenêtre s'ouvre, mais la génération est refusée : le motif ne la dit pas ouverte.
    expect(rendu.findByTestId(Text, 'motif-actions').text).toBe(
      'Modifications suspendues tant que l’incohérence n’est pas levée, sauf la synchro, ' +
        'l’analyse et la fenêtre de génération, où la génération reste refusée.',
    );
  });

  it('ne propose pas la synchro à un compte en lecture seule', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ permissions: ['eticdocs.read'] }),
    );

    const rendu = await rendreEtude();

    expect(
      rendu.maybeFindByTestId(LoadingButton, 'rafraichir-synchro'),
    ).toBeNull();
  });

  it('ne lit ni ne montre les taux pour un compte en lecture seule', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        permissions: ['eticdocs.read'],
        intervenants: [ALICE],
        types_generables: [RM],
      }),
    );

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'intervenants');

    expect(rendu.findByTestId(Text, 'motif-actions').text).toContain(
      'Consultation seule',
    );
    expect(
      rendu.maybeFindByTestId(LoadingButton, 'enregistrer-taux'),
    ).toBeNull();
    expect(
      rendu.maybeFindByTestId(Dropdown.ButtonItem, 'nouveau-intervenant-101'),
    ).toBeNull();
    expect(lireRetribution).not.toHaveBeenCalled();
  });

  it('signale l’échec d’une resynchronisation sans effacer l’étude', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(resynchroniser).mockRejectedValue(
      erreurApi(CODE_EXTERNAL_SERVICE_UNAVAILABLE, {
        statut: 503,
        details: { service_libelle: 'HubSpot' },
      }),
    );

    const rendu = await rendreEtude();
    rendu.findByTestId(LoadingButton, 'rafraichir-synchro').trigger('onClick');

    await rendu.waitFor(() =>
      rendu.find(Alert, { title: 'Service externe indisponible' }),
    );
    rendu.findByTestId(Heading, 'titre-etude');
  });
});

describe('réglages en place', () => {
  it('règle les taux dans le tableau des intervenants (HUB-12)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ intervenants: [ALICE] }),
    );
    vi.mocked(lireRetribution).mockResolvedValue(fenetreRetribution(55, false));
    vi.mocked(confirmerRetribution).mockResolvedValue(
      fenetreRetribution(45, true),
    );

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'intervenants');
    expect(rendu.find(Tabs).props.selected).toBe('intervenants');
    await rendu.waitFor(() => rendu.findByTestId(NumberInput, 'taux-101'));
    expect(rendu.findByTestId(NumberInput, 'taux-101').props.value).toBe(55);

    // La frappe suffit, sans quitter le champ : `onChange` n'arrive qu'à sa sortie.
    rendu.findByTestId(NumberInput, 'taux-101').trigger('onInput', 45 as never);
    // 45 % avertit, sans bloquer.
    await rendu.waitFor(() =>
      rendu.find(Alert, { title: 'Taux inhabituel : Alice Martin' }),
    );
    rendu.findByTestId(LoadingButton, 'enregistrer-taux').trigger('onClick');

    await vi.waitFor(() =>
      expect(confirmerRetribution).toHaveBeenCalledWith(transactionDe(rendu), [
        { hubspotContactId: '101', tauxPourcent: 45 },
      ]),
    );
    // Revenir sur l'onglet ne relit pas ce qui vient d'être lu.
    choisirOnglet(rendu, 'documents');
    choisirOnglet(rendu, 'intervenants');
    expect(appelsPour(lireRetribution, rendu)).toBe(1);
  });

  it('relit les taux quand l’étude est resynchronisée sous l’onglet', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ intervenants: [ALICE] }),
    );
    vi.mocked(resynchroniser).mockResolvedValue(
      contexteCarte({
        fraicheur: { sync_at: '2026-10-21T09:00:00Z' },
        intervenants: [
          ALICE,
          { ...ALICE, hubspot_contact_id: '102', nom: 'Bruno Petit' },
        ],
      }),
    );
    vi.mocked(lireRetribution).mockResolvedValue(fenetreRetribution(55, false));

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'intervenants');
    await vi.waitFor(() => expect(appelsPour(lireRetribution, rendu)).toBe(1));
    await rendu.waitFor(() => rendu.findByTestId(NumberInput, 'taux-101'));

    rendu.findByTestId(LoadingButton, 'rafraichir-synchro').trigger('onClick');

    await vi.waitFor(() => expect(appelsPour(lireRetribution, rendu)).toBe(2));
  });

  it('propose « Réessayer » sous l’échec de la lecture des taux', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ intervenants: [ALICE] }),
    );
    vi.mocked(lireRetribution)
      .mockRejectedValueOnce(INDISPONIBLE)
      .mockResolvedValue(fenetreRetribution(55, false));

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'intervenants');
    await rendu.waitFor(() => rendu.findByTestId(Button, 'relire-taux'));

    rendu.findByTestId(Button, 'relire-taux').trigger('onClick');

    await rendu.waitFor(() => rendu.findByTestId(NumberInput, 'taux-101'));
    expect(appelsPour(lireRetribution, rendu)).toBe(2);
    expect(rendu.maybeFindByTestId(Button, 'relire-taux')).toBeNull();
  });

  it('lit l’acompte après les frais, qui resynchronisent son total', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    let servirFrais: (frais: typeof FRAIS) => void = () => undefined;
    vi.mocked(lireFrais).mockReturnValueOnce(
      new Promise((resoudre) => {
        servirFrais = resoudre;
      }),
    );

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'tresorerie');
    await vi.waitFor(() => expect(appelsPour(lireFrais, rendu)).toBe(1));
    expect(appelsPour(lireAcompteClient, rendu)).toBe(0);

    servirFrais(FRAIS);

    await vi.waitFor(() =>
      expect(appelsPour(lireAcompteClient, rendu)).toBe(1),
    );
  });

  it('relit l’acompte après l’enregistrement des frais, qui réécrit le total', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(lireFrais).mockResolvedValue(FRAIS);
    vi.mocked(fixerFrais).mockResolvedValue(FRAIS);

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'tresorerie');
    await vi.waitFor(() =>
      expect(appelsPour(lireAcompteClient, rendu)).toBe(1),
    );
    await rendu.waitFor(() =>
      rendu.findByTestId(LoadingButton, 'enregistrer-frais'),
    );
    rendu.findByTestId(LoadingButton, 'enregistrer-frais').trigger('onClick');

    await vi.waitFor(() =>
      expect(appelsPour(lireAcompteClient, rendu)).toBe(2),
    );
  });

  it('propose « Réessayer » sous l’échec de la lecture des frais', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(lireFrais)
      .mockRejectedValueOnce(INDISPONIBLE)
      .mockResolvedValue(FRAIS);

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'tresorerie');
    await rendu.waitFor(() => rendu.findByTestId(Button, 'relire-frais'));

    rendu.findByTestId(Button, 'relire-frais').trigger('onClick');

    await rendu.waitFor(() =>
      rendu.findByTestId(NumberInput, 'frais-frais_gestion'),
    );
    expect(appelsPour(lireFrais, rendu)).toBe(2);
  });

  it('écrit les frais dans HubSpot depuis l’onglet Trésorerie (HUB-11)', async () => {
    const montantIncoherent = incoherence([]);
    vi.mocked(chargerContexte)
      .mockResolvedValueOnce(
        contexteCarte({ incoherences: [montantIncoherent] }),
      )
      .mockResolvedValue(contexteCarte());
    vi.mocked(lireFrais).mockResolvedValue(FRAIS);
    vi.mocked(fixerFrais).mockResolvedValue({
      ...FRAIS,
      montant_transaction: 1219.52,
      regles_enregistrees: true,
      frais_gestion: {
        ...FRAIS.frais_gestion,
        montant: 182.93,
        regle: { mode: 'pourcentage', valeur: 15, provenance: 'enregistree' },
      },
      eco_participation: {
        ...FRAIS.eco_participation,
        montant: 36.59,
        regle: { mode: 'pourcentage', valeur: 3, provenance: 'enregistree' },
      },
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'tresorerie');
    await rendu.waitFor(() =>
      rendu.findByTestId(NumberInput, 'frais-frais_gestion'),
    );

    expect(
      rendu.findByTestId(NumberInput, 'frais-frais_gestion').props.description,
    ).toBe('Soit 182,93 €');
    // §15.39 — les règles s'appliquent d'elles-mêmes à chaque import du phasage.
    expect(rendu.findByTestId(Text, 'regles-frais').text).toContain(
      'automatiquement à chaque analyse appliquée',
    );
    // Séparateurs : espace fine insécable (U+202F) des milliers, insécable (U+00A0) devant €,
    // comme `formaterMontant`.
    const espaces = (texte: string | null | undefined) =>
      texte?.replace(/[\u202f\u00a0]/g, ' ');
    expect(espaces(rendu.findByTestId(Text, 'montant-sans-frais').text)).toBe(
      'Montant total sans frais : 1 000 € (tiré de l’analyse)',
    );
    // Les frais et le montant total que l'enregistrement écrira, et le montant actuel.
    expect(espaces(rendu.findByTestId(Text, 'montants-frais').text)).toBe(
      `${LIBELLES.frais_gestion} : 182,93 € · ${LIBELLES.eco_participation} : 36,59 € · ` +
        'Montant total : 1 219,52 €',
    );
    expect(espaces(rendu.findByTestId(Text, 'montant-hubspot').text)).toBe(
      'Montant actuel dans HubSpot : 1 000 €',
    );
    // Sans règle enregistrée, la saisie part des défauts des Paramètres.
    expect(
      espaces(rendu.findByTestId(Text, 'origine-frais_gestion').text),
    ).toBe('Défaut des Paramètres (15 %).');
    const bouton = rendu.findByTestId(LoadingButton, 'enregistrer-frais');
    expect(bouton.text).toBe('Enregistrer dans HubSpot');
    bouton.trigger('onClick');

    await vi.waitFor(() =>
      expect(fixerFrais).toHaveBeenCalledWith(
        transactionDe(rendu),
        { mode: 'pourcentage', valeur: 15 },
        { mode: 'pourcentage', valeur: 3 },
      ),
    );
    // L'écriture relit le contexte : le bandeau des incohérences suit.
    await vi.waitFor(() => expect(appelsPour(chargerContexte, rendu)).toBe(2));
    await rendu.waitFor(() =>
      expect(
        rendu.maybeFind(Text, avecTexte(montantIncoherent.message)),
      ).toBeNull(),
    );
    // Enregistrées, les règles ne disent plus d'où elles viennent.
    expect(rendu.maybeFindByTestId(Text, 'origine-frais_gestion')).toBeNull();
  });

  it('ne relit pas le contexte quand l’écriture des frais est refusée', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(lireFrais).mockResolvedValue(FRAIS);
    vi.mocked(fixerFrais).mockRejectedValue(INDISPONIBLE);

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'tresorerie');
    await rendu.waitFor(() =>
      rendu.findByTestId(LoadingButton, 'enregistrer-frais'),
    );
    rendu.findByTestId(LoadingButton, 'enregistrer-frais').trigger('onClick');

    await rendu.waitFor(() =>
      onglet(rendu, 'tresorerie').find(Alert, TITRE_INDISPONIBLE),
    );
    expect(appelsPour(chargerContexte, rendu)).toBe(1);
  });

  it('mène à l’analyse quand le montant total des frais en % est inconnu', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(lireFrais).mockResolvedValue(FRAIS);
    vi.mocked(fixerFrais).mockRejectedValue(
      erreurApi('validation_error', {
        statut: 422,
        message: 'Le montant total sans frais n’est pas encore connu.',
        details: { errors: [{ loc: ['body'], type: 'prix_inconnu', msg: '' }] },
      }),
    );

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'tresorerie');
    await rendu.waitFor(() =>
      rendu.findByTestId(LoadingButton, 'enregistrer-frais'),
    );
    rendu.findByTestId(LoadingButton, 'enregistrer-frais').trigger('onClick');
    await rendu.waitFor(() =>
      rendu.findByTestId(Button, 'ouvrir-analyse-frais'),
    );

    rendu.findByTestId(Button, 'ouvrir-analyse-frais').trigger('onClick');

    expect(rendu.find(Tabs).props.selected).toBe('phasage');
  });

  it('règle le type de client et l’acompte depuis l’onglet Trésorerie', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(lireFrais).mockResolvedValue(FRAIS);
    vi.mocked(fixerTypeClient).mockResolvedValue({
      ...ACOMPTE_CLIENT,
      type_client: {
        sorte: 'type_client',
        type_client: 'entreprise',
        enregistre: true,
      },
    });
    vi.mocked(fixerAcompte).mockResolvedValue({
      ...ACOMPTE_CLIENT,
      acompte: { ...ACOMPTE_CLIENT.acompte, actif: false, enregistre: true },
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'tresorerie');
    await rendu.waitFor(() => rendu.find(Select, { name: 'type-client' }));
    expect(rendu.find(Select, { name: 'type-client' }).props.value).toBe(
      'particulier',
    );

    rendu
      .find(Select, { name: 'type-client' })
      .trigger('onChange', 'entreprise' as never);
    await vi.waitFor(() =>
      expect(fixerTypeClient).toHaveBeenCalledWith(
        transactionDe(rendu),
        'entreprise',
      ),
    );
    await rendu.waitFor(() =>
      expect(rendu.find(Select, { name: 'type-client' }).props.value).toBe(
        'entreprise',
      ),
    );
    // L'écriture a resynchronisé l'étude : le contexte est relu.
    await vi.waitFor(() => expect(appelsPour(chargerContexte, rendu)).toBe(2));

    rendu
      .find(Toggle, { name: 'acompte-actif' })
      .trigger('onChange', false as never);
    await rendu.waitFor(() =>
      expect(
        rendu.find(LoadingButton, avecTexte('Enregistrer')).props.disabled,
      ).toBe(false),
    );
    rendu.find(LoadingButton, avecTexte('Enregistrer')).trigger('onClick');
    await vi.waitFor(() =>
      expect(fixerAcompte).toHaveBeenCalledWith(transactionDe(rendu), {
        actif: false,
        pourcentage: 30,
      }),
    );
    await rendu.waitFor(() => rendu.find(StatusTag, avecTexte('Enregistré')));
  });
});

it('rattache depuis l’onglet Documents le PVFR d’un livrable retiré du phasage', async () => {
  const pvfr = documentCarte({
    id: 9,
    type_code: 'PVFR',
    type_code_affiche: 'PVFR',
  });
  const livrables = [
    { id: 'L-1', numero: 1, nom: 'Maquettes', documents: [] },
    {
      id: 'L-2',
      numero: 2,
      nom: 'Site',
      documents: [documentCarte({ id: 8, type_code: 'PVFR' })],
    },
    { id: 'L-X', numero: null, nom: null, documents: [pvfr] },
  ];
  // Une incohérence qui ferme les écritures ne ferme pas le rattachement (sans MET-10).
  vi.mocked(chargerContexte).mockResolvedValue(
    contexteCarte({ livrables, incoherences: [incoherence([ACTION_APERCU])] }),
  );
  vi.mocked(rattacherLivrable).mockResolvedValue(
    contexteCarte({
      livrables: [
        { ...livrables[0], documents: [pvfr] },
        livrables[1],
      ] as ContexteCarte['livrables'],
    }),
  );

  const rendu = await rendreEtude();
  await rendu.waitFor(() => rendu.find(Select, { name: 'rattacher-L-X' }));
  const choix = rendu.find(Select, { name: 'rattacher-L-X' });
  // L2 a déjà son PVFR : seul L1 est proposé.
  expect(choix.props.options).toEqual([
    { label: 'L1 · Maquettes', value: 'L-1' },
  ]);
  choix.trigger('onChange', 'L-1' as never);
  await rendu.waitFor(() =>
    expect(
      rendu.findByTestId(LoadingButton, 'rattacher-L-X').props.disabled,
    ).toBe(false),
  );
  rendu.findByTestId(LoadingButton, 'rattacher-L-X').trigger('onClick');

  await vi.waitFor(() =>
    expect(rattacherLivrable).toHaveBeenCalledWith(
      transactionDe(rendu),
      [9],
      'L-1',
    ),
  );
  await rendu.waitFor(() =>
    expect(rendu.maybeFind(Select, { name: 'rattacher-L-X' })).toBeNull(),
  );
});

it('affiche la validité de chaque intervenant, rien si HubSpot n’a pas répondu', async () => {
  vi.mocked(chargerContexte).mockResolvedValue(
    contexteCarte({
      intervenants: [
        { ...ALICE, validite: 'invalide', validite_libelle: 'Invalide' },
        {
          ...ALICE,
          hubspot_contact_id: '102',
          nom: null,
          validite: null,
          validite_libelle: null,
        },
      ],
    }),
  );
  vi.mocked(lireRetribution).mockResolvedValue(fenetreRetribution(55, false));

  const rendu = await rendreEtude();
  choisirOnglet(rendu, 'intervenants');

  // Une pastille seule à côté du nom, le libellé en infobulle.
  await rendu.waitFor(() =>
    onglet(rendu, 'intervenants').find(
      Tooltip,
      avecTexte('Validité : Invalide'),
    ),
  );
  expect(
    onglet(rendu, 'intervenants')
      .findAll(StatusTag)
      .map((etiquette) => [etiquette.props.variant, etiquette.text]),
  ).toEqual([['danger', null]]);
  expect(
    onglet(rendu, 'intervenants')
      .findAll(Tooltip)
      .map((bulle) => bulle.text),
  ).toEqual(['Validité : Invalide']);
});

describe('canal Slack des intervenants (HUB-14)', () => {
  const LIEN = 'https://slack.com/app_redirect?channel=C1';

  it('crée le canal et dit qui inviter à la main', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ intervenants: [ALICE], canal_slack_disponible: true }),
    );
    vi.mocked(lireRetribution).mockResolvedValue(fenetreRetribution(55, false));
    vi.mocked(chargerCanalSlack).mockResolvedValue({ lien: null });
    vi.mocked(creerCanalSlack).mockResolvedValue({
      nom: 'intervenant3732',
      lien: LIEN,
      cree: true,
      invites: 2,
      deja_membres: 0,
      introuvables: ['Paul Sansmail'],
      non_invites: [],
    });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'intervenants');
    await vi.waitFor(() =>
      expect(appelsPour(chargerCanalSlack, rendu)).toBe(1),
    );
    expect(
      rendu.maybeFind(Link, avecTexte('Ouvrir le canal Slack')),
    ).toBeNull();

    rendu.findByTestId(LoadingButton, 'canal-slack').trigger('onClick');

    await rendu.waitFor(() =>
      rendu.find(Alert, { title: '#intervenant3732 créé' }),
    );
    expect(creerCanalSlack).toHaveBeenCalledWith(transactionDe(rendu));
    expect(
      rendu.find(Text, avecTexte('Introuvables dans Slack : Paul Sansmail.')),
    ).toBeTruthy();
    expect(
      rendu.find(Link, avecTexte('Ouvrir le canal Slack')).props.href,
    ).toEqual({ url: LIEN, external: true });
  });

  it('montre le lien du canal sans le bouton à un lecteur', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        intervenants: [ALICE],
        canal_slack_disponible: true,
        permissions: ['eticdocs.read'],
      }),
    );
    vi.mocked(chargerCanalSlack).mockResolvedValue({ lien: LIEN });

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'intervenants');

    await rendu.waitFor(() =>
      rendu.find(Link, avecTexte('Ouvrir le canal Slack')),
    );
    expect(rendu.maybeFindByTestId(LoadingButton, 'canal-slack')).toBeNull();
  });

  it('ne propose rien sans app Slack configurée', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ intervenants: [ALICE] }),
    );
    vi.mocked(lireRetribution).mockResolvedValue(fenetreRetribution(55, false));

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'intervenants');
    await rendu.waitFor(() => rendu.findByTestId(NumberInput, 'taux-101'));

    expect(rendu.maybeFindByTestId(LoadingButton, 'canal-slack')).toBeNull();
    expect(appelsPour(chargerCanalSlack, rendu)).toBe(0);
  });
});

describe('fenêtre de génération unique', () => {
  it('s’ouvre avec la cible de sa ligne, le type imposé quand il est seul', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ intervenants: [ALICE], types_generables: [PC, CE, RM] }),
    );
    vi.mocked(simulerGeneration).mockResolvedValue(apercu());

    const rendu = await rendreEtude();

    expect(rendu.findByTestId(Button, 'nouveau-document-etude').text).toBe(
      'Nouveau document',
    );
    expect(
      rendu.findByTestId(Dropdown.ButtonItem, 'nouveau-intervenant-101').text,
    ).toBe('Nouveau RM');

    rendu.find(Modal, { id: ID_FENETRE_ALICE }).trigger('onOpen');

    await vi.waitFor(() =>
      expect(simulerGeneration).toHaveBeenCalledWith(transactionDe(rendu), {
        type_document_id: RM.id,
        hubspot_contact_id: '101',
        livrable_id: null,
        signataire_contact_id: null,
        document_parent_id: null,
      }),
    );
    const fenetre = () => rendu.find(Modal, { id: ID_FENETRE_ALICE });
    await rendu.waitFor(() =>
      fenetre().find(Text, avecTexte('Fichier : 3732_RM')),
    );
    // Un seul choix : pas de liste. Les autres copies de la fenêtre restent vides.
    expect(fenetre().maybeFind(Select)).toBeNull();
    expect(
      rendu.find(Modal, { id: 'etic-docs-generation-etude' }).maybeFind(Select),
    ).toBeNull();
    expect(appelsPour(simulerGeneration, rendu)).toBe(1);
  });

  it('mène d’un taux manquant à l’onglet Intervenants (GEN-08)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ intervenants: [ALICE], types_generables: [RM] }),
    );
    vi.mocked(simulerGeneration).mockResolvedValue(
      apercu({
        generation_possible: false,
        donnees_manquantes: [TAUX_MANQUANT],
      }),
    );
    vi.mocked(lireRetribution).mockResolvedValue(fenetreRetribution(55, false));

    const rendu = await rendreEtude();
    rendu.find(Modal, { id: ID_FENETRE_ALICE }).trigger('onOpen');
    await rendu.waitFor(() =>
      rendu.findByTestId(Button, 'aller-donnee-manquante'),
    );

    // La provenance n'est pas affichée : le message dit déjà où corriger.
    expect(
      rendu.maybeFind(Text, avecTexte(TAUX_MANQUANT.origine_libelle)),
    ).toBeNull();

    rendu.findByTestId(Button, 'aller-donnee-manquante').trigger('onClick');

    expect(rendu.mocks.actions.closeOverlay.calls).toContainEqual([
      ID_FENETRE_ALICE,
    ]);
    await rendu.waitFor(() =>
      expect(rendu.find(Tabs).props.selected).toBe('intervenants'),
    );
    await vi.waitFor(() => expect(appelsPour(lireRetribution, rendu)).toBe(1));
  });

  it('ne mène pas aux taux quand leur réglage est fermé (MET-10)', async () => {
    // Un contenu incohérent laisse la génération ouverte, mais ferme la colonne Taux.
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        intervenants: [ALICE],
        types_generables: [RM],
        incoherences: [incoherence(['retribution', 'frais_etude'])],
      }),
    );
    vi.mocked(simulerGeneration).mockResolvedValue(
      apercu({
        generation_possible: false,
        donnees_manquantes: [TAUX_MANQUANT],
      }),
    );

    const rendu = await rendreEtude();
    rendu.find(Modal, { id: ID_FENETRE_ALICE }).trigger('onOpen');
    await rendu.waitFor(() =>
      rendu
        .find(Modal, { id: ID_FENETRE_ALICE })
        .find(Text, avecTexte(TAUX_MANQUANT.message)),
    );

    expect(
      rendu.maybeFindByTestId(Button, 'aller-donnee-manquante'),
    ).toBeNull();
  });
});

describe('erreurs dans l’onglet de l’action', () => {
  it('affiche l’échec d’un export dans l’onglet d’où il part (HUB-10)', async () => {
    const rm = documentCarte({
      id: 9,
      nom_fichier: '3732_RM_Martin.docx',
      type_code: 'RM',
      type_code_affiche: 'RM',
      origine: 'genere',
    });
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ intervenants: [{ ...ALICE, documents: [rm] }] }),
    );
    vi.mocked(lireRetribution).mockResolvedValue(fenetreRetribution(55, false));
    vi.mocked(exporterPdf).mockRejectedValue(
      erreurApi(CODE_EXTERNAL_SERVICE_UNAVAILABLE, {
        statut: 503,
        details: { service_libelle: 'Google Drive' },
      }),
    );

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'intervenants');
    // Le document s'y nomme par son seul code, qui porte le lien Drive.
    expect(
      onglet(rendu, 'intervenants').find(Link, avecTexte('RM')),
    ).toBeTruthy();
    expect(
      onglet(rendu, 'intervenants').maybeFind(
        Link,
        avecTexte('3732_RM_Martin.docx'),
      ),
    ).toBeNull();
    // Une pastille seule, le libellé en infobulle ; l'export passe par le menu « … ».
    expect(
      onglet(rendu, 'intervenants').find(Tooltip, avecTexte('Brouillon')),
    ).toBeTruthy();
    expect(
      onglet(rendu, 'intervenants').maybeFind(
        LoadingButton,
        avecTexte('Exporter'),
      ),
    ).toBeNull();
    rendu.findByTestId(Dropdown.ButtonItem, 'export-9').trigger('onClick');

    const titre = { title: 'Service externe indisponible' };
    await rendu.waitFor(() => onglet(rendu, 'intervenants').find(Alert, titre));
    expect(onglet(rendu, 'documents').maybeFind(Alert, titre)).toBeNull();
    expect(exporterPdf).toHaveBeenCalledWith(transactionDe(rendu), 9);
  });

  it('affiche l’échec d’un export dans l’onglet Trésorerie', async () => {
    // Le serveur ne génère aucune facture (§6.5) : la colonne PDF de l'onglet a tout de même
    // son alerte, comme celles des autres onglets.
    const facture = documentCarte({
      id: 8,
      nom_fichier: '3732_FA.pdf',
      type_code: 'FA',
      type_code_affiche: 'FA',
      origine: 'genere',
    });
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({ documents: documentsDe({ tresorerie: [facture] }) }),
    );
    vi.mocked(lireFrais).mockResolvedValue(FRAIS);
    vi.mocked(exporterPdf).mockRejectedValue(INDISPONIBLE);

    const rendu = await rendreEtude();
    choisirOnglet(rendu, 'tresorerie');
    onglet(rendu, 'tresorerie')
      .find(LoadingButton, avecTexte('Exporter'))
      .trigger('onClick');

    await rendu.waitFor(() =>
      onglet(rendu, 'tresorerie').find(Alert, TITRE_INDISPONIBLE),
    );
    expect(exporterPdf).toHaveBeenCalledWith(transactionDe(rendu), 8);
  });
});

describe('signature électronique (SIG-04, SIG-08, SIG-09)', () => {
  /** La CE générée de l'étude, avec la signature que le test lui donne. */
  function ceSignable(signature: SignatureDocument | null) {
    return documentCarte({ id: 7, origine: 'genere', signature });
  }

  function signature(
    surcharges: Partial<SignatureDocument> = {},
  ): SignatureDocument {
    return {
      statut: null,
      statut_libelle: null,
      signataires: [],
      motif_fin: null,
      lien_pdf_signe: null,
      actions: ['envoyer'],
      ...surcharges,
    };
  }

  const APERCU_PRET: ApercuSignature = {
    document_id: 7,
    envoyable: true,
    // Dans le désordre : la fenêtre les range par `ordre`.
    signataires: [
      {
        ordre: 2,
        role: 'signataire',
        role_libelle: 'Signataire',
        nom: 'Claire Client',
        email: 'claire@client.example',
        refus: null,
      },
      {
        ordre: 1,
        role: 'president',
        role_libelle: 'Président',
        nom: 'Paul Président',
        email: 'president@etic.example',
        refus: null,
      },
    ],
  };

  async function rendreAvec(document: DocumentCarte, surcharges = {}) {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        documents: documentsDe({ contractuels: [document] }),
        ...surcharges,
      }),
    );
    return rendreEtude();
  }

  const entree = (rendu: RenduCarte, action: string) =>
    rendu.maybeFindByTestId(Dropdown.ButtonItem, `signature-${action}-7`);
  const fenetre = (rendu: RenduCarte, action: string) =>
    rendu.find(Modal, { id: `etic-docs-signature-${action}-7` });

  it('ne propose que les actions servies par le serveur', async () => {
    const rendu = await rendreAvec(
      ceSignable(signature({ actions: ['annuler', 'relancer'] })),
    );

    expect(entree(rendu, 'envoyer')).toBeNull();
    expect(entree(rendu, 'relancer')?.text).toBe('Relancer les signataires');
    expect(entree(rendu, 'annuler')?.text).toBe('Annuler l’envoi en signature');
  });

  it('ne propose rien quand l’écriture est fermée', async () => {
    const rendu = await rendreAvec(ceSignable(signature()), {
      permissions: [],
    });

    expect(entree(rendu, 'envoyer')).toBeNull();
  });

  it('confirme l’envoi avec les signataires dans l’ordre, puis envoie', async () => {
    vi.mocked(apercevoirSignature).mockResolvedValue(APERCU_PRET);
    const envoye = ceSignable(
      signature({
        statut: 'envoye',
        statut_libelle: 'En attente des signatures',
        actions: ['relancer', 'annuler'],
      }),
    );
    vi.mocked(agirSignature).mockResolvedValue(
      contexteCarte({ documents: documentsDe({ contractuels: [envoye] }) }),
    );

    const rendu = await rendreAvec(ceSignable(signature()));
    expect(entree(rendu, 'envoyer')?.text).toBe('Envoyer en signature');
    fenetre(rendu, 'envoyer').trigger('onOpen');

    await rendu.waitFor(() =>
      fenetre(rendu, 'envoyer').find(Text, avecTexte('2. Signataire')),
    );
    expect(apercevoirSignature).toHaveBeenCalledWith(transactionDe(rendu), 7);
    const lignes = fenetre(rendu, 'envoyer')
      .findAll(Text)
      .map((noeud) => noeud.text);
    expect(lignes).toContain('Paul Président · president@etic.example');
    expect(lignes.indexOf('1. Président')).toBeLessThan(
      lignes.indexOf('2. Signataire'),
    );

    fenetre(rendu, 'envoyer')
      .find(LoadingButton, avecTexte('Envoyer'))
      .trigger('onClick');

    await vi.waitFor(() =>
      expect(rendu.mocks.actions.closeOverlay.calls).toContainEqual([
        'etic-docs-signature-envoyer-7',
      ]),
    );
    expect(agirSignature).toHaveBeenCalledWith(
      'envoyer',
      transactionDe(rendu),
      7,
    );
    // L'entrée reste tant que l'hôte n'a pas fermé la fenêtre : démontée ouverte, celle-ci
    // laisserait le voile de l'hôte sur la fiche.
    await vi.waitFor(() =>
      expect(
        fenetre(rendu, 'envoyer').find(LoadingButton, avecTexte('Envoyer'))
          .props.loading,
      ).toBe(false),
    );
    expect(entree(rendu, 'envoyer')).not.toBeNull();
    expect(entree(rendu, 'relancer')).toBeNull();

    fenetre(rendu, 'envoyer').trigger('onClose');
    await rendu.waitFor(() => expect(entree(rendu, 'relancer')).not.toBeNull());
  });

  it('montre le refus d’un signataire sans proposer l’envoi', async () => {
    vi.mocked(apercevoirSignature).mockResolvedValue({
      ...APERCU_PRET,
      envoyable: false,
      signataires: [
        APERCU_PRET.signataires[1],
        {
          ordre: 2,
          role: 'signataire',
          role_libelle: 'Signataire',
          nom: null,
          email: null,
          refus: 'Aucun contact « Signataire » n’est associé à la transaction.',
        },
      ],
    });

    const rendu = await rendreAvec(ceSignable(signature()));
    fenetre(rendu, 'envoyer').trigger('onOpen');

    // Le refus s'affiche dans une alerte rouge, titrée par le rang et le rôle du signataire.
    await rendu.waitFor(() =>
      fenetre(rendu, 'envoyer').find(Alert, { title: '2. Signataire' }),
    );
    const alerte = fenetre(rendu, 'envoyer').find(Alert, {
      title: '2. Signataire',
    });
    expect(alerte.props.variant).toBe('danger');
    expect(alerte.text).toContain(
      'Aucun contact « Signataire » n’est associé à la transaction.',
    );
    expect(
      fenetre(rendu, 'envoyer').maybeFind(LoadingButton, avecTexte('Envoyer')),
    ).toBeNull();
  });

  it('garde la fenêtre ouverte sur le refus du serveur, son message affiché', async () => {
    vi.mocked(apercevoirSignature).mockResolvedValue(APERCU_PRET);
    vi.mocked(agirSignature).mockRejectedValue(
      erreurApi(CODE_CONFLICT, {
        statut: 409,
        message: 'Le template ne porte pas l’emplacement des signatures.',
        details: { raison: 'emplacement_signature_absent' },
      }),
    );

    const rendu = await rendreAvec(ceSignable(signature()));
    fenetre(rendu, 'envoyer').trigger('onOpen');
    await rendu.waitFor(() =>
      fenetre(rendu, 'envoyer').find(LoadingButton, avecTexte('Envoyer')),
    );
    fenetre(rendu, 'envoyer')
      .find(LoadingButton, avecTexte('Envoyer'))
      .trigger('onClick');

    await rendu.waitFor(() =>
      expect(fenetre(rendu, 'envoyer').find(Alert).text ?? '').toContain(
        'Le template ne porte pas l’emplacement des signatures.',
      ),
    );
    expect(rendu.mocks.actions.closeOverlay.calls).not.toContainEqual([
      'etic-docs-signature-envoyer-7',
    ]);
  });

  it('confirme l’annulation avant de l’envoyer', async () => {
    vi.mocked(agirSignature).mockResolvedValue(
      contexteCarte({
        documents: documentsDe({ contractuels: [ceSignable(signature())] }),
      }),
    );
    const rendu = await rendreAvec(
      ceSignable(signature({ statut: 'envoye', actions: ['annuler'] })),
    );

    fenetre(rendu, 'annuler').trigger('onOpen');
    await rendu.waitFor(() =>
      fenetre(rendu, 'annuler').find(
        LoadingButton,
        avecTexte('Annuler l’envoi'),
      ),
    );
    expect(agirSignature).not.toHaveBeenCalled();
    fenetre(rendu, 'annuler')
      .find(LoadingButton, avecTexte('Annuler l’envoi'))
      .trigger('onClick');

    await vi.waitFor(() =>
      expect(agirSignature).toHaveBeenCalledWith(
        'annuler',
        transactionDe(rendu),
        7,
      ),
    );
    expect(agirSignature).toHaveBeenCalledTimes(1);
  });

  it('affiche le suivi sous le statut, le motif et le PDF signé', async () => {
    const rendu = await rendreAvec(
      ceSignable(
        signature({
          statut: 'refuse',
          statut_libelle: 'Refusé',
          motif_fin: 'Claire Client a refusé de signer.',
          lien_pdf_signe: 'https://drive.example/3732_CE_signe.pdf',
          actions: ['envoyer'],
          signataires: [
            {
              ordre: 2,
              role: 'signataire',
              role_libelle: 'Signataire',
              statut: 'refuse',
              statut_libelle: 'refusé',
              horodatage: null,
            },
            {
              ordre: 1,
              role: 'president',
              role_libelle: 'Président',
              statut: 'signe',
              statut_libelle: 'signé',
              horodatage: '2026-10-12T09:00:00Z',
            },
          ],
        }),
      ),
    );

    rendu.find(Text, avecTexte('Président : signé le 12/10/2026'));
    rendu.find(Text, avecTexte('Signataire : refusé'));
    rendu.find(Text, avecTexte('Refusé : Claire Client a refusé de signer.'));
    expect(rendu.find(Link, avecTexte('PDF signé')).props.href).toEqual({
      url: 'https://drive.example/3732_CE_signe.pdf',
      external: true,
    });
  });
});

describe('suppression d’un document non signé (HUB-13)', () => {
  const brouillon = documentCarte({ id: 7, supprimable: true });

  async function rendreAvec(document: DocumentCarte, surcharges = {}) {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        documents: documentsDe({ contractuels: [document] }),
        ...surcharges,
      }),
    );
    return rendreEtude();
  }

  const entree = (rendu: RenduCarte) =>
    rendu.maybeFindByTestId(Dropdown.ButtonItem, 'suppression-7');
  const fenetre = (rendu: RenduCarte) =>
    rendu.find(Modal, { id: 'etic-docs-suppression-7' });

  it('ne propose « Supprimer » que pour un document supprimable, écriture ouverte', async () => {
    expect(entree(await rendreAvec(brouillon))?.text).toBe('Supprimer');
    expect(
      entree(await rendreAvec(documentCarte({ id: 7, supprimable: false }))),
    ).toBeNull();
    expect(entree(await rendreAvec(brouillon, { permissions: [] }))).toBeNull();
  });

  it('confirme, supprime, referme la fenêtre puis retire la ligne', async () => {
    vi.mocked(supprimerDocument).mockResolvedValue(
      contexteCarte({ documents: documentsDe({ contractuels: [] }) }),
    );
    const rendu = await rendreAvec(brouillon);

    fenetre(rendu).trigger('onOpen');
    expect(supprimerDocument).not.toHaveBeenCalled();
    fenetre(rendu)
      .find(LoadingButton, avecTexte('Supprimer'))
      .trigger('onClick');

    await vi.waitFor(() =>
      expect(rendu.mocks.actions.closeOverlay.calls).toContainEqual([
        'etic-docs-suppression-7',
      ]),
    );
    expect(supprimerDocument).toHaveBeenCalledWith(transactionDe(rendu), 7);
    // La ligne reste tant que l'hôte n'a pas fermé la fenêtre : démontée ouverte, celle-ci
    // laisserait le voile de l'hôte sur la fiche.
    await vi.waitFor(() =>
      expect(
        fenetre(rendu).find(LoadingButton, avecTexte('Supprimer')).props
          .loading,
      ).toBe(false),
    );
    expect(entree(rendu)).not.toBeNull();

    fenetre(rendu).trigger('onClose');
    await rendu.waitFor(() => expect(entree(rendu)).toBeNull());
  });

  it('garde la fenêtre ouverte sur le refus du serveur', async () => {
    vi.mocked(supprimerDocument).mockRejectedValue(
      erreurApi(CODE_CONFLICT, {
        statut: 409,
        message:
          'Un document signé ne se supprime pas : corrigez-le par un avenant.',
        details: { raison: 'document_signe' },
      }),
    );
    const rendu = await rendreAvec(brouillon);

    fenetre(rendu).trigger('onOpen');
    fenetre(rendu)
      .find(LoadingButton, avecTexte('Supprimer'))
      .trigger('onClick');

    await rendu.waitFor(() =>
      expect(fenetre(rendu).find(Alert).text ?? '').toContain(
        'Un document signé ne se supprime pas',
      ),
    );
    expect(rendu.mocks.actions.closeOverlay.calls).not.toContainEqual([
      'etic-docs-suppression-7',
    ]);
  });

  it('donne le lien de l’admin quand seul l’admin peut supprimer', async () => {
    vi.mocked(supprimerDocument).mockRejectedValue(
      erreurApi(CODE_CONFLICT, {
        statut: 409,
        message: 'Seul un administrateur peut le supprimer, depuis l’admin.',
        details: { raison: 'numero_en_circulation' },
      }),
    );
    const rendu = await rendreAvec(brouillon, {
      lien_admin: 'https://docs.example/etudes/1',
    });

    fenetre(rendu).trigger('onOpen');
    fenetre(rendu)
      .find(LoadingButton, avecTexte('Supprimer'))
      .trigger('onClick');

    await rendu.waitFor(() =>
      expect(fenetre(rendu).find(Link).props.href).toEqual({
        url: 'https://docs.example/etudes/1',
        external: true,
      }),
    );
  });
});
