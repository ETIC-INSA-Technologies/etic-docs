import type { ReactNode } from "react";
import { EmptyState } from "./EmptyState";
import { ErrorState } from "./ErrorState";
import { Skeleton } from "./Skeleton";

/**
 * Enveloppe unique des trois états d'une requête serveur : CHARGEMENT / ERREUR
 * / VIDE, puis le contenu. Toutes les pages passent par ici, ce qui rend
 * l'exigence NFR-06 structurelle plutôt que déclarative : il n'existe aucun
 * chemin de rendu qui aboutisse à un écran blanc ou à un spinner sans issue.
 */
export function EtatRequete({
  chargement,
  erreur,
  vide,
  onReessayer,
  titreVide,
  descriptionVide,
  actionVide,
  lignesSquelette,
  children,
}: {
  chargement: boolean;
  erreur: unknown;
  vide: boolean;
  onReessayer?: () => void;
  titreVide: string;
  descriptionVide?: ReactNode;
  actionVide?: ReactNode;
  lignesSquelette?: number;
  children: ReactNode;
}) {
  // L'erreur prime sur le chargement : lors d'un `refetch` après échec, mieux
  // vaut garder le message visible que de faire clignoter un squelette.
  if (erreur) return <ErrorState erreur={erreur} onReessayer={onReessayer} />;
  if (chargement) return <Skeleton lignes={lignesSquelette} />;
  if (vide) {
    return <EmptyState titre={titreVide} description={descriptionVide} action={actionVide} />;
  }
  return <>{children}</>;
}
