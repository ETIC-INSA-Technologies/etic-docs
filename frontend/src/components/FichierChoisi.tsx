import { Button, formaterOctets } from "@etic-insa/ui";

/** Le fichier choisi dans une zone de dépôt (`FileDropZone`) : son nom, sa taille, et
 *  « Changer de fichier », qui rend la zone. */
export function FichierChoisi({
  fichier,
  desactive = false,
  onChanger,
}: {
  fichier: File;
  desactive?: boolean;
  onChanger: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2">
      <span className="min-w-0 break-words">
        {fichier.name}
        <span className="text-muted-foreground"> · {formaterOctets(fichier.size)}</span>
      </span>
      <Button type="button" variant="ghost" size="sm" disabled={desactive} onClick={onChanger}>
        Changer de fichier
      </Button>
    </div>
  );
}
