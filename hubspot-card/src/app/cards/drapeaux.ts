/**
 * Drapeaux d'écriture de la carte, dérivés du seul contexte : droit `eticdocs.write` (AUTH-06) et
 * actions que ferment les incohérences ouvertes (§5.1.1, MET-10).
 *
 * Purement cosmétiques : le serveur fait autorité et refuse de toute façon (403, 409). Ils évitent
 * de proposer un bouton voué à l'échec. Fonction pure, sans React : toute carte qui montre ou
 * masque une écriture calcule la même chose.
 */

import {
  ACTION_APERCU,
  ACTION_PHASAGE,
  type ContexteCarte,
} from './api/types.ts';
import { PERMISSION_WRITE } from './config.ts';

/** Motif des écritures masquées tant que le contexte lu en base n'est pas vérifié. */
export const MOTIF_VERIFICATION = 'Vérification avec HubSpot en cours…';

export interface DrapeauxEcriture {
  /**
   * AUTH-06 — le compte lié détient `eticdocs.write`. **Défaut fermé** : permissions inconnues
   * ⇒ faux.
   */
  peutEcrire: boolean;
  /**
   * Le contexte affiché est celui lu en base seule (`verifie: false`), en attendant la
   * vérification de cohérence (§5.1.1) : toute écriture reste masquée jusqu'au contexte vérifié.
   */
  verificationEnCours: boolean;
  /**
   * `peutEcrire` et contexte vérifié : « Rafraîchir la synchro », qu'aucune incohérence ne ferme
   * — c'est elle qui lève une incohérence corrigée dans HubSpot.
   */
  synchroOuverte: boolean;
  /**
   * `peutEcrire`, contexte vérifié, et aucune incohérence ouverte qui ferme une action (`actions_fermees`) : la
   * carte reste consultable pendant une incohérence mais n'offre plus d'écriture. La correction,
   * elle, reste offerte : c'est précisément l'action qui débloque les écritures. Une incohérence
   * qui ne ferme aucune action (livrable à rattacher) se signale sans fermer l'écriture.
   */
  ecritureOuverte: boolean;
  /**
   * `peutEcrire` et aucune incohérence ouverte qui ferme l'aperçu (`ACTION_APERCU`) : les
   * fenêtres de génération s'ouvrent. Un contenu incohérent ne les ferme pas — leur correction
   * peut le réparer, et leur aperçu dit la génération refusée (MET-10, GEN-17) —, tandis qu'il
   * ferme la rétribution, les frais et le reste (`ecritureOuverte`).
   */
  generationOuverte: boolean;
  /**
   * `peutEcrire` et aucune incohérence ouverte qui ferme le phasage (`ACTION_PHASAGE`) : dépôt,
   * revérification, complément et application restent proposés. Un contenu incohérent ne les
   * ferme pas : c'est en reprenant le phasage qu'on le corrige (MET-10).
   */
  phasageOuvert: boolean;
}

export function drapeauxEcriture(
  contexte: ContexteCarte | null,
): DrapeauxEcriture {
  const peutEcrire = (contexte?.permissions ?? []).includes(PERMISSION_WRITE);
  const verificationEnCours = contexte?.verifie === false;
  const ouvrable = peutEcrire && !verificationEnCours;
  const incoherences = contexte?.incoherences ?? [];
  return {
    peutEcrire,
    verificationEnCours,
    synchroOuverte: ouvrable,
    ecritureOuverte:
      ouvrable &&
      !incoherences.some(
        (incoherence) => incoherence.actions_fermees.length > 0,
      ),
    generationOuverte:
      ouvrable &&
      !incoherences.some((incoherence) =>
        incoherence.actions_fermees.includes(ACTION_APERCU),
      ),
    phasageOuvert:
      ouvrable &&
      !incoherences.some((incoherence) =>
        incoherence.actions_fermees.includes(ACTION_PHASAGE),
      ),
  };
}
