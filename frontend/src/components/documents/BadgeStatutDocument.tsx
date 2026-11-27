import { StatusBadge } from "@etic-insa/ui";
import type { Document } from "../../types/api";
import { avancementSignature, TONS_STATUT_DOCUMENT } from "./presentation";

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

/** Statut d'une liste : le badge, puis sur la même ligne l'avancement de la signature. Si la
 *  colonne est masquée, l'avancement reste dans le tiroir : c'est voulu. */
export function CelluleStatutDocument({
  document,
}: {
  document: Pick<Document, "statut" | "statut_libelle" | "signature">;
}) {
  const avancement = avancementSignature(document.signature);
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <BadgeStatutDocument document={document} />
      {avancement &&
        (avancement.visuel === avancement.accessible ? (
          <span className="text-xs text-muted-foreground">{avancement.visuel}</span>
        ) : (
          <span className="text-xs text-muted-foreground" title={avancement.accessible}>
            <span className="sr-only">{avancement.accessible}</span>
            <span aria-hidden="true" className="tabular-nums">
              {avancement.visuel}
            </span>
          </span>
        ))}
    </span>
  );
}
