import {
  libelleDonnee,
  libellePropriete,
  useLibellesProvenance,
  useProprietesEnCache,
} from "../../hooks/useLibellesBalises";
import { sansProvenance } from "../../lib/balises";
import type { Balise } from "../../types/api";
import { Badge } from "../Badge";

/**
 * Badge de provenance et libellé lisible de la donnée qu'une balise affiche.
 *
 * Une propriété du portail se nomme par son libellé HubSpot, par son nom interne tant que le
 * portail n'est pas lu (ou s'il ne la connaît pas) : la liste qui affiche la ligne le lit
 * (`useLibelleDonnee`), la ligne n'interroge jamais HubSpot elle-même.
 */
export function ResumeSource({ balise }: { balise: Balise }) {
  const libelleProvenance = useLibellesProvenance();
  const propriete = balise.propriete_hubspot;
  const proprietes = useProprietesEnCache(propriete !== null ? balise.provenance : null);
  const connue = libellePropriete(balise, proprietes) !== undefined;

  // Source que le code ne connaît plus (renommée, retirée du catalogue) : montrée telle quelle.
  if (balise.provenance === null || (propriete === null && balise.source_libelle === null)) {
    return (
      <span className="inline-flex min-w-0 items-center gap-2">
        <Badge ton="warn">Source inconnue</Badge>
        <span className="truncate font-mono text-xs text-muted">{balise.source}</span>
      </span>
    );
  }

  return (
    <span className="inline-flex min-w-0 items-center gap-2">
      <Badge>{libelleProvenance(balise.provenance)}</Badge>
      {propriete !== null && !connue ? (
        <span className="truncate font-mono text-xs">{propriete}</span>
      ) : (
        <span className="truncate" title={propriete ?? undefined}>
          {sansProvenance(libelleDonnee(balise, proprietes), libelleProvenance(balise.provenance))}
        </span>
      )}
    </span>
  );
}
