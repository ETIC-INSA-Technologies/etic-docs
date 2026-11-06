/**
 * Droits applicatifs ETIC Docs (AUTH-02, AUTH-08).
 *
 * ⚠️ Tout ce qui est fondé sur ces droits côté navigateur est **PUREMENT
 * COSMÉTIQUE** (`aPermission`, `SiPermission` de `@etic-insa/auth`). Choisir
 * l'écran à rendre n'interdit rien : **LE SERVEUR FAIT AUTORITÉ, TOUJOURS**
 * (ARCHITECTURE.md §5.1) — chaque endpoint de l'admin est gardé par
 * `require_permission` côté FastAPI et renvoie 403 avec
 * `details.required_permission`.
 *
 * L'admin est réservée à `eticdocs.manage` : un membre qui ne le détient pas
 * ne voit que sa page de profil (`app/AccesAdmin.tsx`). Les écrans n'ont donc
 * AUCUNE variante lecture seule, et ne doivent pas en réintroduire. Les droits
 * sont attribués dans ETIC Members, jamais stockés côté ETIC Docs.
 *
 * Trois droits cumulatifs : `manage` ⇒ `write` ⇒ `read`. Le serveur sert la
 * liste DÉJÀ DÉVELOPPÉE (`/auth/me`) : rien n'est à déduire ici.
 */

/** Lecture seule, depuis la carte HubSpot. N'ouvre pas l'admin. */
export const PERMISSION_READ = "eticdocs.read";
/** Lecture + actions d'écriture de la carte HubSpot. N'ouvre pas l'admin. */
export const PERMISSION_WRITE = "eticdocs.write";
/** Utilisation + administration ; seul droit qui ouvre l'admin. */
export const PERMISSION_MANAGE = "eticdocs.manage";

/** Libellé d'un droit, pour la page de profil : le nom du droit, sans son code. Un code
 *  inconnu (droit ajouté dans ETIC Members après cette version) s'affiche tel quel. */
export function libellePermission(code: string): string {
  if (code === PERMISSION_MANAGE) return "Administration";
  if (code === PERMISSION_WRITE) return "Utilisation";
  if (code === PERMISSION_READ) return "Lecture";
  return code;
}
