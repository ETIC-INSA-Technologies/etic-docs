/** Une clé de balise telle qu'un template l'écrit : `{{cle}}`. */
export function Cle({ cle }: { cle: string }) {
  return <code className="font-mono text-sm break-all">{`{{${cle}}}`}</code>;
}
