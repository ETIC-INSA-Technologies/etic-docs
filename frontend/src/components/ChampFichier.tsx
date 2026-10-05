import { Field } from "./Field";

/** Champ de choix d'un fichier, libellé compris. `accept` n'est qu'un confort : le serveur
 *  tient la seule liste des formats admis. */
export function ChampFichier({
  libelle,
  indice,
  accept,
  desactive = false,
  onChoisir,
}: {
  libelle: string;
  indice?: string;
  accept: string;
  desactive?: boolean;
  onChoisir: (fichier: File | null) => void;
}) {
  return (
    <Field libelle={libelle} indice={indice}>
      {(id) => (
        <input
          id={id}
          type="file"
          accept={accept}
          disabled={desactive}
          className="w-full text-sm text-ink file:mr-3 file:rounded-md file:border file:border-line file:bg-canvas file:px-3 file:py-1.5 file:text-sm file:text-ink"
          onChange={(e) => onChoisir(e.target.files?.[0] ?? null)}
        />
      )}
    </Field>
  );
}
