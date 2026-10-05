import { listerEvenementsAudit } from "../api/audit";
import type { ParamsAudit } from "../types/api";
import { useListePaginee } from "./useListePaginee";

const clesAudit = {
  liste: () => ["audit", "liste"] as const,
};

/** NFR-04 — consultation réservée à `manage`, LECTURE SEULE : il n'existe
 *  volontairement aucun hook de mutation sur le journal d'audit. */
export function useAudit(filtres: ParamsAudit) {
  return useListePaginee(clesAudit.liste(), filtres, listerEvenementsAudit);
}
