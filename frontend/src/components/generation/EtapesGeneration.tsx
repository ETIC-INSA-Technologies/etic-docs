import { CheckIcon } from "lucide-react";

const ETAPES = [
  { cle: "choisir", libelle: "Choisir" },
  { cle: "verifier", libelle: "Vérifier et compléter" },
  { cle: "resultat", libelle: "Résultat" },
] as const;

export type EtapeGeneration = (typeof ETAPES)[number]["cle"];

/**
 * Où en est la génération (R14) : choisir le document, le vérifier et compléter ce
 * qu'il demande (la génération y est l'action principale), puis le résultat. Lecture seule :
 * les étapes avancent avec la tâche, elles ne se cliquent pas.
 */
export function EtapesGeneration({ etape }: { etape: EtapeGeneration }) {
  const courante = ETAPES.findIndex((e) => e.cle === etape);
  return (
    <ol aria-label="Étapes de la génération" className="flex flex-wrap items-center gap-x-4 gap-y-2">
      {ETAPES.map((e, rang) => {
        const faite = rang < courante;
        const active = rang === courante;
        return (
          <li
            key={e.cle}
            aria-current={active ? "step" : undefined}
            className={`flex items-center gap-2 text-sm ${
              active ? "font-medium text-foreground" : "text-muted-foreground"
            }`}
          >
            <span
              aria-hidden="true"
              className={`flex size-6 items-center justify-center rounded-full border text-xs ${
                active ? "border-primary bg-primary text-primary-foreground" : ""
              } ${faite ? "border-foreground/30" : ""}`}
            >
              {faite ? <CheckIcon className="size-3.5" /> : rang + 1}
            </span>
            {e.libelle}
            {faite && <span className="sr-only"> (faite)</span>}
          </li>
        );
      })}
    </ol>
  );
}
