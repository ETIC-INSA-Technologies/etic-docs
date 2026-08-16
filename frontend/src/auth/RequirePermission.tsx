import type { ReactNode } from "react";
import { EmptyState } from "../components/EmptyState";
import { useAuth } from "./context";
import { hasAnyPermission, libellePermission } from "./permissions";

/**
 * Garde de PAGE (ARCHITECTURE.md §8).
 *
 * ⚠️ COSMÉTIQUE. Le serveur fait autorité, toujours : chaque endpoint est gardé
 * par `require_permission` côté FastAPI. Ce composant évite d'afficher un écran
 * qui ne renverrait que des 403 — il ne protège RIEN. Ne jamais s'en servir
 * pour justifier l'absence d'une garde serveur.
 */
export function RequirePermission({
  anyOf,
  children,
}: {
  anyOf: readonly string[];
  children: ReactNode;
}) {
  const { me } = useAuth();

  if (hasAnyPermission(me, anyOf)) return <>{children}</>;

  return (
    <EmptyState
      titre="Accès non autorisé"
      description={
        <>
          Cette page requiert {anyOf.length > 1 ? "l'un des droits" : "le droit"}{" "}
          <strong>{anyOf.map(libellePermission).join(" ou ")}</strong>. Les droits sont attribués
          dans ETIC Members : rapprochez-vous d'un administrateur de l'association.
        </>
      }
    />
  );
}
