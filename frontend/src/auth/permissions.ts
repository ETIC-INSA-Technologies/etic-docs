/**
 * Droits applicatifs ETIC Docs (AUTH-02).
 *
 * ⚠️ AVERTISSEMENT AUX CONTRIBUTEURS FUTURS — À LIRE AVANT D'UTILISER CE MODULE
 * ---------------------------------------------------------------------------
 * Tout ce qui est fondé sur ces fonctions est **PUREMENT COSMÉTIQUE**. Masquer
 * un bouton n'interdit rien : c'est un confort d'affichage, pas un contrôle
 * d'accès. **LE SERVEUR FAIT AUTORITÉ, TOUJOURS** (ARCHITECTURE.md §5.1) —
 * chaque endpoint est gardé par `require_permission` côté FastAPI et renvoie
 * 403 avec `details.required_permission`.
 *
 * Conséquences pratiques :
 *   • ne JAMAIS conditionner à `hasPermission` la sécurité d'une donnée : si
 *     une information ne doit pas être vue, elle ne doit pas être envoyée par
 *     l'API ;
 *   • une page gardée par `RequirePermission` doit malgré tout gérer un 403
 *     renvoyé par ses requêtes ;
 *   • n'introduire aucune permission « locale » qui n'existerait pas dans
 *     ETIC Members : les droits ne sont pas stockés côté ETIC Docs.
 */
import type { Me } from "../types/api";

/** Lecture seule. */
export const PERMISSION_READ = "eticdocs.read";
/** Lecture + toutes les actions d'écriture. */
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

/** Vrai si le principal détient AU MOINS UN des codes. Liste vide = aucun droit requis. */
export function hasAnyPermission(
  principal: PorteurDePermissions | null | undefined,
  codes: readonly string[],
): boolean {
  if (codes.length === 0) return true;
  return codes.some((code) => hasPermission(principal, code));
}

/** Libellé lisible d'un droit, pour les messages d'accès refusé. */
export function libellePermission(code: string): string {
  if (code === PERMISSION_MANAGE) return "administration (eticdocs.manage)";
  if (code === PERMISSION_READ) return "lecture (eticdocs.read)";
  return code;
}

export type { Me };
