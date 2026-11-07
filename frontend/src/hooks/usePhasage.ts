import { queryOptions, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ErreurApi } from "@etic-insa/auth";
import {
  abandonnerPhasage,
  appliquerPhasage,
  completerPhasage,
  corrigerPhasage,
  deposerAvecJeton,
  deposerDepuisAdmin,
  getEtatPhasage,
  lancerDepuisDocument,
  lireContexteDepot,
  repartirPhasage,
  reverifierPhasage,
} from "../api/phasage";
import { invaliderCles } from "../lib/queryClient";
import type {
  AnalysePhasage,
  ContexteDepot,
  CorrectionAnalyseEcriture,
  EtatPhasage,
  LancementDocumentEcriture,
  RepartitionEcriture,
} from "../types/api";
import { invaliderApresSynchro } from "./useEtudes";

const clesPhasage = {
  etat: (etudeId: string) => ["phasage", "etat", etudeId] as const,
};

/** États où il n'y a plus rien à attendre du serveur : ou bien l'analyse est finie,
 *  ou bien elle attend une action de l'utilisateur. Seul `en_cours` travaille. */
export function analyseEnCours(etat: AnalysePhasage | null | undefined): boolean {
  return etat?.etat === "en_cours";
}

/** Cadence rapprochée, tant qu'une analyse courante est censée aboutir (NFR-10 : 120 s). */
export const INTERVALLE_RAPIDE_MS = 3_000;
/** Cadence de veille, au-delà : l'analyse a débordé, l'écran continue de suivre
 *  sans marteler le serveur pendant qu'on regarde autre chose. */
export const INTERVALLE_LENT_MS = 15_000;
/** Durée de la cadence rapprochée, comptée depuis la mise `en_cours` de l'analyse. */
export const DUREE_RAPIDE_MS = 120_000;

/**
 * Délai avant la prochaine interrogation, ou `false` pour ne plus interroger.
 *
 * Fonction pure, exportée pour être testée : la cadence est une décision, pas un
 * détail de câblage. Elle se fonde sur le temps écoulé depuis la dernière évolution
 * de l'analyse (`updated_at`, posé à sa mise `en_cours`) : un « compléter » qui la
 * rouvre repart donc à la cadence rapprochée. Un compteur ne conviendrait pas —
 * react-query réévalue `refetchInterval` à chaque rendu, pas à chaque interrogation.
 */
export function intervalleInterrogation(
  analyse: AnalysePhasage | null | undefined,
  maintenant: number = Date.now(),
): number | false {
  if (!analyse || !analyseEnCours(analyse)) return false;
  return maintenant - Date.parse(analyse.updated_at) < DUREE_RAPIDE_MS
    ? INTERVALLE_RAPIDE_MS
    : INTERVALLE_LENT_MS;
}

/**
 * PHA-03 — état de l'analyse d'une étude, INTERROGÉ tant qu'elle travaille.
 *
 * Rien ne pousse : l'analyse s'exécute en arrière-plan et l'écran doit revenir
 * demander où elle en est. Trois règles tiennent cet écran :
 *   • on n'interroge que dans l'état `en_cours` — `incomplete`, `en_attente` et
 *     `prete` attendent l'utilisateur, pas le serveur, et `appliquee`,
 *     `abandonnee`, `echouee` sont terminaux ;
 *   • la cadence se détend au-delà de deux minutes, sans jamais s'arrêter tout à
 *     fait : une analyse qui déborde reste suivie ;
 *   • l'interrogation est un `refetch` en arrière-plan — l'écran garde l'état
 *     précédent affiché et ne clignote pas (`isPending`, jamais `isFetching`).
 */
export function optionsEtatPhasage(etudeId: string) {
  return queryOptions<EtatPhasage, ErreurApi>({
    queryKey: clesPhasage.etat(etudeId),
    queryFn: ({ signal }) => getEtatPhasage(etudeId, signal),
    enabled: etudeId !== "",
    // Une analyse peut changer d'état à tout instant : la garder « fraîche »
    // ferait afficher un état périmé au retour sur la page.
    staleTime: 0,
    refetchInterval: (requete) => intervalleInterrogation(requete.state.data?.analyse),
  });
}

export function useEtatPhasage(etudeId: string) {
  return useQuery(optionsEtatPhasage(etudeId));
}

/**
 * Invalidation commune à toutes les actions de phasage.
 *
 * `onSettled` et non `onSuccess` : un refus laisse rarement l'analyse où elle
 * était — une application refusée l'a remise `en_attente`, une revérification
 * que HubSpot a fait échouer lui a posé son erreur. Ne relire qu'en cas de
 * succès afficherait un état que le serveur ne porte plus.
 *
 * Toutes resynchronisent l'étude avant d'agir (MET-10), sauf l'abandon : `resynchronise`.
 */
function useActionPhasage<T>(
  etudeId: string,
  action: (variables: T) => Promise<AnalysePhasage>,
  resynchronise = true,
) {
  const queryClient = useQueryClient();
  return useMutation<AnalysePhasage, ErreurApi, T>({
    mutationFn: action,
    onSettled: () => {
      invaliderCles(queryClient, clesPhasage.etat(etudeId));
      if (resynchronise) invaliderApresSynchro(queryClient, etudeId);
    },
  });
}

/** PHA-01, ADM-06 — dépôt d'un phasage depuis l'admin. Le formulaire porte
 *  `fichier`, `etude_id` et, pour une reprise de zéro, `reprise`. */
export function useDeposerPhasage(etudeId: string) {
  return useActionPhasage<FormData>(etudeId, deposerDepuisAdmin);
}

/** PHA-08 — analyse d'un document de l'étude (PC, CE ou BC), sans dépôt de fichier. */
export function useLancerDepuisDocument(etudeId: string) {
  return useActionPhasage<LancementDocumentEcriture>(etudeId, (corps) =>
    lancerDepuisDocument(etudeId, corps),
  );
}

/** PHA-05 — revérification, sans nouvel appel au fournisseur d'IA. */
export function useReverifierPhasage(etudeId: string) {
  return useActionPhasage<void>(etudeId, () => reverifierPhasage(etudeId));
}

/** PHA-05 — répartition des JEH entre les intervenants, sans nouvel appel au fournisseur d'IA. */
export function useRepartirPhasage(etudeId: string) {
  return useActionPhasage<RepartitionEcriture["phases"]>(etudeId, (phases) =>
    repartirPhasage(etudeId, phases),
  );
}

/** PHA-06, PHA-10 — correction de l'aperçu d'une analyse, avant sa confirmation. */
export function useCorrigerPhasage(etudeId: string) {
  return useActionPhasage<CorrectionAnalyseEcriture>(etudeId, (corps) =>
    corrigerPhasage(etudeId, corps),
  );
}

/** PHA-05 — contexte complémentaire : l'analyse repasse `en_cours` et le suivi reprend. */
export function useCompleterPhasage(etudeId: string) {
  return useActionPhasage<string>(etudeId, (contexte) => completerPhasage(etudeId, contexte));
}

/** PHA-06 — la confirmation. Elle REMPLACE les blocs de provenance phasage du JSON d'étude. */
export function useAppliquerPhasage(etudeId: string) {
  return useActionPhasage<void>(etudeId, () => appliquerPhasage(etudeId));
}

/** Ferme l'analyse ouverte sans rien écrire, ni rien resynchroniser. */
export function useAbandonnerPhasage(etudeId: string) {
  return useActionPhasage<void>(etudeId, () => abandonnerPhasage(etudeId), false);
}

/**
 * AUTH-09 — dépôt depuis la page ouverte par le lien, hors de toute session.
 *
 * Aucune invalidation, aucun cache : cette page ne connaît qu'une action et ne
 * lit rien d'autre. Le lien étant à usage unique, il n'y a pas non plus de
 * seconde tentative à préparer — l'utilisateur en redemande un depuis la carte.
 */
export function useDeposerAvecJeton() {
  return useMutation<AnalysePhasage, ErreurApi, FormData>({ mutationFn: deposerAvecJeton });
}

/**
 * AUTH-09 — le contexte de l'étude du lien, lu une fois à l'ouverture de la page pour
 * pré-remplir son champ, sans consommer le jeton. Pas de rejeu automatique : un lien refusé
 * le restera, et l'écran propose de réessayer.
 */
export function useContexteDepot(jeton: string) {
  return useQuery<ContexteDepot, ErreurApi>({
    // Le jeton dans la clé : un autre lien, une autre étude, jamais le contexte en cache.
    queryKey: ["phasage", "depot-contexte", jeton],
    queryFn: ({ signal }) => lireContexteDepot(jeton, signal),
    retry: false,
    staleTime: Infinity,
  });
}
