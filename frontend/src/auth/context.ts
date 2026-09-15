import { createContext, use } from "react";
import type { ApiError } from "../api/client";
import type { Me } from "../types/api";

export interface AuthContextValeur {
  /** Identité de la session, ou `null` si non authentifié. */
  me: Me | null;
  /** Première résolution de la session en cours. */
  chargement: boolean;
  /** Échec de résolution de la session (réseau, backend indisponible…). */
  erreur: ApiError | null;
  estAuthentifie: boolean;
  isSuperadmin: boolean;
  /** Accès à l'admin (`eticdocs.manage`). ⚠️ COSMÉTIQUE — le serveur fait
   *  autorité. Voir `auth/permissions.ts`. */
  peutAdministrer: boolean;
  logout: () => Promise<void>;
  rafraichir: () => void;
}

export const AuthContext = createContext<AuthContextValeur | null>(null);

/** Clé de cache de la session. Vit ici — et non dans `AuthProvider.tsx` — pour
 *  qu'un fichier de composants n'exporte que des composants (Fast Refresh). */
export const CLE_ME = ["auth", "me"] as const;

export function useAuth(): AuthContextValeur {
  const valeur = use(AuthContext);
  if (!valeur) {
    throw new Error("useAuth() doit être appelé sous <AuthProvider> (voir app/Root.tsx).");
  }
  return valeur;
}
