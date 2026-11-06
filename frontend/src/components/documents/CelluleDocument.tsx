/** Cellules d'une ligne de document, partagées par la liste des documents et l'onglet
 *  Documents de la fiche d'étude. */
import { Badge, DataTableCellLink } from "@etic-insa/ui";
import { ExternalLinkIcon } from "lucide-react";
import { libelleLivrableDesigne } from "../../lib/livrables";
import type { Document } from "../../types/api";
import { codeTypeDocument, resumeSignature } from "./presentation";

/** Titre de la ligne : le fichier, ouvert sur le Drive dans un nouvel onglet (INT-04 : le
 *  contenu n'est jamais servi par l'API, et l'interface ne fabrique aucune URL Drive). Dessous,
 *  la signature en une ligne ; son détail est dans le tiroir. */
export function CelluleDocument({ document }: { document: Document }) {
  const signature = resumeSignature(document.signature);
  return (
    <div className="flex min-w-48 flex-col gap-0.5">
      {document.lien_drive ? (
        <DataTableCellLink
          lien="a"
          href={document.lien_drive}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1.5 break-all"
        >
          {document.nom_fichier}
          <ExternalLinkIcon className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
          <span className="sr-only"> (ouvrir sur le Drive, nouvel onglet)</span>
        </DataTableCellLink>
      ) : (
        <span className="font-medium break-all">
          {document.nom_fichier}{" "}
          <span className="text-xs font-normal text-muted-foreground">(lien indisponible)</span>
        </span>
      )}
      {signature && <span className="text-xs text-muted-foreground">{signature}</span>}
    </div>
  );
}

/** Le membre qui a importé ou généré le fichier, nommé par ETIC Members ; un tiret quand aucun
 *  auteur n'est connu, ou que l'annuaire n'a pas répondu. */
export function CelluleAuteur({ document }: { document: Document }) {
  return document.cree_par_nom ? (
    <span className="whitespace-nowrap">{document.cree_par_nom}</span>
  ) : (
    <span className="text-muted-foreground">—</span>
  );
}

/** Code du type ; un document de livrable (PVFR, MET-20) dit aussi lequel : « L2 · Site », ou
 *  « Livrable retiré » quand il a quitté le JSON d'étude. */
export function CelluleTypeDocument({ document }: { document: Document }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <Badge variant="outline">{codeTypeDocument(document)}</Badge>
      {document.livrable && (
        <span className="text-xs text-muted-foreground">
          {libelleLivrableDesigne(document.livrable)}
        </span>
      )}
    </span>
  );
}
