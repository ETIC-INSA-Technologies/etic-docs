import { useEffect } from "react";
import { Navigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../auth/context";
import { Button } from "../components/Button";
import { EmptyState } from "../components/EmptyState";
import { Skeleton } from "../components/Skeleton";

/**
 * Atterrissage après le SSO (AUTH-01).
 *
 * Le protocole se joue INTÉGRALEMENT côté backend : `GET /api/v1/auth/callback`
 * vérifie le `state`, échange le code contre un jeton par un appel
 * serveur-à-serveur, ouvre la session et pose le cookie httpOnly. Le code
 * d'autorisation et le jeton ne transitent donc jamais par ce composant — c'est
 * délibéré (ARCHITECTURE.md §5.1) : ne rien lire ici depuis l'URL, ne rien
 * stocker dans le navigateur.
 *
 * Le backend n'y renvoie qu'en cas d'échec (`?error=<code>`) : une connexion
 * réussie est redirigée directement vers le chemin demandé au login (`suivant`).
 * Atteinte sans erreur, la page constate la session et ouvre les documents.
 */
export function AuthCallbackPage() {
  const [params] = useSearchParams();
  const { me, chargement, rafraichir } = useAuth();

  const echec = params.get("error");

  useEffect(() => {
    if (!echec) rafraichir();
  }, [echec, rafraichir]);

  if (echec) {
    return (
      <div className="mx-auto max-w-lg p-8">
        <EmptyState
          titre="Connexion interrompue"
          description={
            <>
              L'authentification ETIC Members n'a pas abouti (<code>{echec}</code>). Aucune session
              n'a été ouverte.
            </>
          }
          action={
            <Button variante="primaire" onClick={() => globalThis.location.assign("/login")}>
              Revenir à la connexion
            </Button>
          }
        />
      </div>
    );
  }

  if (chargement) {
    return (
      <div className="mx-auto max-w-md p-8">
        <p className="mb-4 text-sm text-muted">Ouverture de la session…</p>
        <Skeleton lignes={2} />
      </div>
    );
  }

  return <Navigate to={me ? "/documents" : "/login"} replace />;
}
