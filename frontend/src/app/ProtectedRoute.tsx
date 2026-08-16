import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth/context";
import { Button } from "../components/Button";
import { ErrorState } from "../components/ErrorState";
import { Skeleton } from "../components/Skeleton";

/**
 * Barrière d'authentification (AUTH-01) : aucun écran métier n'est rendu sans
 * session SSO valide.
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
  const { me, chargement, erreur, rafraichir } = useAuth();
  const location = useLocation();

  if (chargement) {
    return (
      <div className="mx-auto max-w-5xl p-8">
        <Skeleton lignes={5} />
      </div>
    );
  }

  if (erreur) {
    return (
      <div className="mx-auto max-w-2xl space-y-4 p-8">
        <ErrorState erreur={erreur} onReessayer={rafraichir} />
        <Button variante="secondaire" onClick={rafraichir}>
          Réessayer la connexion
        </Button>
      </div>
    );
  }

  if (!me) {
    return (
      <Navigate
        to="/login"
        replace
        state={{ retour: `${location.pathname}${location.search}` }}
      />
    );
  }

  return <Outlet />;
}
