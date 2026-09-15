/**
 * Droits applicatifs ETIC Docs (AUTH-02, AUTH-08).
 *
 * ⚠️ AVERTISSEMENT AUX CONTRIBUTEURS FUTURS — À LIRE AVANT D'UTILISER CE MODULE
 * ---------------------------------------------------------------------------
 * Tout ce qui est fondé sur ces fonctions est **PUREMENT COSMÉTIQUE**. Choisir
 * l'écran à rendre n'interdit rien : c'est un confort d'affichage, pas un
 * contrôle d'accès. **LE SERVEUR FAIT AUTORITÉ, TOUJOURS** (ARCHITECTURE.md
 * §5.1) — chaque endpoint de l'admin est gardé par `require_permission` côté
 * FastAPI et renvoie 403 avec `details.required_permission`.
 *
 * L'admin est réservée à `eticdocs.manage` : un membre qui ne le détient pas
 * ne voit que sa page de profil (`app/AccesAdmin.tsx`). Les écrans n'ont donc
 * AUCUNE variante lecture seule, et ne doivent pas en réintroduire.
 *
 * Conséquences pratiques :
 *   • ne JAMAIS conditionner à ces fonctions la sécurité d'une donnée : si une
 *     information ne doit pas être vue, elle ne doit pas être envoyée par l'API ;
 *   • une page doit malgré tout gérer un 403 renvoyé par ses requêtes — un
 *     droit retiré dans ETIC Members l'est dès la requête suivante ;
 *   • n'introduire aucune permission « locale » qui n'existerait pas dans
 *     ETIC Members : les droits ne sont pas stockés côté ETIC Docs.
 */
import type { Me } from "../types/api";

/*
 * Trois droits cumulatifs : `manage` ⇒ `write` ⇒ `read`. Le serveur sert la
 * liste DÉJÀ DÉVELOPPÉE (`/auth/me`) : un `manage` y porte aussi `write` et
 * `read`, et rien n'est à déduire ici.
 */

/** Lecture seule, depuis la carte HubSpot. N'ouvre pas l'admin. */
export const PERMISSION_READ = "eticdocs.read";
/** Lecture + actions d'écriture de la carte HubSpot. N'ouvre pas l'admin. */
export const PERMISSION_WRITE = "eticdocs.write";
/** Utilisation + administration ; seul droit qui ouvre l'admin. */
export const PERMISSION_MANAGE = "eticdocs.manage";

/**
 * Forme minimale attendue — permet de tester la fonction sans construire un
 * `Me` complet.
 *
 * `permissions` est OPTIONNEL, comme au contrat (`MeOut.permissions` a un
 * `default_factory` et n'apparaît donc pas dans le `required` de l'OpenAPI).
 * Un principal sans liste de permissions vaut « aucun droit », jamais « tous ».
 */
export interface PorteurDePermissions {
  permissions?: readonly string[];
  is_superadmin: boolean;
}

/**
 * Vrai si le principal détient `code`.
 *
 * Le superadministrateur est traité par son drapeau : côté ETIC Members, ses
 * permissions arrivent DÉJÀ DÉVELOPPÉES dans la liste et le wildcard `*`
 * n'apparaît jamais (ARCHITECTURE.md §5.1). On ne teste donc volontairement
 * aucun joker ici : accepter `*` reviendrait à inventer une règle que le
 * serveur n'applique pas.
 *
 * Un membre sans aucun droit ETIC Docs (`permissions: []`) est un cas NORMAL :
 * tout membre actif peut ouvrir une session, l'identité ne confère aucun droit.
 */
export function hasPermission(
  principal: PorteurDePermissions | null | undefined,
  code: string,
): boolean {
  if (!principal) return false;
  if (principal.is_superadmin) return true;
  return principal.permissions?.includes(code) ?? false;
}

/** Vrai si le principal a accès à l'admin — c'est-à-dire détient `eticdocs.manage`. */
export function peutAdministrer(principal: PorteurDePermissions | null | undefined): boolean {
  return hasPermission(principal, PERMISSION_MANAGE);
}

/** Libellé lisible d'un droit, pour la page de profil. */
export function libellePermission(code: string): string {
  if (code === PERMISSION_MANAGE) return "administration (eticdocs.manage)";
  if (code === PERMISSION_WRITE) return "utilisation (eticdocs.write)";
  if (code === PERMISSION_READ) return "lecture (eticdocs.read)";
  return code;
}

export type { Me };
