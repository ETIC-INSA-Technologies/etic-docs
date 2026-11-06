import { SessionRequise } from "@etic-insa/auth";
import { CenteredScreen, ErrorBanner, Loading } from "@etic-insa/ui";
import { Navigate, Outlet, useLocation } from "react-router-dom";

/**
 * Barrière d'authentification (AUTH-01) : aucun écran métier n'est rendu sans
 * session SSO valide (`SessionRequise` de `@etic-insa/auth`).
 *
 * Trois états distincts, jamais confondus — c'est ce qui évite le « spinner
 * infini » quand le backend est à terre (NFR-06) :
 *   • session en cours de résolution → attente annoncée ;
 *   • résolution IMPOSSIBLE (réseau, 500) → bandeau d'erreur avec « Réessayer » ;
 *     surtout pas une redirection vers /login, qui ferait croire à une
 *     déconnexion alors que c'est le serveur qui ne répond pas ;
 *   • pas de session → /login, en mémorisant la page demandée.
 */
export function ProtectedRoute() {
  const location = useLocation();
  return (
    <SessionRequise
      chargement={
        <CenteredScreen>
          <Loading libelle="Vérification de la session…" />
        </CenteredScreen>
      }
      erreur={(erreur, reessayer) => (
        <CenteredScreen>
          <ErrorBanner className="w-full max-w-lg" erreur={erreur} onReessayer={reessayer} />
        </CenteredScreen>
      )}
      sansSession={
        <Navigate
          to="/login"
          replace
          state={{ retour: `${location.pathname}${location.search}` }}
        />
      }
    >
      <Outlet />
    </SessionRequise>
  );
}
