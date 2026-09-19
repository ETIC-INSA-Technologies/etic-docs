import type { HTMLAttributes, ReactNode, TdHTMLAttributes, ThHTMLAttributes } from "react";

/** Tableau maison — `overflow-x-auto` systématique : un explorateur de
 *  documents doit rester lisible sur un écran étroit sans casser la page.
 *
 *  `dense` resserre les lignes (journal d'audit) : ces tableaux ne portent ni
 *  bouton ni case à cocher, qui auraient besoin de leur hauteur. */
export function Table({ children, dense = false }: { children: ReactNode; dense?: boolean }) {
  return (
    <div className="overflow-x-auto">
      <table
        className={`w-full border-collapse text-left text-sm ${
          dense ? "[&_td]:py-1.5 [&_th]:py-2" : ""
        }`}
      >
        {children}
      </table>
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

/**
 * Ligne de tableau. Avec `onClick`, toute sa surface est active (curseur, survol) : la
 * ligne s'ouvre ou se déplie d'un clic, sans bouton « Ouvrir » — le gestionnaire doit
 * passer par `estActivationLigne` pour laisser leur comportement aux liens et champs.
 *
 * `depliee` marque la ligne dont le panneau de détail est ouvert juste en dessous
 * ({@link TrDetail}) : les deux partagent un fond teinté, aucune bordure entre elles et
 * un filet continu à gauche, pour se lire comme un seul bloc.
 */
export function Tr({
  children,
  className = "",
  onClick,
  depliee = false,
  ...reste
}: HTMLAttributes<HTMLTableRowElement> & { depliee?: boolean }) {
  const cliquable = onClick !== undefined;
  return (
    <tr
      {...reste}
      onClick={onClick}
      aria-expanded={depliee || undefined}
      className={`${cliquable ? "cursor-pointer" : ""} ${
        depliee
          ? "bg-canvas [&>td]:border-b-0 [&>td:first-child]:shadow-[inset_3px_0_0_var(--color-accent)]"
          : "hover:bg-canvas/70"
      } ${className}`}
    >
      {children}
    </tr>
  );
}

/** Panneau de détail d'une ligne dépliée : un `<tr>` qui suit la ligne et s'étend sur
 *  toutes ses colonnes (`colonnes` DOIT être le nombre de colonnes réellement affichées). */
export function TrDetail({ colonnes, children }: { colonnes: number; children: ReactNode }) {
  return (
    <tr className="bg-canvas">
      <td
        colSpan={colonnes}
        className="border-b border-line px-4 py-3 pl-9 shadow-[inset_3px_0_0_var(--color-accent)]"
      >
        {children}
      </td>
    </tr>
  );
}
