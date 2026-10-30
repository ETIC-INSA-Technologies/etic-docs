import type { ReactNode } from "react";
import { libelleEtude } from "../../lib/etudes";
import type { Document } from "../../types/api";
import { CelluleIntervenant } from "./CelluleIntervenant";

/**
 * En-tête des boîtes de confirmation d'une action sur un document (`ModaleStatut`,
 * `ModaleSignature`) : fichier, étude et, pour un document intervenant, l'intervenant — dire de
 * qui il s'agit avant de confirmer évite d'agir sur le RM d'un autre. `children` : les lignes
 * propres à la boîte (`<dt>`/`<dd>`), à la suite.
 */
export function EnTeteDocument({
  document,
  children,
}: {
  document: Document;
  children?: ReactNode;
}) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5">
      <dt className="text-muted">Fichier</dt>
      <dd className="min-w-0 break-words font-medium">{document.nom_fichier}</dd>
      <dt className="text-muted">Étude</dt>
      <dd>{libelleEtude(document.etude_numero, document.etude_id)}</dd>
      {document.hubspot_contact_id && (
        <>
          <dt className="text-muted">Intervenant</dt>
          <dd>
            <CelluleIntervenant hubspotContactId={document.hubspot_contact_id} />
          </dd>
        </>
      )}
      {children}
    </dl>
  );
}
