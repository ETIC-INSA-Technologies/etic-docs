import { useQueries, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { listerProprietesHubSpot } from "../api/balises";
import type { Balise, ProprieteHubSpot, ProvenanceBalise } from "../types/api";
import { clesBalises } from "./cles";
import { useSourcesBalises } from "./useBalises";

/**
 * Lecture SEULE du cache des propriétés du portail : `enabled: false`, aucun appel. Une liste
 * de balises ne doit pas interroger HubSpot pour six objets à chaque affichage ; le libellé du
 * portail paraît dès qu'une modale a lu la liste, le nom interne en attendant.
 */
function optionsCache(provenance: ProvenanceBalise) {
  return {
    queryKey: clesBalises.proprietes(provenance),
    queryFn: ({ signal }: { signal: AbortSignal }) => listerProprietesHubSpot(provenance, signal),
    enabled: false,
  };
}

/** Propriétés du portail déjà lues pour cette provenance, sans les demander. */
export function useProprietesEnCache(provenance: ProvenanceBalise | null) {
  // « transaction » quand il n'y a rien à lire : la clé doit exister, la donnée est ignorée.
  const cache = useQuery(optionsCache(provenance ?? "transaction"));
  return provenance === null ? undefined : cache.data;
}

/** Libellé d'une provenance, tel que le serveur le rédige ; la clé brute avant sa réponse. */
export function useLibellesProvenance(): (provenance: ProvenanceBalise | null) => string {
  const provenances = useSourcesBalises().data?.provenances;
  // Une table par jeu de provenances, pas une par ligne rendue.
  const libelles = useMemo(
    () => new Map((provenances ?? []).map((provenance) => [provenance.cle, provenance.libelle])),
    [provenances],
  );
  return (provenance) => (provenance === null ? "" : (libelles.get(provenance) ?? provenance));
}

/** Libellé lisible de la donnée d'une balise : pour une propriété du portail, son libellé
 *  HubSpot s'il est connu, son nom interne sinon. */
export function libelleDonnee(
  balise: Balise,
  proprietes: readonly ProprieteHubSpot[] | undefined,
): string {
  if (balise.propriete_hubspot !== null) {
    const nom = balise.propriete_hubspot;
    return proprietes?.find((propriete) => propriete.nom === nom)?.libelle ?? nom;
  }
  return balise.source_libelle ?? balise.source;
}

/** `libelleDonnee` pour toutes les balises d'une liste — ce que la recherche compare. */
export function useLibelleDonnee(): (balise: Balise) => string {
  const sources = useSourcesBalises();
  const provenances = (sources.data?.provenances ?? []).filter((provenance) => provenance.hubspot);
  const caches = useQueries({
    queries: provenances.map((provenance) => optionsCache(provenance.cle)),
  });
  const parProvenance = new Map(
    provenances.map((provenance, rang) => [provenance.cle, caches[rang]?.data]),
  );
  return (balise) =>
    libelleDonnee(balise, balise.provenance ? parProvenance.get(balise.provenance) : undefined);
}
