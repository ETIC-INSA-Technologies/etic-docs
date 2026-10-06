/** Types qu'un type d'avenant complète, par leur code ; vide pour un type qui n'en est pas un.
 *  Les codes sont résolus par la page, qui a déjà chargé le référentiel. */
export function CelluleParents({ codes }: { codes: readonly string[] }) {
  if (codes.length === 0) return null;
  return <span className="font-mono text-xs">{codes.join(", ")}</span>;
}
