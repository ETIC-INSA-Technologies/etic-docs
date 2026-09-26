import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import type { ApiError } from "../api/client";
import {
  abandonnerPhasage,
  appliquerPhasage,
  completerPhasage,
  deposerAvecJeton,
  deposerDepuisAdmin,
  getEtatPhasage,
  reverifierPhasage,
} from "../api/phasage";
import type { AnalysePhasage, EtatPhasage } from "../types/api";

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
/** Nombre d'interrogations rapprochées avant de passer en veille (≈ 2 min). */
export const NB_INTERROGATIONS_RAPIDES = 40;

/**
 * Délai avant la prochaine interrogation, ou `false` pour ne plus interroger.
 *
 * Fonction pure, exportée pour être testée : la cadence est une décision, pas un
 * détail de câblage. `consecutives` est le nombre d'interrogations déjà faites
 * SANS quitter `en_cours` ; il est remis à zéro dès que l'état change, si bien
 * qu'un « compléter » qui rouvre une analyse repart à la cadence rapprochée.
 */
export function intervalleInterrogation(
  analyse: AnalysePhasage | null | undefined,
  consecutives: number,
): number | false {
  if (!analyseEnCours(analyse)) return false;
  return consecutives < NB_INTERROGATIONS_RAPIDES ? INTERVALLE_RAPIDE_MS : INTERVALLE_LENT_MS;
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
export function useEtatPhasage(etudeId: string) {
  // Compteur d'interrogations consécutives en `en_cours`. Une `ref` plutôt qu'un
  // état : le faire varier ne doit pas déclencher de rendu, et le compteur de
  // react-query (`dataUpdateCount`) ne se remet jamais à zéro — une analyse
  // relancée après un complément cesserait d'être suivie.
  const consecutives = useRef(0);

  return useQuery<EtatPhasage, ApiError>({
    queryKey: clesPhasage.etat(etudeId),
    queryFn: ({ signal }) => getEtatPhasage(etudeId, signal),
    enabled: etudeId !== "",
    // Une analyse peut changer d'état à tout instant : la garder « fraîche »
    // ferait afficher un état périmé au retour sur la page.
    staleTime: 0,
    refetchInterval: (requete) => {
      const analyse = requete.state.data?.analyse ?? null;
      if (!analyseEnCours(analyse)) {
        consecutives.current = 0;
        return false;
      }
      consecutives.current += 1;
      return intervalleInterrogation(analyse, consecutives.current);
    },
  });
}

/**
 * Invalidation commune à toutes les actions de phasage.
 *
 * `onSettled` et non `onSuccess` : un refus laisse rarement l'analyse où elle
 * était — une application refusée l'a remise `en_attente`, une revérification
 * que HubSpot a fait échouer lui a posé son erreur. Ne relire qu'en cas de
 * succès afficherait un état que le serveur ne porte plus.
 */
function useActionPhasage<T>(
  etudeId: string,
  action: (variables: T) => Promise<AnalysePhasage>,
  apresSucces?: (queryClient: ReturnType<typeof useQueryClient>) => void,
) {
  const queryClient = useQueryClient();
  return useMutation<AnalysePhasage, ApiError, T>({
    mutationFn: action,
    onSuccess: () => apresSucces?.(queryClient),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: clesPhasage.etat(etudeId) });
    },
  });
}

/** PHA-01, ADM-06 — dépôt d'un phasage depuis l'admin. Le formulaire porte
 *  `fichier`, `etude_id` et, pour une reprise de zéro, `reprise`. */
export function useDeposerPhasage(etudeId: string) {
  return useActionPhasage<FormData>(etudeId, deposerDepuisAdmin);
}

/** PHA-05 — revérification, sans nouvel appel au fournisseur d'IA. */
export function useReverifierPhasage(etudeId: string) {
  return useActionPhasage<void>(etudeId, () => reverifierPhasage(etudeId));
}

/** PHA-05 — contexte complémentaire : l'analyse repasse `en_cours` et le suivi reprend. */
export function useCompleterPhasage(etudeId: string) {
  return useActionPhasage<string>(etudeId, (contexte) => completerPhasage(etudeId, contexte));
}

/**
 * PHA-06 — la confirmation. Elle REMPLACE les blocs de provenance phasage du
 * JSON d'étude : le JSON affiché par l'onglet voisin est donc à relire, et les
 * incohérences de l'étude avec sa transaction ont pu changer avec lui.
 */
export function useAppliquerPhasage(etudeId: string) {
  return useActionPhasage<void>(etudeId, () => appliquerPhasage(etudeId), (queryClient) => {
    void queryClient.invalidateQueries({ queryKey: ["etudes", "json", etudeId] });
    void queryClient.invalidateQueries({ queryKey: ["incoherences"] });
  });
}

/** Ferme l'analyse ouverte sans rien écrire. */
export function useAbandonnerPhasage(etudeId: string) {
  return useActionPhasage<void>(etudeId, () => abandonnerPhasage(etudeId));
}

/**
 * AUTH-09 — dépôt depuis la page ouverte par le lien, hors de toute session.
 *
 * Aucune invalidation, aucun cache : cette page ne connaît qu'une action et ne
 * lit rien d'autre. Le lien étant à usage unique, il n'y a pas non plus de
 * seconde tentative à préparer — l'utilisateur en redemande un depuis la carte.
 */
export function useDeposerAvecJeton() {
  return useMutation<AnalysePhasage, ApiError, FormData>({ mutationFn: deposerAvecJeton });
}
