import { DetailItem, DetailList } from "@etic-insa/ui";
import type { ReactNode } from "react";
import { libelleEtude } from "../../lib/etudes";
import type { Document } from "../../types/api";
import { CelluleIntervenant } from "./CelluleIntervenant";

/**
 * Ce sur quoi porte une confirmation : le fichier, son étude et, pour un document
 * d'intervenant, la personne — la nommer avant de confirmer évite d'agir sur le récapitulatif
 * de mission d'un autre. `children` : des `DetailItem` propres au dialogue, à la suite.
 */
export function RecapDocument({
  document,
  children,
}: {
  document: Document;
  children?: ReactNode;
}) {
  return (
    <DetailList disposition="pile">
      <DetailItem libelle="Fichier">
        <span className="break-words">{document.nom_fichier}</span>
      </DetailItem>
      <DetailItem libelle="Étude">
        {libelleEtude(document.etude_numero, document.etude_id)}
      </DetailItem>
      {document.hubspot_contact_id && (
        <DetailItem libelle="Intervenant">
          <CelluleIntervenant hubspotContactId={document.hubspot_contact_id} />
        </DetailItem>
      )}
      {children}
    </DetailList>
  );
}
