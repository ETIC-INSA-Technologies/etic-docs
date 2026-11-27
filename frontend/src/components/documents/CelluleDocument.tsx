/** Cellules d'une ligne de document, partagées par la liste des documents et l'onglet
 *  Documents de la fiche d'étude. */
import { Badge, DataTableCellLink, EmptyValue } from "@etic-insa/ui";
import { libelleLivrableDesigne } from "../../lib/livrables";
import type { Document } from "../../types/api";
import { codeTypeDocument } from "./presentation";

/** Titre de la ligne : le fichier, ouvert sur le Drive dans un nouvel onglet (INT-04 : le
 *  contenu n'est jamais servi par l'API, et l'interface ne fabrique aucune URL Drive). Le nom
 *  seul : toutes les lignes ont la même hauteur, la signature est dans la cellule de statut. */
export function CelluleDocument({ document }: { document: Document }) {
  return (
    <div className="min-w-48">
      {document.lien_drive ? (
        <DataTableCellLink
          href={document.lien_drive}
          externe
          libelleExterne="ouvrir sur le Drive, nouvel onglet"
          className="break-all"
        >
          {document.nom_fichier}
        </DataTableCellLink>
      ) : (
        <span className="font-medium break-all">
          {document.nom_fichier}{" "}
          <span className="text-xs font-normal text-muted-foreground">(lien indisponible)</span>
        </span>
      )}
    </div>
  );
}

/** Le membre qui a importé ou généré le fichier, nommé par ETIC Members ; un tiret quand aucun
 *  auteur n'est connu, ou que l'annuaire n'a pas répondu. */
export function CelluleAuteur({ document }: { document: Document }) {
  return document.cree_par_nom ? (
    <span className="whitespace-nowrap">{document.cree_par_nom}</span>
  ) : (
    <EmptyValue />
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
