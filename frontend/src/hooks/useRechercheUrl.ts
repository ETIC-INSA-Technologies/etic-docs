import { useEffect, useRef, useState } from "react";
import { useValeurDifferee } from "./useValeurDifferee";

/**
 * Champ de recherche libre dont la valeur vit dans l'URL, mais qui n'y est recopiée
 * qu'après une pause de frappe : l'URL — donc la requête serveur — ne change pas à chaque
 * caractère, et la saisie reste fluide.
 *
 * Retourne la saisie en cours et son setter, comme un `useState`. Si l'URL change d'ailleurs
 * (retour arrière, réinitialisation des filtres), la saisie suit ; si c'est la saisie qui
 * vient d'être recopiée dans l'URL, rien ne bouge — sans quoi une frappe rapide se ferait
 * écraser par la valeur recopiée 300 ms plus tôt.
 */
export function useRechercheUrl(valeurUrl: string, definir: (valeur: string) => void) {
  const [saisie, setSaisie] = useState(valeurUrl);
  const differee = useValeurDifferee(saisie.trim());

  const [derniereUrl, setDerniereUrl] = useState(valeurUrl);
  if (valeurUrl !== derniereUrl) {
    setDerniereUrl(valeurUrl);
    if (valeurUrl !== differee) setSaisie(valeurUrl);
  }

  // L'effet ne dépend QUE de la valeur différée : y ajouter l'URL le ferait se rejouer
  // quand elle change de l'extérieur, et il y recopierait alors la saisie périmée.
  const contexte = useRef({ valeurUrl, definir });
  contexte.current = { valeurUrl, definir };
  useEffect(() => {
    if (differee !== contexte.current.valeurUrl) contexte.current.definir(differee);
  }, [differee]);

  return [saisie, setSaisie] as const;
}
