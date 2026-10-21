/**
 * Fabriques des tests de la carte : un test lisible ne construit pas ses réponses à la main. Chaque
 * fabrique rend un objet complet et valide, que le test surcharge sur ce qui le concerne.
 */

import { ErreurApi } from '../api/client.ts';
import type { ContexteCarte, EtatPhasage } from '../api/types.ts';
import { PERMISSION_WRITE } from '../config.ts';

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
    correction: null,
    documents: {
      commerciaux: [],
      contractuels: [],
      tresorerie: [],
      autres: [],
      total: 0,
      tronque: false,
    },
    types_generables: [],
    avertissements: [],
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
    ...surcharges,
  });
}

/** État de phasage d'une étude qui n'en a encore reçu aucun. */
export function etatPhasageVide(): EtatPhasage {
  return { analyse: null, phasage_attendu: true, depot_possible: true };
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
