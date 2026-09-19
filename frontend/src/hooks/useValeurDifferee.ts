import { useEffect, useState } from "react";

/** Valeur recopiée après un délai de silence : une recherche au clavier n'émet pas une
 *  requête par frappe, mais une par pause. */
export function useValeurDifferee<T>(valeur: T, delaiMs = 300): T {
  const [differee, setDifferee] = useState(valeur);
  useEffect(() => {
    const minuteur = setTimeout(() => setDifferee(valeur), delaiMs);
    return () => clearTimeout(minuteur);
  }, [valeur, delaiMs]);
  return differee;
}
