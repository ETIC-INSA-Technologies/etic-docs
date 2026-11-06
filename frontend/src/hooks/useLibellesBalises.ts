import { useQueries } from "@tanstack/react-query";
import { useCallback, useMemo } from "react";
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

/** Libellé d'une provenance, tel que le serveur le rédige ; la clé brute avant sa réponse. */
export function useLibellesProvenance(): (provenance: ProvenanceBalise | null) => string {
  const provenances = useSourcesBalises().data?.provenances;
  // Une table par jeu de provenances, pas une par ligne rendue.
  const libelles = useMemo(
    () => new Map((provenances ?? []).map((provenance) => [provenance.cle, provenance.libelle])),
    [provenances],
  );
  return useCallback(
    (provenance) => (provenance === null ? "" : (libelles.get(provenance) ?? provenance)),
    [libelles],
  );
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

/** Ce que les lignes d'une liste de balises (`ResumeSource`) affichent, lu une fois pour la
 *  liste : aucune ligne n'interroge le serveur elle-même. */
export interface LibellesBalises {
  provenance: (provenance: ProvenanceBalise | null) => string;
  /** `libelleDonnee` de la balise. */
  donnee: (balise: Balise) => string;
  /** Faux pour une propriété du portail dont le libellé HubSpot n'est pas (encore) connu. */
  connue: (balise: Balise) => boolean;
}

/** Les libellés des balises d'une liste (`useLibelleDonnee`) et de leurs provenances. */
export function useLibellesBalises(balises: readonly Balise[]): LibellesBalises {
  const proprietes = useProprietesDesBalises(balises);
  const provenance = useLibellesProvenance();
  return useMemo(
    () => ({
      provenance,
      donnee: (balise) => libelleDonnee(balise, proprietes(balise)),
      connue: (balise) =>
        balise.propriete_hubspot === null ||
        libellePropriete(balise, proprietes(balise)) !== undefined,
    }),
    [provenance, proprietes],
  );
}

/**
 * `libelleDonnee` pour les balises d'une liste — ce que la recherche compare et ce que ses
 * lignes (`ResumeSource`) affichent. HubSpot indisponible : le nom interne reste, sans bandeau.
 */
export function useLibelleDonnee(balises: readonly Balise[]): (balise: Balise) => string {
  const proprietes = useProprietesDesBalises(balises);
  return useCallback((balise: Balise) => libelleDonnee(balise, proprietes(balise)), [proprietes]);
}

/**
 * Les propriétés du portail lues pour la provenance d'une balise de la liste. Lit le portail
 * pour les seules provenances dont une balise de la liste affiche une propriété : une requête
 * par objet, partagée avec la modale.
 */
function useProprietesDesBalises(
  balises: readonly Balise[],
): (balise: Balise) => readonly ProprieteHubSpot[] | undefined {
  const provenances = useMemo(() => {
    const employees = new Set<ProvenanceBalise>();
    for (const balise of balises) {
      if (balise.propriete_hubspot !== null && balise.provenance !== null) {
        employees.add(balise.provenance);
      }
    }
    return [...employees].sort();
  }, [balises]);
  // `combine`, défini hors du composant, rend le même tableau tant que les données ne changent
  // pas : la fonction rendue reste stable, et les listes filtrées qui en dépendent aussi.
  const donnees = useQueries({
    queries: provenances.map((provenance) => optionsProprietesHubSpot(provenance)),
    combine: donneesDes,
  });
  return useCallback(
    (balise: Balise) => {
      const rang = balise.provenance ? provenances.indexOf(balise.provenance) : -1;
      return rang === -1 ? undefined : donnees[rang];
    },
    [provenances, donnees],
  );
}

function donneesDes<T>(resultats: readonly { data: T | undefined }[]): (T | undefined)[] {
  return resultats.map((resultat) => resultat.data);
}
