/**
 * Fabriques des tests de la carte : un test lisible ne construit pas ses réponses à la main. Chaque
 * fabrique rend un objet complet et valide, que le test surcharge sur ce qui le concerne.
 */

import { ErreurApi } from '../api/client.ts';
import type {
  ApercuGeneration,
  ContexteCarte,
  DocumentCarte,
  DocumentResume,
  EtatPhasage,
  ResumeCarte,
} from '../api/types.ts';
import { PERMISSION_WRITE } from '../config.ts';
import type { ValeurEtude } from '../contexte/ContexteEtude.tsx';

/** Contexte d'une étude sans document, ni intervenant, ni incohérence, servi à un compte `write`. */
export function contexteCarte(
  surcharges: Partial<ContexteCarte> = {},
): ContexteCarte {
  return {
    etude: { numero: '3732' },
    fraicheur: { sync_at: '2026-10-20T08:30:00Z' },
    intervenants: [],
    livrables: [],
    lien_admin: null,
    permissions: [PERMISSION_WRITE],
    incoherences: [],
    verification_montants: null,
    corrections: [],
    documents: {
      commerciaux: [],
      contractuels: [],
      tresorerie: [],
      autres: [],
      total: 0,
      tronque: false,
    },
    types_generables: [],
    phasage_attendu: true,
    contexte_manquant: false,
    canal_slack_disponible: false,
    verifie: true,
    avertissements: [],
    balises_non_remplacees: [],
    ...surcharges,
  };
}

/** Contexte d'une transaction rattachée à aucune étude (HUB-06). */
export function contexteSansEtude(
  surcharges: Partial<ContexteCarte> = {},
): ContexteCarte {
  return contexteCarte({
    etude: null,
    fraicheur: null,
    phasage_attendu: false,
    ...surcharges,
  });
}

/** Aperçu des documents d'une étude sans document (carte de la barre latérale). */
export function resumeCarte(
  surcharges: Partial<ResumeCarte> = {},
): ResumeCarte {
  return {
    etude: { numero: '3732' },
    documents: [],
    lien_phasage: null,
    ...surcharges,
  };
}

/** Document importé, brouillon, sans PDF ni avenant possible. */
export function documentCarte(
  surcharges: Partial<DocumentCarte> = {},
): DocumentCarte {
  return {
    id: 1,
    nom_fichier: '3732_CE.docx',
    type_code: 'CE',
    type_code_affiche: 'CE',
    statut: 'brouillon',
    statut_libelle: 'Brouillon',
    lien_drive: 'https://drive.example/3732_CE',
    lien_pdf: null,
    origine: 'importe',
    document_parent_id: null,
    rang_avenant: null,
    types_avenant_acceptes: [],
    types_avenant_possibles: [],
    signature: null,
    // Faux par défaut, pour qu'un menu « … » n'apparaisse que là où un test le demande.
    supprimable: false,
    ...surcharges,
  };
}

/** Document de l'aperçu (`GET /carte/resume`) : la CE brouillon importée de `documentCarte`. */
export function documentResume(
  surcharges: Partial<DocumentResume> = {},
): DocumentResume {
  const {
    id,
    statut,
    statut_libelle,
    lien_drive,
    lien_pdf,
    document_parent_id,
    rang_avenant,
  } = documentCarte();
  return {
    id,
    designation: 'CE',
    statut,
    statut_libelle,
    lien_drive,
    lien_pdf,
    document_parent_id,
    rang_avenant,
    cree_par_nom: null,
    ...surcharges,
  };
}

/**
 * Étude que lisent les onglets par `useEtude()` : un compte `write` sans incohérence. Les
 * fonctions ne font rien ; un test qui les observe les surcharge par des `vi.fn()`.
 */
export function valeurEtude(
  surcharges: Partial<ValeurEtude> = {},
): ValeurEtude {
  return {
    hubspotDealId: '123',
    portalId: 8632125,
    synchroOuverte: true,
    ecritureOuverte: true,
    generationOuverte: true,
    phasageOuvert: true,
    typesPour: () => [],
    nomsIntervenants: new Map(),
    appliquerContexte: () => undefined,
    rafraichirContexte: () => undefined,
    exporterPdf: () => undefined,
    exportPdfEnCours: null,
    erreurExport: null,
    agirSignature: () => Promise.resolve(null),
    supprimerDocument: () => Promise.resolve(null),
    rattacherLivrable: () => Promise.resolve(null),
    lienAdmin: null,
    ...surcharges,
  };
}

/** État de phasage d'une étude qui n'en a encore reçu aucun. */
export function etatPhasageVide(): EtatPhasage {
  return { analyse: null, depot_possible: true, documents_analysables: [] };
}

/** Aperçu de génération d'un récapitulatif de mission pour l'intervenant 101, sans demande. */
export function apercuGeneration(
  surcharges: Partial<ApercuGeneration> = {},
): ApercuGeneration {
  return {
    etude_id: 42,
    cible: {
      type_document_id: 5,
      hubspot_contact_id: '101',
      livrable_id: null,
      signataire_contact_id: null,
      document_parent_id: null,
    },
    type_document_id: 5,
    type_code: 'RM',
    type_code_affiche: 'RM',
    type_libelle: 'Récapitulatif de mission',
    famille: 'intervenant',
    famille_libelle: 'Intervenant',
    nom_fichier: '3732_RM',
    demandes: [],
    generation_possible: true,
    generation_forcable: false,
    donnees_manquantes: [],
    incoherences_ouvertes: [],
    regeneration: null,
    sources_indisponibles: [],
    ...surcharges,
  };
}

interface OptionsErreur {
  statut?: number;
  message?: string;
  details?: Record<string, unknown> | null;
}

/** Erreur telle que `api/client.ts` la lève, d'après l'enveloppe du backend. */
export function erreurApi(
  code: string,
  { statut = 400, message = '', details = null }: OptionsErreur = {},
): ErreurApi {
  return new ErreurApi(statut, code, message, details);
}

/** Réponse de `hubspot.fetch` portant un corps JSON (même signature que l'admin). */
export function reponseJson(corps: unknown, statut = 200): Response {
  return new Response(JSON.stringify(corps), {
    status: statut,
    headers: { 'content-type': 'application/json' },
  });
}

/** Enveloppe d'erreur du backend (ARCHITECTURE.md §3.3), forme exacte. */
export function reponseErreur(
  code: string,
  statut: number,
  {
    message = '',
    details = null,
  }: Pick<OptionsErreur, 'message' | 'details'> = {},
): Response {
  return reponseJson({ error: { code, message, details } }, statut);
}
