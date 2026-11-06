import { cn } from "@etic-insa/ui";

/**
 * Une donnée technique telle quelle, dans un bloc qui défile (contexte enregistré, trace) :
 * un objet en JSON indenté, un texte sans retouche. `className` borne sa hauteur.
 */
export function BlocJson({ valeur, className }: { valeur: unknown; className?: string }) {
  return (
    <pre className={cn("overflow-auto rounded-md bg-muted p-3 font-mono text-xs", className)}>
      {typeof valeur === "string" ? valeur : JSON.stringify(valeur, null, 2)}
    </pre>
  );
}
