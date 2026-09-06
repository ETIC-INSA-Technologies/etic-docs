import { Navigate, useLocation } from "react-router-dom";
import { demarrerSso } from "../api/auth";
import { useAuth } from "../auth/context";
import { Button } from "../components/Button";
import { ErrorState } from "../components/ErrorState";
import { Skeleton } from "../components/Skeleton";

/**
 * Écran de connexion — SSO ETIC Members exclusivement (§4.2, AUTH-01).
 *
 * Il n'y a ni champ mot de passe, ni compte local, ni « mot de passe oublié » :
 * ETIC Members est l'unique source de vérité des identités. Ne rien ajouter ici
 * qui ressemble à une authentification locale.
 */
export function LoginPage() {
  const { me, chargement, erreur, rafraichir } = useAuth();
  const location = useLocation();
  const retour = (location.state as { retour?: string } | null)?.retour ?? "/documents";

  if (chargement) {
    return (
      <div className="mx-auto max-w-md p-8">
        <Skeleton lignes={3} />
      </div>
    );
  }

  // Déjà connecté : on ne laisse pas traîner un écran de login inutile.
  if (me) return <Navigate to={retour} replace />;

  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <div className="w-full max-w-md rounded-lg border border-line bg-surface p-8">
        <div className="flex items-center gap-2">
          <span className="size-3 rounded-full bg-accent" aria-hidden="true" />
          <h1 className="text-lg font-semibold text-ink">ETIC Docs — Administration</h1>
        </div>

        {erreur && (
          <div className="mt-4">
            <ErrorState erreur={erreur} onReessayer={rafraichir} compact />
          </div>
        )}

        <Button
          variante="primaire"
          className="mt-6 w-full"
          onClick={() => demarrerSso(retour)}
          data-testid="bouton-sso"
        >
          Se connecter avec ETIC Members
        </Button>
      </div>
    </div>
  );
}
