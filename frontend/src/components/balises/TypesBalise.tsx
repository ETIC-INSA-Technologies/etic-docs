import { useMemo } from "react";
import { Link } from "react-router-dom";
import { Badge, comparerFr } from "@etic-insa/ui";
import { useTypesDocument } from "../../hooks/useTypesDocument";
import { adresseTypeDocument } from "../../lib/typesDocument";
import type { Balise, TypeDocument } from "../../types/api";

/** Les types du référentiel par identifiant, archivés compris : une balise peut rester
 *  employée par un type qui ne sert plus. */
export function useTypesParId(): ReadonlyMap<number, TypeDocument> {
  const types = useTypesDocument();
  return useMemo(() => new Map((types.data ?? []).map((type) => [type.id, type])), [types.data]);
}

/** Les types qui emploient la balise, triés par code. */
export function typesDe(balise: Balise, types: ReadonlyMap<number, TypeDocument>): TypeDocument[] {
  return balise.types_document_ids
    .map((id) => types.get(id))
    .filter((type): type is TypeDocument => type !== undefined)
    .sort((a, b) => comparerFr(a.code_affiche, b.code_affiche));
}

/**
 * Les types d'une balise, un badge chacun, liens vers leur page. Un badge et non du texte : un
 * code peut contenir une espace (« CE AV »), et des codes à la suite se liraient comme des
 * doublons (« CE CE AV »).
 */
export function BadgesTypes({ types }: { types: readonly TypeDocument[] }) {
  return (
    <span className="flex flex-wrap gap-1">
      {types.map((type) => (
        <Badge
          key={type.id}
          variant="outline"
          title={type.libelle}
          render={<Link to={adresseTypeDocument(type.id)} />}
        >
          {type.code_affiche}
        </Badge>
      ))}
    </span>
  );
}
