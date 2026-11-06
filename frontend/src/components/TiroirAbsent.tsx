import { EmptyState, SheetHeader, SheetTitle, Skeleton } from "@etic-insa/ui";
import { SearchXIcon } from "lucide-react";

/**
 * Contenu d'un tiroir piloté par l'URL dont l'élément n'est pas (encore) là, le même pour
 * tous (`useTiroirUrl`) : `undefined`, il se charge ; `null`, il est introuvable — le tiroir
 * le dit, et sa croix « Fermer » retire le paramètre de l'URL.
 */
export function TiroirAbsent({
  etat,
  titre,
  message,
  description,
}: {
  etat: null | undefined;
  /** Titre du tiroir introuvable : « Document introuvable ». */
  titre: string;
  /** Ce qui manque : « Ce document n'est pas dans la liste affichée ». */
  message: string;
  /** Pourquoi, et comment le retrouver. */
  description: string;
}) {
  if (etat === undefined) {
    return (
      <>
        <SheetHeader>
          <SheetTitle>Chargement…</SheetTitle>
        </SheetHeader>
        <div className="flex flex-col gap-3 px-4">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-24 w-full" />
        </div>
      </>
    );
  }
  return (
    <>
      <SheetHeader>
        <SheetTitle>{titre}</SheetTitle>
      </SheetHeader>
      <div className="px-4">
        <EmptyState icone={SearchXIcon} titre={message} description={description} />
      </div>
    </>
  );
}
