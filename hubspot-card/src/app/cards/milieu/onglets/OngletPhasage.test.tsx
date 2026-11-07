/**
 * Onglet « Analyse » : lancement depuis un document, « À compléter », « Ce qui change » et « Mis à
 * jour dans HubSpot », bouton « Appliquer » grisé, correction d'un seul élément, refus nommé.
 */

import {
  Accordion,
  Alert,
  Button,
  Input,
  LoadingButton,
  StatusTag,
  Tag,
  Text,
  TextArea,
} from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { describe, expect, it, vi } from 'vitest';

import {
  ETAT_ANALYSE_INCOMPLETE,
  ETAT_ANALYSE_PRETE,
  type AnalysePhasage,
  type ApercuPhasage,
  type DocumentAnalysable,
  type ManquePhasage,
} from '../../api/types.ts';
import { FournisseurEtude } from '../../contexte/ContexteEtude.tsx';
import type { EtatPhasageCarte } from '../../hooks/usePhasage.ts';
import { erreurApi, valeurEtude } from '../../test-utils/fabriques.ts';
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

function rendre(phasage: EtatPhasageCarte) {
  const rendu = createRenderer('crm.record.tab');
  rendu.render(
    <FournisseurEtude valeur={valeurEtude()}>
      <OngletPhasage phasage={phasage} />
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
    expect(avertissements.map((tag) => tag.text)).toEqual(['!']);
    expect(textes(rendu)).toContain('Date de fin de l’étude');
    expect(textes(rendu)).toContain('28/02/2027 → 31/03/2027');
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
