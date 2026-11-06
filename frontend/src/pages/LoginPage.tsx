import { lireErreurConnexion, useAuth } from "@etic-insa/auth";
import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CenteredScreen,
  ErrorBanner,
  Loading,
  useDocumentTitle,
} from "@etic-insa/ui";
import { Navigate, useLocation } from "react-router-dom";
import { LogoEtic } from "../components/Logo";

/**
 * Écran de connexion — SSO ETIC Members exclusivement (§4.2, AUTH-01), sur le modèle de la
 * page de connexion d'ETIC Members.
 *
 * Il n'y a ni champ mot de passe, ni compte local, ni « mot de passe oublié » :
 * ETIC Members est l'unique source de vérité des identités. Ne rien ajouter ici
 * qui ressemble à une authentification locale.
 *
 * Un échec du SSO revient ici avec `?erreur=<code>` (backend `etic_auth`) : seul
 * le code transite par l'URL, le texte est rédigé par `lireErreurConnexion`, et seul ce texte
 * s'affiche. Après une déconnexion, l'écran attend le clic : relancer le SSO tout seul
 * reconnecterait aussitôt, la session ETIC Members étant toujours ouverte.
 */
export function LoginPage() {
  const { me, chargement, erreur, rafraichir, seConnecter } = useAuth();
  const location = useLocation();
  const retour = (location.state as { retour?: string } | null)?.retour ?? "/";
  const echec = lireErreurConnexion(location.search);
  useDocumentTitle("Connexion | ETIC Docs");

  // Déjà connecté : on ne laisse pas traîner un écran de connexion inutile.
  if (me) return <Navigate to={retour} replace />;

  return (
    <CenteredScreen>
      <Card className="w-full max-w-md gap-6 [--card-spacing:--spacing(5)] sm:[--card-spacing:--spacing(6)]">
        <CardHeader>
          {/* On arrive ici sans session, souvent depuis un lien : le logo de l'association
              situe la maison avant l'application. Large, il équilibre en haut à droite le
              bloc de titre, comme sur la connexion d'ETIC Members. */}
          <div className="flex items-start justify-between gap-4">
            <div className="flex flex-col gap-1">
              <h1 className="text-2xl font-semibold tracking-tight">ETIC Docs</h1>
              <CardDescription>Interface d'administration</CardDescription>
            </div>
            <LogoEtic className="h-10 w-auto shrink-0" />
          </div>
        </CardHeader>
        <CardContent className="flex flex-col gap-5">
          <ErrorBanner erreur={echec?.message} />
          <ErrorBanner erreur={erreur} onReessayer={rafraichir} />

          {chargement ? (
            // Pas de bouton tant que la session n'est pas constatée : il ferait repartir vers
            // ETIC Members une personne déjà connectée.
            <Loading libelle="Vérification de la session…" />
          ) : (
            <Button
              size="lg"
              className="h-11 w-full text-base"
              onClick={() => seConnecter(retour)}
              data-testid="bouton-sso"
            >
              Se connecter avec ETIC Members
            </Button>
          )}
        </CardContent>
      </Card>
    </CenteredScreen>
  );
}
