import type { LibellesBalises } from "../../hooks/useLibellesBalises";
import { donneeRepeteTitre, sansProvenance } from "../../lib/balises";
import { Badge, StatusBadge } from "@etic-insa/ui";
import type { Balise } from "../../types/api";

/**
 * Badge de provenance et libellé lisible de la donnée qu'une balise affiche.
 *
 * Une propriété du portail se nomme par son libellé HubSpot, par son nom interne tant que le
 * portail n'est pas lu (ou s'il ne la connaît pas) : la liste qui affiche la ligne lit les
 * libellés (`useLibellesBalises`), la ligne n'interroge jamais le serveur elle-même.
 *
 * Le titre de la balise se lit toujours à côté (colonne voisine, libellé de la case) : une
 * donnée dont le libellé le redit n'en garde que le badge (R16).
 */
export function ResumeSource({ balise, libelles }: { balise: Balise; libelles: LibellesBalises }) {
  const propriete = balise.propriete_hubspot;

  // Source que le code ne connaît plus (renommée, retirée du catalogue) : montrée telle quelle.
  if (sourceInconnue(balise)) {
    return (
      <span className="inline-flex min-w-0 items-center gap-2">
        <StatusBadge ton="warning">Source inconnue</StatusBadge>
        <span className="truncate font-mono text-xs text-muted-foreground">{balise.source}</span>
      </span>
    );
  }

  const provenance = libelles.provenance(balise.provenance);
  const donnee = libelles.donnee(balise);
  // Propriété du portail pas encore nommée : le portail n'est pas lu, ou ne la connaît pas.
  const enAttente = propriete !== null && !libelles.connue(balise);
  if (!enAttente && donneeRepeteTitre(balise.titre, donnee, provenance)) {
    // Le nom interne de la propriété reste en infobulle, comme sur le libellé.
    return (
      <span title={propriete ?? undefined}>
        <Badge variant="outline">{provenance}</Badge>
      </span>
    );
  }
  return (
    <span className="inline-flex min-w-0 items-center gap-2">
      <Badge variant="outline">{provenance}</Badge>
      {enAttente ? (
        // Repli sobre, le temps que le portail soit lu : le nom interne, en texte atténué.
        <span className="truncate text-muted-foreground">{propriete}</span>
      ) : (
        <span className="truncate" title={propriete ?? undefined}>
          {sansProvenance(donnee, provenance)}
        </span>
      )}
    </span>
  );
}

/** La provenance seule de la donnée, ou l'alerte d'une source que le code ne connaît plus. */
export function ProvenanceSource({
  balise,
  libelles,
}: {
  balise: Balise;
  libelles: LibellesBalises;
}) {
  if (sourceInconnue(balise)) return <StatusBadge ton="warning">Source inconnue</StatusBadge>;
  return <Badge variant="outline">{libelles.provenance(balise.provenance)}</Badge>;
}

function sourceInconnue(balise: Balise): boolean {
  return (
    balise.provenance === null ||
    (balise.propriete_hubspot === null && balise.source_libelle === null)
  );
}
