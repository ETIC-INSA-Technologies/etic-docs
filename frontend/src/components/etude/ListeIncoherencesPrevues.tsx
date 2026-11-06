import { cn } from "@etic-insa/ui";
import type { IncoherencePrevue } from "../../types/api";
import { ComparaisonEcart } from "./ComparaisonEcart";

/**
 * Les incohérences qu'une écriture crée ou créerait, chacune par sa nature puis son écart. Écart
 * et consigne sont rédigés par le serveur, prêts à afficher : les recopier ici ferait deux
 * vérités pour une même incohérence.
 */
export function ListeIncoherencesPrevues({
  incoherences,
  className,
}: {
  incoherences: readonly IncoherencePrevue[];
  className?: string;
}) {
  return (
    <ul className={cn("flex w-full flex-col gap-3", className)}>
      {incoherences.map((incoherence, index) => (
        <li key={`${incoherence.nature}-${index}`}>
          <p className="font-medium text-foreground">{incoherence.nature_libelle}</p>
          <ComparaisonEcart comparaison={incoherence.comparaison} message={incoherence.message} />
        </li>
      ))}
    </ul>
  );
}
