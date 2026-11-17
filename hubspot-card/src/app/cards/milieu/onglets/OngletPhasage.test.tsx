/**
 * Onglet « Analyse » : lancement depuis un document, « À compléter », « Ce qui change » et « Mis à
 * jour dans HubSpot », bouton « Appliquer » grisé, correction d'un seul élément, refus nommé ;
 * parcours réduit d'une convention cadre.
 */

import {
  Accordion,
  Alert,
  Button,
  Input,
  LoadingButton,
  LoadingSpinner,
  Select,
  StatusTag,
  Tag,
  Text,
  TextArea,
} from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { describe, expect, it, vi } from 'vitest';

import {
  ETAT_ANALYSE_APPLIQUEE,
  ETAT_ANALYSE_EN_COURS,
  ETAT_ANALYSE_INCOMPLETE,
  ETAT_ANALYSE_PRETE,
  type AnalysePhasage,
  type ApercuPhasage,
  type DocumentAnalysable,
  type ManquePhasage,
} from '../../api/types.ts';
import { FournisseurEtude } from '../../contexte/ContexteEtude.tsx';
import type { EtatPhasageCarte } from '../../hooks/usePhasage.ts';
import { parcoursAnalyse } from '../../phasage.ts';
import {
  contexteCarte,
  erreurApi,
  valeurEtude,
} from '../../test-utils/fabriques.ts';
import { avecTexte } from '../../test-utils/rendu.tsx';
import { OngletPhasage } from './OngletPhasage.tsx';

const MANQUE_BLOQUANT: ManquePhasage = {
  champ: 'phases[1].nb_jeh',
  raison: 'Le document ne donne pas le nombre de JEH.',
  bloquant: true,
  element_libelle: 'Phase 2 — nombre de JEH',
  cible: { type: 'phase', rang: 1 },
};

const MANQUE_FACULTATIF: ManquePhasage = {
  champ: 'livrables[0].format',
  raison: 'Le format du livrable n’est pas précisé.',
  bloquant: false,
  element_libelle: 'Livrable 1 — format',
  cible: { type: 'livrable', rang: 0 },
};

const MANQUE_SYNTHESE: ManquePhasage = {
  champ: 'synthese.objectifs',
  raison: 'Le document ne dit pas les objectifs.',
  bloquant: false,
  element_libelle: 'Synthèse — objectifs de l’étude',
  cible: { type: 'synthese', rang: null },
};

function phase(numero: number, nbJeh: number | null) {
  return {
    numero,
    titre: `Étape ${numero}`,
    description: null,
    nb_jeh: nbJeh,
    prix_jeh: null,
    semaine_debut: numero,
    semaine_fin: numero + 1,
    date_debut: null,
    date_fin: null,
    offerte: false,
    optionnelle: false,
  };
}

const BASE: AnalysePhasage = {
  id: 7,
  etude_id: 1,
  etat: ETAT_ANALYSE_INCOMPLETE,
  etat_libelle: 'Incomplète',
  fichier: 'CE.pdf',
  lien_drive: 'https://drive.google.com/open?id=ce',
  source: 'CE',
  source_libelle: 'Convention d’étude',
  document_id: 12,
  resultat: {
    synthese: { description: null, objectifs: null, limites: null },
    phases: [phase(1, 10), phase(2, null), phase(3, 8)],
    livrables: [],
    elements_client: [],
  },
  manques: [MANQUE_BLOQUANT, MANQUE_FACULTATIF],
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

const APERCU: ApercuPhasage = {
  synthese: { description: null, objectifs: null, limites: null },
  phases: [],
  livrables: [],
  elements_client: [],
  totaux: { prix_total: 0, nb_jeh_total: 0, jeh_par_intervenant: [] },
  type_client: null,
  changements: {
    differences: [
      {
        bloc: 'phases',
        libelle: 'Phases',
        ajoutes: [{ libelle: 'Phase 4 — Recette', champs: [] }],
        modifies: [
          {
            libelle: 'Phase 2 — Développement',
            champs: [
              {
                champ: 'prix_jeh',
                libelle: 'Prix du JEH',
                avant: '450,00 €',
                apres: '420,00 €',
              },
            ],
          },
        ],
        retires: [{ libelle: 'Phase 5 — Suivi', champs: [] }],
        inchanges: 3,
      },
    ],
    proprietes_hubspot: [
      {
        propriete: 'date_de_fin',
        libelle: 'Date de fin de l’étude',
        actuelle: '28/02/2027',
        nouvelle: '31/03/2027',
      },
      {
        propriete: 'garantie',
        libelle: 'Durée de la garantie (en mois)',
        actuelle: '1 mois',
        nouvelle: '3 mois',
      },
    ],
    avertissement_montant:
      'Le total imprimé (9 000 €) diffère du montant écrit (8 400 €).',
  },
};

const PRETE: AnalysePhasage = {
  ...BASE,
  etat: ETAT_ANALYSE_PRETE,
  etat_libelle: 'Prête',
  resultat: null,
  manques: [MANQUE_FACULTATIF],
  apercu: APERCU,
};

const DOCUMENT: DocumentAnalysable = {
  id: 12,
  nature: 'CE',
  nature_libelle: 'Convention d’étude',
  nom_fichier: 'CE E-2026-04',
  lien_drive: 'https://docs.google.com/document/d/ce',
  statut: 'brouillon',
  statut_libelle: 'Brouillon',
  created_at: '2026-10-19T10:00:00Z',
};

function etat(surcharges: Partial<EtatPhasageCarte> = {}): EtatPhasageCarte {
  return {
    chargement: false,
    analyse: BASE,
    depotPossible: false,
    documentsAnalysables: [],
    erreur: null,
    erreurAction: null,
    actionEnCours: null,
    suiviInterrompu: false,
    recharger: vi.fn(),
    ouvrirDepot: vi.fn(),
    reverifier: vi.fn(),
    repartir: vi.fn(),
    corriger: vi.fn(),
    analyserDocument: vi.fn(),
    completer: vi.fn(),
    reprendreDeZero: vi.fn(),
    appliquer: vi.fn(),
    ...surcharges,
  };
}

function rendre(phasage: EtatPhasageCarte, conventionCadre = false) {
  // Le parcours tel que la carte le choisit, depuis le contexte d'une étude CE ou CC.
  const parcours = parcoursAnalyse(
    contexteCarte({ phasage_attendu: !conventionCadre }),
  );
  const rendu = createRenderer('crm.record.tab');
  rendu.render(
    <FournisseurEtude valeur={valeurEtude()}>
      <OngletPhasage phasage={phasage} parcours={parcours} />
    </FournisseurEtude>,
  );
  return rendu;
}

const textes = (rendu: ReturnType<typeof rendre>) =>
  rendu.findAll(Text).map((texte) => texte.text);

describe('Onglet Analyse — À compléter (PHA-10)', () => {
  it('compte les manques et nomme chaque ligne par son élément', () => {
    const rendu = rendre(etat());

    expect(textes(rendu)).toContain('1 pour appliquer · 1 facultatif');
    expect(textes(rendu)).toContain('Phase 2 — nombre de JEH');
    // Les facultatifs sont repliés dans un seul accordéon.
    expect(
      rendu.findAll(Accordion).map((accordeon) => accordeon.props.title),
    ).toContain('1 facultatif');
  });

  it('grise « Appliquer » tant qu’un manque bloquant existe', () => {
    const rendu = rendre(etat());

    const appliquer = rendu.find(LoadingButton, avecTexte('Appliquer'));
    expect(appliquer.props.disabled).toBe(true);
  });

  it('avertit d’une phase à 0 € sans griser « Appliquer » (GEN-16)', () => {
    const message =
      'La phase 2 est à 0 € : si elle est gratuite, marquez-la offerte. Sinon, donnez ses JEH et son prix.';
    const rendu = rendre(
      etat({
        analyse: {
          ...PRETE,
          apercu: { ...APERCU, avertissement_phases_gratuites: message },
        },
      }),
    );

    const alerte = rendu.find(Alert, { title: 'Phase à 0 €' });
    expect(alerte.text).toContain(message);
    const appliquer = rendu.find(LoadingButton, avecTexte('Appliquer'));
    expect(appliquer.props.disabled).toBe(false);
  });

  it('laisse « Appliquer » ouvert quand seuls des facultatifs restent', () => {
    const rendu = rendre(etat({ analyse: PRETE }));

    const appliquer = rendu.find(LoadingButton, avecTexte('Appliquer'));
    expect(appliquer.props.disabled).toBe(false);
  });

  it('ouvre la correction de la seule phase du manque', () => {
    const rendu = rendre(etat());

    rendu.find(Button, avecTexte('Compléter')).trigger('onClick');

    // Un seul bloc de phase, celui de la phase 2, parmi trois dans le résultat.
    const titres = rendu
      .findAll(Input)
      .filter((champ) => champ.props.label === 'Titre');
    expect(titres).toHaveLength(1);
    expect(titres[0]?.props.value).toBe('Étape 2');
    expect(rendu.findAll(Button).map((bouton) => bouton.text)).not.toContain(
      'Ajouter une phase',
    );
  });

  it('ouvre la synthèse pré-remplie et l’envoie seule, un champ vide à null', () => {
    const phasage = etat({
      analyse: {
        ...BASE,
        resultat: {
          ...BASE.resultat!,
          synthese: {
            description: 'Refonte du site',
            objectifs: null,
            limites: 'Hors hébergement',
          },
        },
        manques: [MANQUE_SYNTHESE],
      },
    });
    const rendu = rendre(phasage);

    rendu.find(Button, avecTexte('Compléter')).trigger('onClick');
    const champ = (libelle: string) =>
      rendu.find(TextArea, (zone) => zone.props.label === libelle);
    expect(champ('Description').props.value).toBe('Refonte du site');
    champ('Objectifs').trigger('onInput', ' Doubler le trafic ' as never);
    champ('Limites').trigger('onInput', '' as never);
    rendu.find(LoadingButton, avecTexte('Enregistrer')).trigger('onClick');

    expect(phasage.corriger).toHaveBeenCalledWith({
      synthese: {
        description: 'Refonte du site',
        objectifs: 'Doubler le trafic',
        limites: null,
      },
    });
  });
});

describe('Onglet Analyse — ce que l’application change (PHA-09)', () => {
  it('montre « Ce qui change » avec ses étiquettes et ses valeurs avant → après', () => {
    const rendu = rendre(etat({ analyse: PRETE }));

    const etiquettes = rendu.findAll(Tag).map((tag) => tag.text);
    expect(etiquettes).toEqual(
      expect.arrayContaining(['Ajout', 'Modif', 'Retrait']),
    );
    expect(textes(rendu)).toContain('Prix du JEH : 450,00 € → 420,00 €');
    expect(textes(rendu)).toContain('3 sans changement');
  });

  it('marque chaque propriété HubSpot d’un avertissement jaune, puis dit l’écart du montant', () => {
    const rendu = rendre(etat({ analyse: PRETE }));

    const avertissements = rendu
      .findAll(Tag)
      .filter((tag) => tag.props.variant === 'warning');
    expect(avertissements.map((tag) => tag.text)).toEqual([
      '!',
      '!',
      'Sans livrable client',
      'Sans élément client',
    ]);
    expect(textes(rendu)).toContain('Date de fin de l’étude');
    expect(textes(rendu)).toContain('28/02/2027 → 31/03/2027');
    expect(textes(rendu)).toContain('Durée de la garantie (en mois)');
    expect(textes(rendu)).toContain('1 mois → 3 mois');
    expect(textes(rendu)).toContain(
      'Le total imprimé (9 000 €) diffère du montant écrit (8 400 €).',
    );
  });
});

describe('Onglet Analyse — lancer l’analyse d’un document (PHA-08)', () => {
  it('lance l’analyse du document choisi, sans reprise quand rien n’est ouvert', () => {
    const analyserDocument = vi.fn();
    const rendu = rendre(
      etat({
        analyse: null,
        depotPossible: true,
        documentsAnalysables: [DOCUMENT],
        analyserDocument,
      }),
    );

    expect(textes(rendu)).toContain('Convention d’étude');
    expect(rendu.find(StatusTag).text).toBe('Brouillon');
    rendu.find(LoadingButton, avecTexte('Analyser')).trigger('onClick');

    expect(analyserDocument).toHaveBeenCalledWith(12, false);
  });

  it('demande confirmation avant de remplacer une analyse ouverte, puis reprend', () => {
    const analyserDocument = vi.fn();
    const rendu = rendre(
      etat({ documentsAnalysables: [DOCUMENT], analyserDocument }),
    );

    rendu.find(LoadingButton, avecTexte('Analyser')).trigger('onClick');
    expect(analyserDocument).not.toHaveBeenCalled();

    rendu
      .find(LoadingButton, avecTexte('Confirmer et analyser'))
      .trigger('onClick');
    expect(analyserDocument).toHaveBeenCalledWith(12, true);
  });

  it('affiche la source de l’analyse', () => {
    const rendu = rendre(etat());

    expect(textes(rendu)).toContain('Source : CE ·');
  });

  it('dit le refus avec le message du serveur', () => {
    const message =
      'Ce document ne se lit pas : exportez-le en PDF et déposez-le.';
    const rendu = rendre(
      etat({
        documentsAnalysables: [DOCUMENT],
        erreurAction: erreurApi('invalid_request', {
          statut: 400,
          message,
          details: { raison: 'export_trop_volumineux' },
        }),
      }),
    );

    expect(
      rendu.findAll(Alert).some((alerte) => alerte.text?.includes(message)),
    ).toBe(true);
  });
});

const MANQUE_OBJECTIFS_CC: ManquePhasage = {
  champ: 'synthese.objectifs',
  raison: 'La convention cadre ne liste pas d’objectif.',
  bloquant: false,
  element_libelle: 'Synthèse — objectifs',
  cible: { type: 'synthese', rang: null },
};

const PRETE_CC: AnalysePhasage = {
  ...PRETE,
  fichier: 'CC.pdf',
  source: 'CC',
  source_libelle: 'Convention cadre',
  manques: [MANQUE_OBJECTIFS_CC],
  apercu: {
    ...APERCU,
    synthese: {
      description: 'Accompagner le client sur ses projets numériques.',
      objectifs: 'Auditer les outils\nPrototyper',
      limites: null,
    },
    type_client: 'entreprise',
    montants_hubspot: { message: null },
    changements: {
      differences: [
        {
          bloc: 'synthese',
          libelle: 'Synthèse',
          ajoutes: [],
          modifies: [],
          retires: [],
          inchanges: 1,
        },
      ],
      proprietes_hubspot: [
        {
          propriete: 'date_signature',
          libelle: 'Date de signature',
          actuelle: null,
          nouvelle: '02/03/2026',
        },
        {
          propriete: 'date_de_fin',
          libelle: 'Date de fin de l’étude',
          actuelle: null,
          nouvelle: '02/03/2029',
        },
      ],
    },
  },
};

describe('Onglet Analyse — convention cadre (§5.6)', () => {
  it('propose le dépôt de la convention cadre', () => {
    const rendu = rendre(etat({ analyse: null, depotPossible: true }), true);

    expect(rendu.findByTestId(LoadingButton, 'deposer-phasage').text).toBe(
      'Déposer la convention cadre',
    );
  });

  it('propose une nouvelle convention cadre une fois l’analyse close', () => {
    const rendu = rendre(
      etat({
        analyse: { ...PRETE_CC, etat: ETAT_ANALYSE_APPLIQUEE, apercu: null },
        depotPossible: true,
      }),
      true,
    );

    expect(rendu.findByTestId(LoadingButton, 'deposer-phasage').text).toBe(
      'Déposer une nouvelle convention cadre',
    );
  });

  it('dit l’analyse de la convention cadre en cours', () => {
    const rendu = rendre(
      etat({
        analyse: {
          ...PRETE_CC,
          etat: ETAT_ANALYSE_EN_COURS,
          apercu: null,
          manques: [],
        },
      }),
      true,
    );

    expect(rendu.find(LoadingSpinner).props.label).toBe(
      'Analyse de la convention cadre en cours…',
    );
  });

  it('montre la synthèse et le type de client, sans phase ni montant', () => {
    const rendu = rendre(etat({ analyse: PRETE_CC }), true);

    expect(textes(rendu)).toEqual(
      expect.arrayContaining([
        'Accompagner le client sur ses projets numériques.',
        'Auditer les outils',
        'Prototyper',
        'Entreprise',
        'Remplace la description, les objectifs et le type de client de l’étude.',
      ]),
    );
    const titres = rendu.findAll(Accordion).map((bloc) => bloc.props.title);
    expect(titres).not.toContain('Intervenants (0)');
    expect(titres).not.toContain('Phases (0)');
    expect(rendu.findAll(Tag).map((tag) => tag.text)).not.toContain('0 JEH');
    expect(rendu.maybeFindByTestId(Text, 'montants-application')).toBeNull();
    // Les deux dates posées dans HubSpot, marquées comme toute propriété mise à jour.
    expect(
      rendu
        .findAll(Tag)
        .filter((tag) => tag.props.variant === 'warning')
        .map((tag) => tag.text),
    ).toEqual(['!', '!']);
  });

  it('laisse « Appliquer » ouvert malgré un manque facultatif', () => {
    const rendu = rendre(etat({ analyse: PRETE_CC }), true);

    expect(
      rendu.findAll(Accordion).map((accordeon) => accordeon.props.title),
    ).toContain('1 facultatif');
    expect(
      rendu.find(LoadingButton, avecTexte('Appliquer')).props.disabled,
    ).toBe(false);
  });

  it('envoie la synthèse corrigée entière, objectifs ajoutés et retirés', async () => {
    const corriger = vi.fn();
    const rendu = rendre(etat({ analyse: PRETE_CC, corriger }), true);

    rendu
      .find(Button, avecTexte('Corriger la synthèse et le type de client'))
      .trigger('onClick');
    await rendu.waitFor(() =>
      rendu.find(TextArea, { name: 'correction-cc-description' }),
    );
    // Ouverte, la correction retient « Appliquer ».
    expect(
      rendu.find(LoadingButton, avecTexte('Appliquer')).props.disabled,
    ).toBe(true);
    expect(
      rendu.find(Input, { name: 'correction-cc-objectif-1' }).props.value,
    ).toBe('Prototyper');

    // `trigger` passe son argument au gestionnaire, mais le SDK le type comme le gestionnaire
    // lui-même : la valeur saisie doit être forcée.
    rendu
      .find(TextArea, { name: 'correction-cc-description' })
      .trigger('onInput', '  ' as never);
    rendu.findAll(Button, avecTexte('Retirer'))[0]?.trigger('onClick');
    rendu.find(Button, avecTexte('Ajouter un objectif')).trigger('onClick');
    await rendu.waitFor(() =>
      rendu.find(Input, { name: 'correction-cc-objectif-2' }),
    );
    // Un objectif vide bloque la correction ; un retour à la ligne collé devient une espace.
    const corrigerApercu = () =>
      rendu.findByTestId(LoadingButton, 'corriger-convention-cadre');
    expect(corrigerApercu().props.disabled).toBe(true);
    rendu
      .find(Input, { name: 'correction-cc-objectif-2' })
      .trigger('onInput', 'Former\nles équipes' as never);
    rendu
      .find(Select, { name: 'correction-cc-type-client' })
      .trigger('onChange', 'non_precise' as never);
    await rendu.waitFor(() =>
      expect(corrigerApercu().props.disabled).toBe(false),
    );

    corrigerApercu().trigger('onClick');

    expect(corriger).toHaveBeenCalledWith({
      convention_cadre: {
        description: null,
        objectifs: ['Prototyper', 'Former les équipes'],
        type_client: null,
      },
    });
  });

  it('complète la synthèse avec l’éditeur de la convention cadre', async () => {
    const corriger = vi.fn();
    const rendu = rendre(etat({ analyse: PRETE_CC, corriger }), true);

    rendu.find(Button, avecTexte('Compléter')).trigger('onClick');
    await rendu.waitFor(() =>
      rendu.findByTestId(LoadingButton, 'corriger-convention-cadre'),
    );
    rendu
      .findByTestId(LoadingButton, 'corriger-convention-cadre')
      .trigger('onClick');

    // Pas de `synthese`, que le serveur refuse sur une CC : la correction de la CC, entière.
    expect(corriger).toHaveBeenCalledWith({
      convention_cadre: {
        description: 'Accompagner le client sur ses projets numériques.',
        objectifs: ['Auditer les outils', 'Prototyper'],
        type_client: 'entreprise',
      },
    });
  });

  it('adapte l’exemple de « Préciser à Claude »', () => {
    const rendu = rendre(etat({ analyse: PRETE_CC }), true);

    expect(rendu.find(TextArea).props.placeholder).toBe(
      'Les objectifs sont ceux de l’article 1 : reprends-les un par un, sans les résumer.',
    );
  });
});
