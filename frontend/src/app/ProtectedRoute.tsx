import { SessionRequise } from "@etic-insa/auth";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { ErrorState } from "../components/ErrorState";
import { Skeleton } from "../components/Skeleton";

/**
 * Barrière d'authentification (AUTH-01) : aucun écran métier n'est rendu sans
 * session SSO valide (`SessionRequise` de `@etic-insa/auth`).
 *
 * Trois états distincts, jamais confondus — c'est ce qui évite le « spinner
 * infini » quand le backend est à terre (NFR-06) :
 *   • session en cours de résolution → squelette borné ;
 *   • résolution IMPOSSIBLE (réseau, 500) → état dégradé avec « Réessayer » ;
 *     surtout pas une redirection vers /login, qui ferait croire à une
 *     déconnexion alors que c'est le serveur qui ne répond pas ;
 *   • pas de session → /login, en mémorisant la page demandée.
 */
export function ProtectedRoute() {
  const location = useLocation();

  return (
    <SessionRequise
      chargement={
        <div className="mx-auto max-w-5xl p-8">
          <Skeleton lignes={5} />
        </div>
      }
      erreur={(erreur, reessayer) => (
        <div className="mx-auto max-w-2xl p-8">
          <ErrorState erreur={erreur} onReessayer={reessayer} />
        </div>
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
