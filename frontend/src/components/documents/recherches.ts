/** Recherche des champs qui désignent une étude (filtres, import) ; celle d'un intervenant est
 *  dans `ChampIntervenant`. */
import { listerEtudes } from "../../api/etudes";

/** Une étude désignée par son numéro et son titre (filtre, import). */
export interface EtudeDesignee {
  id: number;
  numero: string;
  titre?: string | null;
}

/** Études proposées : début de numéro ou fragment du nom de la transaction, les plus récentes
 *  d'abord. */
export function rechercherEtudes(texte: string, signal: AbortSignal): Promise<EtudeDesignee[]> {
  return listerEtudes(
    { recherche: texte.trim() || undefined, tri: "numero", sens: "desc", limit: 20 },
    signal,
  ).then((page) => page.items);
}
