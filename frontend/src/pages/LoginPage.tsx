import { lireErreurConnexion, useAuth } from "@etic-insa/auth";
import { Navigate, useLocation } from "react-router-dom";
import { Button } from "../components/Button";
import { ErrorState } from "../components/ErrorState";
import { LogoEtic } from "../components/Logo";
import { Skeleton } from "../components/Skeleton";

/**
 * Écran de connexion — SSO ETIC Members exclusivement (§4.2, AUTH-01).
 *
 * Il n'y a ni champ mot de passe, ni compte local, ni « mot de passe oublié » :
 * ETIC Members est l'unique source de vérité des identités. Ne rien ajouter ici
 * qui ressemble à une authentification locale.
 *
 * Un échec du SSO revient ici avec `?erreur=<code>` (backend `etic_auth`) : seul
 * le code transite par l'URL, le texte est rédigé par `lireErreurConnexion`.
 * Après une déconnexion, l'écran attend le clic : relancer le SSO tout seul
 * reconnecterait aussitôt, la session ETIC Members étant toujours ouverte.
 */
export function LoginPage() {
  const { me, chargement, erreur, rafraichir, seConnecter } = useAuth();
  const location = useLocation();
  const retour = (location.state as { retour?: string } | null)?.retour ?? "/documents";
  const echec = lireErreurConnexion(location.search);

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
        {/* Seul écran où c'est l'ASSOCIATION qui accueille, pas l'outil : on arrive ici
            sans session, souvent depuis un lien, et le logo d'ETIC situe la maison avant
            l'application. Ailleurs, c'est le logo d'ETIC Docs qui parle. */}
        <div className="flex flex-col items-center gap-4 text-center">
          <LogoEtic className="h-12 w-auto" />
          <h1 className="text-lg font-semibold text-ink">ETIC Docs — Administration</h1>
        </div>

        {echec && (
          <p
            role="alert"
            className="mt-4 rounded-md border border-warn/30 bg-warn/5 px-3 py-2 text-sm text-ink"
            data-testid="erreur-connexion"
          >
            {echec.message}
          </p>
        )}

        {erreur && (
          <div className="mt-4">
            <ErrorState erreur={erreur} onReessayer={rafraichir} compact />
          </div>
        )}

        <Button
          variante="primaire"
          className="mt-6 w-full"
          onClick={() => seConnecter(retour)}
          data-testid="bouton-sso"
        >
          Se connecter avec ETIC Members
        </Button>
      </div>
    </div>
  );
}
