import { useEffect, useState } from "react";
import { useAuth } from "../auth/context";

/** Côté de la ligne survolée où une colonne glissée est déposée. */
export type CoteDepot = "avant" | "apres";

/** Disposition persistée : l'ordre complet des colonnes et celles qui sont affichées. */
export interface PreferencesColonnes {
  ordre: string[];
  visibles: string[];
}

function clesConnues(valeur: unknown, connues: Set<string>): string[] {
  if (!Array.isArray(valeur)) return [];
  return valeur.filter((cle): cle is string => typeof cle === "string" && connues.has(cle));
}

function charger(
  cleStockage: string,
  toutesCles: string[],
  visiblesParDefaut: string[],
): PreferencesColonnes {
  const connues = new Set(toutesCles);
  const defaut: PreferencesColonnes = { ordre: toutesCles, visibles: visiblesParDefaut };
  try {
    const brut = localStorage.getItem(cleStockage);
    if (!brut) return defaut;
    const lu = JSON.parse(brut) as unknown;
    if (!lu || typeof lu !== "object") return defaut;
    const p = lu as { ordre?: unknown; visibles?: unknown };
    const ordreConnu = clesConnues(p.ordre, connues);
    // Une colonne ajoutée dans une version ultérieure est absente de l'ordre stocké :
    // elle se range à la fin plutôt que de disparaître.
    const ordre = [...ordreConnu, ...toutesCles.filter((cle) => !ordreConnu.includes(cle))];
    const visibles = "visibles" in p ? clesConnues(p.visibles, connues) : visiblesParDefaut;
    return { ordre, visibles };
  } catch {
    return defaut;
  }
}

/**
 * Colonnes affichées et leur ordre, persistés dans `localStorage` pour que chaque liste
 * garde sa disposition d'une visite à l'autre. À associer au sélecteur de colonnes.
 *
 * La clé est préfixée par l'identifiant du membre : `localStorage` est propre au
 * navigateur, pas au compte, et sur un poste partagé deux personnes connectées l'une après
 * l'autre hériteraient sinon des colonnes de l'autre. Même règle qu'ETIC Members.
 */
export function useColonnes(cleStockage: string, toutesCles: string[], visiblesParDefaut: string[]) {
  const { me } = useAuth();
  // « anonyme » n'existe qu'avant la résolution de la session ; ces préférences ne sont
  // jamais réécrites sous la clé d'un membre, l'état étant rechargé au changement de clé.
  const cle = `${me?.membre_id ?? "anonyme"}:colonnes:${cleStockage}`;

  const [etat, setEtat] = useState(() => ({
    cle,
    preferences: charger(cle, toutesCles, visiblesParDefaut),
  }));

  // Connexion — ou changement de compte sans rechargement — : relire les préférences de ce
  // membre plutôt que reporter celles du précédent. Recalculé au rendu, pas dans un effet,
  // pour que le tout premier affichage soit déjà le bon.
  if (etat.cle !== cle) {
    setEtat({ cle, preferences: charger(cle, toutesCles, visiblesParDefaut) });
  }

  const preferences = etat.preferences;

  useEffect(() => {
    try {
      localStorage.setItem(cle, JSON.stringify(preferences));
    } catch {
      /* quota atteint ou navigation privée : la disposition vaut pour la session. */
    }
  }, [cle, preferences]);

  function modifier(transformer: (p: PreferencesColonnes) => PreferencesColonnes) {
    setEtat((s) => ({ ...s, preferences: transformer(s.preferences) }));
  }

  function basculer(colonne: string) {
    modifier((p) => ({
      ...p,
      visibles: p.visibles.includes(colonne)
        ? p.visibles.filter((cle) => cle !== colonne)
        : [...p.visibles, colonne],
    }));
  }

  /** Déplace `source` juste avant ou juste après `cible` (glisser-déposer). */
  function reordonner(source: string, cible: string, cote: CoteDepot) {
    modifier((p) => {
      if (source === cible) return p;
      const ordre = [...p.ordre];
      const depuis = ordre.indexOf(source);
      if (depuis === -1) return p;
      ordre.splice(depuis, 1);
      // La cible se cherche APRÈS le retrait, sinon l'index est décalé d'un cran quand la
      // colonne glissée était au-dessus.
      const vers = ordre.indexOf(cible);
      if (vers === -1) return p;
      ordre.splice(cote === "avant" ? vers : vers + 1, 0, source);
      return { ...p, ordre };
    });
  }

  return { preferences, basculer, reordonner };
}
