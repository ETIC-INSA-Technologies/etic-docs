import { AuthProvider } from "@etic-insa/auth";
import { QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { Outlet } from "react-router-dom";
import { PREFIXE_AUTH } from "../api/client";
import { creerQueryClient } from "../lib/queryClient";

/**
 * Racine de l'arborescence de routes : PROVIDERS uniquement, aucune interface.
 *
 * `AuthProvider` (`@etic-insa/auth`) est la source unique de l'identité : il
 * constate la session par `GET /api/v1/auth/me` (cookie httpOnly, illisible
 * par le navigateur). Un 401 signalé par le client HTTP (`api/client.ts`) y
 * efface la session ; `ProtectedRoute` renvoie alors vers `/login` en
 * mémorisant la page courante — une seule redirection, au seul endroit qui
 * garde les écrans.
 */
export function Root() {
  // Créé une seule fois par montage : un `new QueryClient()` en corps de rendu
  // reconstruirait le cache à chaque re-rendu et relancerait toutes les requêtes.
  const [queryClient] = useState(creerQueryClient);

  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider prefixe={PREFIXE_AUTH}>
        <Outlet />
      </AuthProvider>
    </QueryClientProvider>
  );
}
