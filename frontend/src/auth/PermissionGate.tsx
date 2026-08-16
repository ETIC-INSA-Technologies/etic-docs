import type { ReactNode } from "react";
import { useAuth } from "./context";
import { hasAnyPermission } from "./permissions";

/**
 * Garde de FRAGMENT (ARCHITECTURE.md §8) : masque un bouton, une colonne, une
 * action.
 *
 * ⚠️ COSMÉTIQUE, exactement comme `RequirePermission`. Masquer un bouton
 * n'empêche personne d'appeler l'API : la seule protection réelle est le 403
 * du serveur. Corollaire : ne jamais placer ici une donnée sensible en pariant
 * qu'elle ne sera pas rendue — si elle ne doit pas être vue, l'API ne doit pas
 * l'envoyer.
 */
export function PermissionGate({
  anyOf,
  children,
  sinon = null,
}: {
  anyOf: readonly string[];
  children: ReactNode;
  /** Contenu de repli — souvent un texte expliquant pourquoi l'action manque. */
  sinon?: ReactNode;
}) {
  const { me } = useAuth();
  return <>{hasAnyPermission(me, anyOf) ? children : sinon}</>;
}
