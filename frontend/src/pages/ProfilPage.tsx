import { emailDistinct, nomAffichage, useAuth } from "@etic-insa/auth";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CenteredScreen,
  ThemeMenu,
  useDocumentTitle,
} from "@etic-insa/ui";
import {
  PERMISSION_MANAGE,
  PERMISSION_READ,
  PERMISSION_WRITE,
  libellePermission,
} from "../auth/permissions";
import { LogoEticDocs } from "../components/Logo";

/** Préfixe des droits d'ETIC Docs : les autres codes éventuels ne concernent pas cette application. */
const PREFIXE_DROITS = "eticdocs.";

/**
 * Page de profil — tout ce que l'admin montre à un membre sans `eticdocs.manage`
 * (AUTH-08) : qu'il n'a pas accès à l'administration, où agir à la place, qui est connecté,
 * avec quels droits, et de quoi se déconnecter.
 *
 * Volontairement sans navigation ni appel à l'API au-delà de la session : ce
 * membre n'a accès à aucune donnée de l'admin, et le serveur le lui refuserait —
 * c'est lui qui fait autorité, cette page n'est qu'un écran d'orientation.
 */
export function ProfilPage() {
  const { me, aPermission, theme, changerTheme, deconnecter } = useAuth();
  useDocumentTitle("Accès réservé | ETIC Docs");
  const email = emailDistinct(me);
  const droits = (me?.permissions ?? []).filter((code) => code.startsWith(PREFIXE_DROITS));
  const orientation = aPermission(PERMISSION_WRITE)
    ? "Les études se créent, se synchronisent et se consultent depuis la carte ETIC Docs de la transaction HubSpot."
    : aPermission(PERMISSION_READ)
      ? "Les études et leurs documents se consultent depuis la carte ETIC Docs de la transaction HubSpot."
      : null;

  return (
    <CenteredScreen>
      <Card className="w-full max-w-md gap-6 [--card-spacing:--spacing(5)] sm:[--card-spacing:--spacing(6)]">
        <CardHeader className="gap-2">
          <div className="flex items-center gap-2 text-sm font-medium text-muted-foreground">
            <LogoEticDocs className="size-5" />
            ETIC Docs
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">Pas d'accès à l'administration</h1>
          <CardDescription className="flex flex-col gap-2">
            <p>
              L'administration est réservée au droit {libellePermission(PERMISSION_MANAGE)}.
            </p>
            {orientation && <p>{orientation}</p>}
          </CardDescription>
        </CardHeader>

        <CardContent className="flex flex-col gap-4">
          <div className="min-w-0">
            <p className="font-medium break-words">{nomAffichage(me)}</p>
            {email && <p className="break-words text-muted-foreground">{email}</p>}
          </div>
          <div className="flex flex-col gap-2">
            <h2 className="font-medium">Droits ETIC Docs</h2>
            {droits.length === 0 ? (
              <p>Aucun droit ETIC Docs n'est attribué à ce compte.</p>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                {droits.map((code) => (
                  <Badge key={code} variant="outline">
                    {libellePermission(code)}
                  </Badge>
                ))}
              </div>
            )}
            <p className="text-muted-foreground">
              Les droits sont attribués dans ETIC Members : rapprochez-vous d'un administrateur de
              l'association.
            </p>
          </div>
        </CardContent>

        <CardFooter className="justify-between gap-2">
          <ThemeMenu valeur={theme} onValeurChange={changerTheme} side="top" />
          <Button variant="outline" onClick={() => void deconnecter()}>
            Se déconnecter
          </Button>
        </CardFooter>
      </Card>
    </CenteredScreen>
  );
}
