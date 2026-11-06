import { AuthProvider, CLE_ME, useAuth, type Me } from "@etic-insa/auth";
import {
  ErrorBannerProvider,
  LienProvider,
  PorteeStockageLocal,
  useThemeApplique,
} from "@etic-insa/ui";
import { QueryClientProvider, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Outlet } from "react-router-dom";
import { PREFIXE_AUTH } from "../api/client";
import { decrireErreurDocs } from "../lib/erreurs";
import { creerQueryClient } from "../lib/queryClient";
import { LienRouteur } from "./LienRouteur";

/**
 * Thème et stockage local de la personne connectée.
 *
 * Le thème vient du compte ETIC Members (`preferences.theme`), commun à toute la suite :
 * `useThemeApplique` le peint, le mémorise pour le premier rendu du prochain chargement
 * (`theme-boot.js`) et suit un changement fait dans un autre onglet. Tant que la session n'est
 * pas chargée, ou si ETIC Members n'a pas rendu les préférences, le thème mémorisé reste.
 * Le changement venu d'un autre onglet est recopié dans la session en cache, sans rappeler le
 * serveur : l'autre onglet l'a déjà enregistré.
 */
function PreferencesDuCompte({ children }: { children: ReactNode }) {
  const { me } = useAuth();
  const queryClient = useQueryClient();
  useThemeApplique(me?.preferences?.theme, (theme) => {
    queryClient.setQueryData<Me | null>(CLE_ME, (session) =>
      session ? { ...session, preferences: { theme } } : session,
    );
  });
  return <PorteeStockageLocal portee={me?.membre_id}>{children}</PorteeStockageLocal>;
}

/**
 * Racine de l'arborescence de routes : PROVIDERS uniquement, aucune interface.
 *
 * `AuthProvider` (`@etic-insa/auth`) est la source unique de l'identité : il
 * constate la session par `GET /api/v1/auth/me` (cookie httpOnly, illisible
 * par le navigateur). Un 401 signalé par le client HTTP (`api/client.ts`) y
 * efface la session ; `ProtectedRoute` renvoie alors vers `/login` en
 * mémorisant la page courante — une seule redirection, au seul endroit qui
 * garde les écrans.
 *
 * `LienProvider` donne le lien du routeur aux composants d'@etic-insa/ui : ils naviguent
 * sans recharger la page.
 */
export function Root() {
  // Créé une seule fois par montage : un `new QueryClient()` en corps de rendu
  // reconstruirait le cache à chaque re-rendu et relancerait toutes les requêtes.
  const [queryClient] = useState(creerQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider prefixe={PREFIXE_AUTH}>
        <ErrorBannerProvider masquerCode decrire={decrireErreurDocs}>
          <LienProvider lien={LienRouteur}>
            <PreferencesDuCompte>
              <Outlet />
            </PreferencesDuCompte>
          </LienProvider>
        </ErrorBannerProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}
