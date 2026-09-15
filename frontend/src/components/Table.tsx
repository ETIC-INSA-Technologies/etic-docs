import type { ReactNode, TdHTMLAttributes, ThHTMLAttributes } from "react";

/** Tableau maison — `overflow-x-auto` systématique : un explorateur de
 *  documents doit rester lisible sur un écran étroit sans casser la page. */
export function Table({ children }: { children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left text-sm">{children}</table>
    </div>
  );
}

export function Th({ children, className = "", ...reste }: ThHTMLAttributes<HTMLTableCellElement>) {
  return (
    <th
      scope="col"
      {...reste}
      className={`border-b border-line px-4 py-2.5 text-xs font-semibold tracking-wide text-muted uppercase ${className}`}
    >
      {children}
    </th>
  );
}

/** `children` optionnel : une cellule vide (colonne d'actions, gouttière) est
 *  un cas légitime et ne doit pas forcer un `{null}` explicite. */
export function Td({ children, className = "", ...reste }: TdHTMLAttributes<HTMLTableCellElement>) {
  return (
    <td {...reste} className={`border-b border-line px-4 py-2.5 align-middle ${className}`}>
      {children}
    </td>
  );
}

export function Tr({ children }: { children: ReactNode }) {
  return <tr className="hover:bg-canvas/70">{children}</tr>;
}
