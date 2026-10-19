import type { TypeDocument } from "../../types/api";
import { Badge } from "../Badge";

/** « Référence » à côté d'un type de référence (une nature), rien pour un type libre. */
export function BadgeReference({ type }: { type: TypeDocument }) {
  return type.reference ? <Badge>Référence</Badge> : null;
}
