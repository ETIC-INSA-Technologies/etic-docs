import { Button, EmptyState } from "@etic-insa/ui";
import type { ReactNode } from "react";

/** Vide d'une liste filtrée (R13) : distinct d'un vide réel, il propose de retirer les
 *  filtres. */
export function VideFiltres({
  titre,
  description,
  onReinitialiser,
}: {
  /** « Aucun document pour ces filtres ». */
  titre: string;
  description?: ReactNode;
  onReinitialiser: () => void;
}) {
  return (
    <EmptyState
      titre={titre}
      description={description}
      action={
        <Button variant="outline" onClick={onReinitialiser}>
          Réinitialiser les filtres
        </Button>
      }
    />
  );
}
