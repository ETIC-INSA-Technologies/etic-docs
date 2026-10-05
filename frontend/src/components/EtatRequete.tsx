import type { ReactNode } from "react";
import { EmptyState } from "./EmptyState";
import { ErrorState } from "./ErrorState";
import { Skeleton } from "./Skeleton";

/** L'état VIDE et son message vont ensemble : une requête qui ne peut pas revenir vide (un
 *  objet, pas une liste) n'en déclare aucun. */
type PropsVide =
  | { vide: boolean; titreVide: string; descriptionVide?: ReactNode; actionVide?: ReactNode }
  | { vide?: never; titreVide?: never; descriptionVide?: never; actionVide?: never };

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
  onReessayer?: () => void;
  lignesSquelette?: number;
  children: ReactNode;
} & PropsVide) {
  // L'erreur prime sur le chargement : lors d'un `refetch` après échec, mieux
  // vaut garder le message visible que de faire clignoter un squelette.
  if (erreur) return <ErrorState erreur={erreur} onReessayer={onReessayer} />;
  if (chargement) return <Skeleton lignes={lignesSquelette} />;
  if (vide) {
    return <EmptyState titre={titreVide} description={descriptionVide} action={actionVide} />;
  }
  return <>{children}</>;
}
