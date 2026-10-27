/**
 * Lecture de l'aperçu des documents, carte de la barre latérale, et liage de compte (AUTH-05).
 *
 * Un seul appel, à l'ouverture (`chargerResume`) : aucune scrutation, aucune écriture. La lecture
 * et le liage sont ceux de la carte d'étude (`hooks/useLectureCarte.ts`).
 */

import { chargerResume } from '../api/client.ts';
import type { ResumeCarte } from '../api/types.ts';
import { useLectureCarte, type EtatLecture } from '../hooks/useLectureCarte.ts';

export function useResumeCarte(
  hubspotDealId: string,
): EtatLecture<ResumeCarte> {
  // Aucune écriture : `appliquer` n'est pas exposé.
  return useLectureCarte(hubspotDealId, chargerResume);
}
