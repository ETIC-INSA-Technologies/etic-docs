import { useQueries, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import type { Balise, ProprieteHubSpot, ProvenanceBalise } from "../types/api";
import { optionsProprietesHubSpot, useSourcesBalises } from "./useBalises";

/** Libellé de chaque propriété par nom interne, construit une fois par liste reçue. */
const index = new WeakMap<readonly ProprieteHubSpot[], Map<string, string>>();

function libellesParNom(proprietes: readonly ProprieteHubSpot[]): Map<string, string> {
  let parNom = index.get(proprietes);
  if (parNom === undefined) {
    parNom = new Map(proprietes.map((propriete) => [propriete.nom, propriete.libelle]));
    index.set(proprietes, parNom);
  }
  return parNom;
}

/**
 * Propriétés du portail lues pour cette provenance, sans les demander (`enabled: false`) : la
 * liste qui affiche la ligne les charge une fois pour toutes ses lignes (`useLibelleDonnee`).
 */
export function useProprietesEnCache(provenance: ProvenanceBalise | null) {
  // « transaction » quand il n'y a rien à lire : la clé doit exister, la donnée est ignorée.
  const cache = useQuery({
    ...optionsProprietesHubSpot(provenance ?? "transaction"),
    enabled: false,
  });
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

/** Libellé HubSpot de la propriété d'une balise, `undefined` tant que le portail n'est pas lu
 *  ou s'il ne la connaît pas. */
export function libellePropriete(
  balise: Balise,
  proprietes: readonly ProprieteHubSpot[] | undefined,
): string | undefined {
  if (balise.propriete_hubspot === null || proprietes === undefined) return undefined;
  return libellesParNom(proprietes).get(balise.propriete_hubspot);
}

/** Libellé lisible de la donnée d'une balise : pour une propriété du portail, son libellé
 *  HubSpot s'il est connu, son nom interne sinon. */
export function libelleDonnee(
  balise: Balise,
  proprietes: readonly ProprieteHubSpot[] | undefined,
): string {
  if (balise.propriete_hubspot !== null) {
    return libellePropriete(balise, proprietes) ?? balise.propriete_hubspot;
  }
  return balise.source_libelle ?? balise.source;
}

/**
 * `libelleDonnee` pour les balises d'une liste — ce que la recherche compare et ce que ses
 * lignes (`ResumeSource`) affichent. Lit le portail pour les seules provenances dont une
 * balise de la liste affiche une propriété : une requête par objet, partagée avec la modale.
 * HubSpot indisponible : le nom interne reste, sans bandeau.
 */
export function useLibelleDonnee(balises: readonly Balise[]): (balise: Balise) => string {
  const provenances = useMemo(() => {
    const employees = new Set<ProvenanceBalise>();
    for (const balise of balises) {
      if (balise.propriete_hubspot !== null && balise.provenance !== null) {
        employees.add(balise.provenance);
      }
    }
    return [...employees].sort();
  }, [balises]);
  const caches = useQueries({
    queries: provenances.map((provenance) => optionsProprietesHubSpot(provenance)),
  });
  const parProvenance = new Map(
    provenances.map((provenance, rang) => [provenance, caches[rang]?.data]),
  );
  return (balise) =>
    libelleDonnee(balise, balise.provenance ? parProvenance.get(balise.provenance) : undefined);
}
