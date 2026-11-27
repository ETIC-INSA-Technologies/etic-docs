import { useCallback } from "react";
import {
  type QueryClient,
  queryOptions,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import type { ErreurApi } from "@etic-insa/auth";
import {
  type EditionEtudeJson,
  type OptionsSuppressionEtude,
  creerEtude,
  enregistrerEtudeJson,
  getEtude,
  getEtudeJson,
  estIdentifiantEtude,
  listerEtudes,
  listerClients,
  listerIntervenants,
  resynchroniserEtude,
  simulerEtudeJson,
  supprimerEtude,
} from "../api/etudes";
import type {
  ClientsConnus,
  Etude,
  EtudeJson,
  IntervenantsConnus,
  Paginated,
  ParamsEtudes,
  SimulationEtudeJson,
} from "../types/api";
import { libelleContact } from "../lib/intervenants";
import { invaliderCles } from "../lib/queryClient";
import { invaliderDocuments } from "./useDocuments";
import { clesIncoherences } from "./useIncoherences";
import { useListePaginee } from "./useListePaginee";

export const clesEtudes = {
  tout: () => ["etudes"] as const,
  liste: () => ["etudes", "liste"] as const,
  parNumero: (numero: string) => ["etudes", "numero", numero] as const,
  intervenants: () => ["etudes", "intervenants"] as const,
  detail: (id: string) => ["etudes", "detail", id] as const,
  json: (id: string) => ["etudes", "json", id] as const,
  /** Hors du préfixe des documents : seuls l'import et la génération peuvent créer le dossier. */
  // Hors du préfixe `etudes` : une recherche Drive, relue seulement par les gestes qui peuvent
  // créer le dossier (import, génération), pas par chaque invalidation des études.
  dossierDrive: (id: string) => ["dossier-drive", id] as const,
  // Hors du préfixe `etudes` aussi : une lecture HubSpot, que les invalidations du JSON ne
  // doivent pas relancer ; une synchronisation la relit, comme les intervenants. La clé porte
  // les clients affichés : s'ils changent, ils sont relus.
  clientsEtude: (id: string) => ["clients-etude", id] as const,
  clients: (id: string, clientIds: readonly string[]) =>
    [...clesEtudes.clientsEtude(id), ...clientIds] as const,
};

/**
 * Ce qu'une resynchronisation côté serveur rend caduc (MET-10) : le JSON de l'étude, sa
 * fiche, les listes filtrées sur ses intervenants ou ses dates (filtres lus dans les JSON),
 * les options du filtre par intervenant (le bloc Personnes des JSON) et les incohérences —
 * levées ou consignées, même par une action refusée.
 *
 * À appeler en `onSettled` de toute action qui resynchronise : resynchronisation, actions
 * de phasage (sauf l'abandon), génération, import. `jsonAJour` : l'appelant
 * vient de poser dans le cache le JSON que le serveur a rendu, inutile de le relire.
 */
export function invaliderApresSynchro(
  queryClient: QueryClient,
  etudeId: string,
  { jsonAJour = false, intervenants = true }: { jsonAJour?: boolean; intervenants?: boolean } = {},
) {
  invaliderCles(
    queryClient,
    ...(jsonAJour ? [] : [clesEtudes.json(etudeId)]),
    clesEtudes.detail(etudeId),
    clesEtudes.liste(),
    // Les noms lus dans HubSpot : intervenants connus, clients de l'étude.
    ...(intervenants ? [clesEtudes.intervenants(), clesEtudes.clientsEtude(etudeId)] : []),
    clesIncoherences.tout(),
  );
}

export function useEtudes(filtres: ParamsEtudes) {
  return useListePaginee(clesEtudes.liste(), filtres, listerEtudes);
}

/**
 * L'étude qui porte EXACTEMENT l'identifiant saisi, ou `null` — pour désigner une étude
 * avant d'y écrire (import).
 *
 * Trois gardes, parce qu'une étude voisine prise pour la bonne enverrait un document dans
 * le mauvais dossier :
 *   • la requête ne part que pour un identifiant bien formé — sans `numero`, le serveur
 *     rendrait la première étude venue ;
 *   • l'étude retenue est celle dont `numero` est égal à la saisie, jamais « la première » ;
 *   • aucune donnée précédente pendant la frappe : `0422` ne montre pas l'étude `0421`.
 *
 * `data` vaut `undefined` tant que la réponse n'est pas là (ou si la saisie est invalide),
 * `null` si aucune étude ne porte l'identifiant.
 */
export function useEtudeParNumero(numero: string) {
  const valide = estIdentifiantEtude(numero);
  return useQuery<Paginated<Etude>, ErreurApi, Etude | null>({
    queryKey: clesEtudes.parNumero(numero),
    queryFn: ({ signal }) => listerEtudes({ numero, limit: 1 }, signal),
    enabled: valide,
    select: (page) => page.items.find((etude) => etude.numero === numero) ?? null,
  });
}

/** Les intervenants connus. Les noms viennent de HubSpot à chaque lecture : la liste est
 *  gardée quelques minutes plutôt que relue à chaque retour sur la page. */
export function optionsIntervenants() {
  return queryOptions<IntervenantsConnus, ErreurApi>({
    queryKey: clesEtudes.intervenants(),
    queryFn: ({ signal }) => listerIntervenants(signal),
    staleTime: 5 * 60_000,
  });
}

/** Options du filtre par intervenant, noms des intervenants affichés. */
export function useIntervenants() {
  return useQuery(optionsIntervenants());
}

/** Nom d'un contact parmi les intervenants connus, lus dans HubSpot à l'affichage (MET-18) :
 *  son identifiant tant qu'il n'y figure pas (`libelleContact`). */
export function useNomContact(): (hubspotContactId: string) => string {
  const connus = useIntervenants().data?.items;
  return useCallback((id: string) => libelleContact(id, connus), [connus]);
}

/** Nom des clients du JSON de l'étude, lus dans HubSpot à l'affichage (MET-18) : son
 *  identifiant tant qu'il manque (`libelleContact`). */
export function useNomClient(
  etudeId: string,
  clientIds: readonly string[],
): (hubspotContactId: string) => string {
  const connus = useQuery<ClientsConnus, ErreurApi>({
    queryKey: clesEtudes.clients(etudeId, clientIds),
    queryFn: ({ signal }) => listerClients(etudeId, signal),
    enabled: etudeId !== "" && clientIds.length > 0,
    // Une réponse servie sans les noms (HubSpot muet) n'est gardée qu'une minute : la fiche
    // rouverte ensuite la redemande, sans relancer un HubSpot en panne à chaque retour.
    staleTime: ({ state }) =>
      (state.data?.sources_indisponibles ?? []).length > 0 ? 60_000 : 5 * 60_000,
  }).data?.items;
  return useCallback((id: string) => libelleContact(id, connus), [connus]);
}

export function useEtude(id: string) {
  return useQuery<Etude, ErreurApi>({
    queryKey: clesEtudes.detail(id),
    queryFn: ({ signal }) => getEtude(id, signal),
    enabled: id !== "",
  });
}

export function useEtudeJson(id: string) {
  return useQuery<EtudeJson, ErreurApi>({
    queryKey: clesEtudes.json(id),
    queryFn: ({ signal }) => getEtudeJson(id, signal),
    enabled: id !== "",
  });
}

/**
 * MET-17 — ce que l'enregistrement produirait, avant de le proposer à la
 * confirmation. Aucune écriture : rien n'est donc invalidé ni réinjecté dans le
 * cache, et surtout pas le payload simulé, qui n'est pas l'état persisté.
 */
export function useSimulerEtudeJson(id: string) {
  return useMutation<SimulationEtudeJson, ErreurApi, EditionEtudeJson>({
    mutationFn: (edition) => simulerEtudeJson(id, edition),
  });
}

/** ADM-05, MET-17 — édition libre confirmée. Le serveur valide (MET-07) et
 *  recalcule (MET-06) : on réinjecte SA réponse dans le cache plutôt que l'objet
 *  envoyé, sinon l'écran afficherait des champs calculés obsolètes. */
export function useEnregistrerEtudeJson(id: string) {
  const queryClient = useQueryClient();
  return useMutation<EtudeJson, ErreurApi, EditionEtudeJson>({
    mutationFn: (edition) => enregistrerEtudeJson(id, edition),
    onSuccess: (json) => {
      queryClient.setQueryData(clesEtudes.json(id), json);
      // Une édition confirmée malgré les incohérences annoncées les CONSIGNE :
      // sans cette relecture, le bandeau de la page resterait muet sur ce que
      // l'administrateur vient d'accepter (§5.1.1).
      invaliderCles(queryClient, clesIncoherences.tout());
    },
  });
}

/** MET-09 — une incohérence avec la transaction revient en 409, consignée côté serveur. */
export function useResynchroniserEtude(id: string) {
  const queryClient = useQueryClient();
  return useMutation<EtudeJson, ErreurApi, void>({
    mutationFn: () => resynchroniserEtude(id),
    onSuccess: (json) => {
      queryClient.setQueryData(clesEtudes.json(id), json);
    },
    // Succès (incohérence levée) ou refus (incohérence consignée) : le bandeau change. Le
    // JSON rendu par un succès vient d'être posé : seul un refus le fait relire.
    onSettled: (json) => invaliderApresSynchro(queryClient, id, { jsonAJour: json !== undefined }),
  });
}

/**
 * Suppression de l'étude (documents référencés confirmés, dossier Drive à la corbeille). Ce que la
 * page de l'étude observe encore — fiche, JSON, incohérences — quitte le cache sans être relu
 * (une étude supprimée répondrait 404, et la page se ferme) ; les listes sont relues.
 */
export function useSupprimerEtude(id: string) {
  const queryClient = useQueryClient();
  return useMutation<null, ErreurApi, OptionsSuppressionEtude>({
    mutationFn: (options) => supprimerEtude(id, options),
    onSuccess: () => {
      for (const queryKey of [
        clesEtudes.detail(id),
        clesEtudes.json(id),
        clesEtudes.dossierDrive(id),
        clesIncoherences.tout(),
      ])
        queryClient.removeQueries({ queryKey });
      invaliderCles(queryClient, clesEtudes.tout());
      invaliderDocuments(queryClient);
    },
  });
}

/**
 * §5.1.1 — création de l'étude d'une transaction. Invalide les études (une CC
 * peut naître avec son BC) et les incohérences (un doublon refusé en crée une).
 */
export function useCreerEtude() {
  const queryClient = useQueryClient();
  return useMutation<Etude, ErreurApi, string>({
    mutationFn: creerEtude,
    onSettled: () => invaliderCles(queryClient, clesEtudes.tout(), clesIncoherences.tout()),
  });
}
