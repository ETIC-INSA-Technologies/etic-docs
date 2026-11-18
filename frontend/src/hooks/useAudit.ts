import { queryOptions, useQuery } from "@tanstack/react-query";
import { listerActeursAudit, listerEvenementsAudit } from "../api/audit";
import type { ErreurApi } from "@etic-insa/auth";
import type { ActeurAudit, ParamsAudit } from "../types/api";
import { useListePaginee } from "./useListePaginee";

const clesAudit = {
  liste: () => ["audit", "liste"] as const,
  acteurs: () => ["audit", "acteurs"] as const,
};

/** NFR-04 — consultation réservée à `manage`, LECTURE SEULE : il n'existe
 *  volontairement aucun hook de mutation sur le journal d'audit. */
export function useAudit(filtres: ParamsAudit) {
  return useListePaginee(clesAudit.liste(), filtres, listerEvenementsAudit);
}

/** Auteurs présents au journal (filtre « Auteur ») : la liste change peu. */
export function optionsActeursAudit() {
  return queryOptions<ActeurAudit[], ErreurApi>({
    queryKey: clesAudit.acteurs(),
    queryFn: ({ signal }) => listerActeursAudit(signal),
    staleTime: 5 * 60_000,
  });
}

/** Nomme l'auteur choisi par l'URL. */
export function useActeursAudit({ actif }: { actif: boolean }) {
  return useQuery({ ...optionsActeursAudit(), enabled: actif });
}
