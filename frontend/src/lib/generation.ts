/**
 * Ce que la génération dit, et ce qu'il reste à en faire côté écran — GEN-04 à GEN-07.
 *
 * Le serveur rédige tout ce qui est rédigeable : le libellé d'une donnée manquante, sa
 * provenance, la phrase qui dit où la corriger, le message d'une régénération et l'avenant
 * qu'elle suggère. Ce module ne retraduit rien de tout cela. Il fait deux choses, et elles
 * seules :
 *
 *   • **regrouper** les données manquantes par provenance, parce que l'endroit où corriger
 *     est ce qui organise le travail — trois propriétés HubSpot se corrigent d'un seul
 *     passage dans le CRM ;
 *   • **relire** les refus qui portent les mêmes informations que l'aperçu, pour les
 *     afficher de la même façon : une génération refusée après un aperçu favorable (les
 *     données ont bougé entre-temps) ne doit pas se lire comme une panne.
 */
import { ErreurApi } from "@etic-insa/auth";
import { grouperPar, type Groupe } from "@etic-insa/ui";
import type { DonneeManquante, TypeAvenant } from "../types/api";
import { confirmationRequise, texte } from "./erreurs";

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
  if (!(erreur instanceof ErreurApi)) return [];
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
        destination: destinationDuRefus(donnee["destination"]),
      },
    ];
  });
}

/** La `destination` d'une donnée manquante d'un refus ; `null` si elle manque ou est mal
 *  formée : la donnée s'affiche alors sans son bouton. */
function destinationDuRefus(valeur: unknown): DonneeManquante["destination"] {
  const destination = (valeur ?? {}) as Record<string, unknown>;
  const libelle = texte(destination["libelle"]);
  const onglet = texte(destination["onglet"]);
  const valide = ONGLETS_DESTINATION.find((connu) => connu === onglet);
  return libelle === null || valide === undefined ? null : { libelle, onglet: valide };
}

type OngletDestination = NonNullable<DonneeManquante["destination"]>["onglet"];

/** Les onglets d'une destination, tenus complets par le contrat : un onglet ajouté côté
 *  serveur fait échouer la compilation après `gen:api`. */
const ONGLETS_CONNUS = {
  documents: true,
  intervenants: true,
  contenu: true,
  phasage: true,
  tresorerie: true,
} satisfies Record<OngletDestination, true>;
const ONGLETS_DESTINATION = Object.keys(ONGLETS_CONNUS) as OngletDestination[];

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
  const codeAffiche = texte(brut["code_affiche"]) ?? code;
  const libelle = texte(brut["libelle"]);
  const id = brut["id"];
  return typeof id === "number" && code !== null && codeAffiche !== null && libelle !== null
    ? { id, code, code_affiche: codeAffiche, libelle }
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
  if (!(erreur instanceof ErreurApi)) return null;
  const champ = confirmationRequise(erreur);
  if (!champ) return null;
  return {
    message: champ.msg ?? erreur.message,
    avenant: typeAvenant(erreur.details?.["avenant"]),
  };
}

/**
 * Vrai pour le refus de GEN-19 : une photo de membre attendue par le template manque sur sa
 * fiche ETIC Members, et la génération est partie sans l'accord `sans_photo` — 422 sur ce champ,
 * au même motif machine que la confirmation. L'aperçu rafraîchi en porte la demande.
 */
export function refusSansPhoto(erreur: unknown): boolean {
  return erreur instanceof ErreurApi && confirmationRequise(erreur, "body.sans_photo") !== null;
}

/** `details.raison` des refus 409 qui disent que l'étude a bougé depuis l'aperçu : le brouillon
 *  à remplacer a changé, une génération concurrente du même document, un avenant ou un numéro
 *  d'intervenant pris entre-temps. Chaînes machine du serveur (`services/nommage.py`). */
const RAISONS_APERCU_PERIME: ReadonlySet<unknown> = new Set([
  "brouillon_modifie",
  "brouillon_concurrent",
  "avenant_concurrent",
  "numero_intervenant_concurrent",
]);

/**
 * Vrai si le refus d'une génération rend l'aperçu périmé : la confirmation requise (GEN-06),
 * l'accord de générer sans photo (GEN-19) ou l'une des raisons de conflit ci-dessus. L'écran
 * revérifie alors, pour montrer l'aperçu à jour ; tout autre refus garde l'aperçu, qu'il ne
 * contredit pas.
 */
export function refusRendApercuPerime(erreur: unknown): boolean {
  if (!(erreur instanceof ErreurApi)) return false;
  return (
    refusConfirmation(erreur) !== null ||
    refusSansPhoto(erreur) ||
    (erreur.code === "conflict" && RAISONS_APERCU_PERIME.has(erreur.details?.["raison"]))
  );
}

/**
 * Vrai si le refus d'une correction de la fenêtre de génération (GEN-17) dit que sa répartition
 * omet un intervenant ajouté dans HubSpot pendant que la fenêtre était ouverte
 * (`correction_incoherente`, écart `repartition_a_saisir`) : rien n'est écrit, et la correction
 * revérifie, ce qui ajoute l'intervenant à l'éditeur. Lu par la correction seulement : tout autre
 * refus de la correction garde l'aperçu.
 */
export function refusRepartitionASaisir(erreur: unknown): boolean {
  if (!(erreur instanceof ErreurApi) || erreur.code !== "conflict") return false;
  const ecarts = erreur.details?.["ecarts"];
  return (
    erreur.details?.["raison"] === "correction_incoherente" &&
    Array.isArray(ecarts) &&
    ecarts.includes("repartition_a_saisir")
  );
}
