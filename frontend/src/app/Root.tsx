import { QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { Outlet } from "react-router-dom";
import { AuthProvider } from "../auth/AuthProvider";
import { creerQueryClient } from "../lib/queryClient";

/**
 * Racine de l'arborescence de routes : PROVIDERS uniquement, aucune interface.
 *
 * `AuthProvider` est monté ici, donc SOUS le routeur : il peut utiliser
 * `useNavigate` pour traduire un 401 en retour vers `/login`, ce qui serait
 * impossible s'il enveloppait le `RouterProvider`.
 */
export function Root() {
  // Créé une seule fois par montage : un `new QueryClient()` en corps de rendu
  // reconstruirait le cache à chaque re-rendu et relancerait toutes les requêtes.
  const [queryClient] = useState(creerQueryClient);

  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <Outlet />
      </AuthProvider>
    </QueryClientProvider>
  );
}
