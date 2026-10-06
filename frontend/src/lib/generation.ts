/**
 * Ce que la génération dit, et ce qu'il reste à en faire côté écran — GEN-04 à GEN-08.
 *
 * Le serveur rédige tout ce qui est rédigeable : le libellé d'une donnée manquante, sa
 * provenance, la phrase qui dit où la corriger, le message d'une régénération, l'avenant
 * qu'elle suggère, l'avertissement d'un taux inhabituel et les seuils qui le définissent.
 * Ce module ne retraduit rien de tout cela. Il fait trois choses, et elles seules :
 *
 *   • **regrouper** les données manquantes par provenance, parce que l'endroit où corriger
 *     est ce qui organise le travail — trois propriétés HubSpot se corrigent d'un seul
 *     passage dans le CRM ;
 *   • **relire** les refus qui portent les mêmes informations que l'aperçu, pour les
 *     afficher de la même façon : une génération refusée après un aperçu favorable (les
 *     données ont bougé entre-temps) ne doit pas se lire comme une panne ;
 *   • **borner** la saisie d'un taux de rétribution, avec les seuils SERVIS — les recopier
 *     ici les ferait diverger le jour où ils changent.
 */
import { ApiError } from "../api/client";
import type { DonneeManquante, FenetreRetribution, TypeAvenant } from "../types/api";
import { confirmationRequise, texte } from "./erreurs";
import { grouperPar, type Groupe } from "./grouper";

/** `details.raison` d'une génération refusée faute de données (GEN-04) : chaîne machine
 *  stable du serveur, jamais un texte affiché. */
const RAISON_DONNEES_MANQUANTES = "donnees_manquantes";

/* -- Données manquantes (GEN-04) ------------------------------------------ */

/**
 * Données manquantes regroupées par provenance, dans l'ordre où le serveur les donne.
 *
 * La clé du groupe vaut `hubspot`, `phasage`, `retribution`, `annuaire` ou `configuration` :
 * c'est ce qui dit où aller corriger. Le groupe est nommé par `origine_libelle`, jamais par
 * une table locale — une provenance ajoutée côté serveur s'affiche alors sans rien changer
 * ici.
 */
export function grouperDonneesManquantes(
  donnees: readonly DonneeManquante[],
): Groupe<DonneeManquante>[] {
  return grouperPar(
    donnees,
    (donnee) => donnee.origine,
    (donnee) => donnee.origine_libelle,
  );
}

/**
 * Données manquantes portées par un refus de génération (409), ou une liste vide.
 *
 * Le refus porte exactement ce que porte l'aperçu, pour être affiché de la même façon : une
 * génération peut être refusée après un aperçu favorable si HubSpot a changé entre-temps.
 * Une entrée mal formée est ignorée plutôt que de faire échouer l'affichage du refus —
 * NFR-06 : il n'existe aucun chemin de rendu qui aboutisse à un écran vide.
 */
export function donneesManquantesDuRefus(erreur: unknown): DonneeManquante[] {
  if (!(erreur instanceof ApiError)) return [];
  if (erreur.details?.["raison"] !== RAISON_DONNEES_MANQUANTES) return [];
  const entrees = erreur.details["donnees_manquantes"];
  if (!Array.isArray(entrees)) return [];
  return entrees.flatMap((entree) => {
    const donnee = (entree ?? {}) as Record<string, unknown>;
    const libelle = texte(donnee["libelle"]);
    const message = texte(donnee["message"]);
    if (libelle === null || message === null) return [];
    return [
      {
        cle: texte(donnee["cle"]) ?? "",
        source: texte(donnee["source"]),
        libelle,
        origine: texte(donnee["origine"]) ?? "",
        origine_libelle: texte(donnee["origine_libelle"]) ?? "",
        message,
      },
    ];
  });
}

/* -- Régénération (GEN-06) ------------------------------------------------ */

/** Ce qu'un refus de confirmation dit : la phrase du serveur et l'avenant qu'il suggère. */
export interface RefusConfirmation {
  message: string;
  /** Type d'avenant suggéré, `null` quand aucun ne complète le type régénéré. */
  avenant: TypeAvenant | null;
}

/** Le type d'avenant porté par un refus, ou `null` s'il est absent ou mal formé. */
function typeAvenant(valeur: unknown): TypeAvenant | null {
  const brut = (valeur ?? {}) as Record<string, unknown>;
  const code = texte(brut["code"]);
  const libelle = texte(brut["libelle"]);
  const id = brut["id"];
  return typeof id === "number" && code !== null && libelle !== null
    ? { id, code, libelle }
    : null;
}

/**
 * Le refus de GEN-06, ou `null` si l'erreur est d'une autre nature.
 *
 * Sans `confirmation: true`, la régénération d'un document envoyé ou signé revient en 422
 * sur le champ `confirmation`. Le motif MACHINE le distingue d'un autre refus de
 * validation ; les extras (`avenant`) sont posés à la racine de `details`, à côté de
 * `errors`, comme pour tout refus de champ du serveur.
 */
export function refusConfirmation(erreur: unknown): RefusConfirmation | null {
  if (!(erreur instanceof ApiError)) return null;
  const champ = confirmationRequise(erreur);
  if (!champ) return null;
  return {
    message: champ.msg ?? erreur.message,
    avenant: typeAvenant(erreur.details?.["avenant"]),
  };
}

/* -- Rétribution (GEN-08) ------------------------------------------------- */

/** Un taux saisi, tel qu'il peut partir : entier de 0 à 100, ou `null` tant qu'il n'est pas
 *  saisi. Une saisie non entière ou hors bornes n'est pas un taux — le serveur la refuse. */
export function tauxSaisi(valeur: string): number | null {
  const rogne = valeur.trim();
  if (rogne === "" || !/^\d{1,3}$/.test(rogne)) return null;
  const nombre = Number(rogne);
  return nombre >= 0 && nombre <= 100 ? nombre : null;
}

/**
 * Vrai si le taux sort de l'intervalle usuel : l'écran **avertit sans bloquer** (GEN-08).
 *
 * Les seuils viennent de la fenêtre servie, jamais d'une constante recopiée : le jour où ils
 * changent, ils changent en un seul endroit — celui du serveur.
 */
export function tauxInhabituel(taux: number | null, fenetre: FenetreRetribution): boolean {
  if (taux === null) return false;
  return taux < fenetre.seuil_usuel_min_pourcent || taux > fenetre.seuil_usuel_max_pourcent;
}
