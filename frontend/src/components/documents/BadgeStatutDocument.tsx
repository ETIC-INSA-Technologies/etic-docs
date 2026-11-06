import { StatusBadge } from "@etic-insa/ui";
import type { Document } from "../../types/api";
import { TONS_STATUT_DOCUMENT } from "./presentation";

/** Statut d'un document (Brouillon, Envoyé, Signé), au ton de R7. */
export function BadgeStatutDocument({
  document,
}: {
  document: Pick<Document, "statut" | "statut_libelle">;
}) {
  return (
    <StatusBadge ton={TONS_STATUT_DOCUMENT[document.statut]}>{document.statut_libelle}</StatusBadge>
  );
}
