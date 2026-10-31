import type { ReactNode } from "react";

/** Une clé de balise telle qu'un template l'écrit : `{{cle}}`. */
export function Cle({ cle }: { cle: string }) {
  return <code className="font-mono text-sm text-ink">{`{{${cle}}}`}</code>;
}

/**
 * Une liste de balises à revoir, sous son intertitre : la comparaison au template et le
 * référentiel des balises disent ainsi, de la même façon, ce qui est à corriger. Les enfants
 * sont des `<li>`.
 */
export function SectionBalises({ titre, children }: { titre: string; children: ReactNode }) {
  return (
    <section>
      <h3 className="mb-1.5 text-xs font-semibold tracking-wide text-muted uppercase">{titre}</h3>
      <ul className="divide-y divide-line rounded-md border border-line">{children}</ul>
    </section>
  );
}
