import type { ReactNode } from "react";

/** Le titre d'une balise (lien ou texte) et, dessous, sa clé telle qu'un template l'écrit. */
export function TitreEtCle({ titre, cle }: { titre: ReactNode; cle: string }) {
  return (
    <span className="flex min-w-0 flex-col items-start">
      {titre}
      <span className="font-mono text-xs break-all text-muted-foreground">{`{{${cle}}}`}</span>
    </span>
  );
}

/** Une clé de balise telle qu'un template l'écrit : `{{cle}}`. */
export function Cle({ cle }: { cle: string }) {
  return <code className="font-mono text-sm break-all">{`{{${cle}}}`}</code>;
}
