import { useAuth } from "../auth/context";
import { nomAffichage } from "../auth/nomAffichage";
import {
  PERMISSION_MANAGE,
  PERMISSION_READ,
  PERMISSION_WRITE,
  hasPermission,
  libellePermission,
} from "../auth/permissions";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";

/** Préfixe des droits d'ETIC Docs : les autres codes éventuels ne concernent pas cette application. */
const PREFIXE_DROITS = "eticdocs.";

/**
 * Page de profil — tout ce que l'admin montre à un membre sans `eticdocs.manage`
 * (AUTH-08) : qui est connecté, avec quels droits, et de quoi se déconnecter.
 *
 * Volontairement sans navigation ni appel à l'API au-delà de la session : ce
 * membre n'a accès à aucune donnée de l'admin, et le serveur le lui refuserait.
 */
export function ProfilPage() {
  const { me, logout } = useAuth();
  const libelle = nomAffichage(me);
  const droits = (me?.permissions ?? []).filter((code) => code.startsWith(PREFIXE_DROITS));
  const lecteur = hasPermission(me, PERMISSION_READ);
  const utilisateur = hasPermission(me, PERMISSION_WRITE);

  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <div className="w-full max-w-md rounded-lg border border-line bg-surface p-8">
        <div className="flex items-center gap-2">
          <span className="size-3 rounded-full bg-accent" aria-hidden="true" />
          <h1 className="text-lg font-semibold text-ink">ETIC Docs</h1>
        </div>

        <div className="mt-6">
          <p className="font-medium break-words text-ink">{libelle}</p>
          {/* L'e-mail n'est rappelé que s'il n'est pas déjà le libellé. */}
          {me?.email && me.email !== libelle && (
            <p className="mt-0.5 text-sm break-words text-muted">{me.email}</p>
          )}
        </div>

        <div className="mt-4">
          <h2 className="text-xs font-semibold tracking-wide text-muted uppercase">
            Droits ETIC Docs
          </h2>
          {droits.length === 0 ? (
            <p className="mt-1 text-sm text-ink">Aucun droit ETIC Docs n'est attribué à ce compte.</p>
          ) : (
            <div className="mt-1.5 flex flex-wrap gap-1">
              {droits.map((code) => (
                <Badge key={code} ton="info">
                  {libellePermission(code)}
                </Badge>
              ))}
            </div>
          )}
        </div>

        <div className="mt-6 space-y-2 text-sm text-muted">
          <p>
            L'administration d'ETIC Docs est réservée au droit{" "}
            <strong className="text-ink">{libellePermission(PERMISSION_MANAGE)}</strong>.
          </p>
          {utilisateur ? (
            <p>
              Les études se créent, se resynchronisent et se consultent depuis la fiche transaction
              HubSpot.
            </p>
          ) : (
            lecteur && (
              <p>Les études et leurs documents se consultent depuis la fiche transaction HubSpot.</p>
            )
          )}
          <p>
            Les droits sont attribués dans ETIC Members : rapprochez-vous d'un administrateur de
            l'association.
          </p>
        </div>

        <Button variante="secondaire" className="mt-6 w-full" onClick={() => void logout()}>
          Se déconnecter
        </Button>
      </div>
    </div>
  );
}
