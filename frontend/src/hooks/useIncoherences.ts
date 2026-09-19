import { listerIncoherences } from "../api/incoherences";
import type { ParamsIncoherences } from "../types/api";
import { useListePaginee } from "./useListePaginee";

export function useIncoherences(filtres: ParamsIncoherences) {
  return useListePaginee("incoherences", filtres, listerIncoherences);
}
