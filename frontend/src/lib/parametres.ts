/**
 * Règles partagées de l'écran des paramètres applicatifs (ADM-04).
 *
 * Ce qu'admet un réglage du registre — bornes d'un nombre, message de refus, défaut — est servi
 * par le serveur (`GET /parametres/reglages`, `nombreAdmis`). Ce module ne garde que l'analyse de
 * la saisie (nombre à la française, forme d'un identifiant ou d'une adresse) et la comparaison
 * avec ce qui est enregistré : un écart ici se traduirait par un refus inattendu, ou par un
 * bouton « Enregistrer » qui reste actif sur une valeur déjà enregistrée.
 */

import type { ReglageParametre } from "../types/api";

/** Copie de `_MOTIF_CLE` et `_LONGUEUR_MAX_CLE` (`backend/app/services/parametres.py`) :
 *  `snake_case`, segments éventuellement séparés par des points (`pourcentage.frais_gestion_defaut`). */
const MOTIF_CLE_PARAMETRE = /^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$/;
export const LONGUEUR_MAX_CLE_PARAMETRE = 80;

/** Vrai si le serveur acceptera cette clé. */
export function cleParametreValide(cle: string): boolean {
  return cle.length <= LONGUEUR_MAX_CLE_PARAMETRE && MOTIF_CLE_PARAMETRE.test(cle);
}

/**
 * Forme canonique d'une valeur JSON : clés d'objet triées, aucun espace.
 *
 * Le serveur ne conserve pas la saisie mais la VALEUR : `{ "a" : 1 }` revient
 * `{"a":1}`, et PostgreSQL (`jsonb`) réordonne en plus les clés d'un objet.
 * Comparer deux formes canoniques, c'est comparer ce que le serveur stocke.
 */
export function formeCanonique(valeur: unknown): string {
  return JSON.stringify(trierCles(valeur));
}

function trierCles(valeur: unknown): unknown {
  if (Array.isArray(valeur)) return valeur.map(trierCles);
  if (valeur !== null && typeof valeur === "object") {
    return Object.fromEntries(
      Object.keys(valeur)
        .sort()
        .map((cle) => [cle, trierCles((valeur as Record<string, unknown>)[cle])]),
    );
  }
  return valeur;
}

/* -- Réglages à libellé et validation propres (ADM-04) ---------------------- */

/** Clés du registre que la page présente chacune dans son champ, hors du tableau générique :
 *  leur valeur a un sens métier qu'un JSON brut n'exprime pas — et celle d'un secret ne se
 *  réécrit même pas telle qu'elle s'affiche. Le registre lui-même est servi par le serveur. */
export const CLE_POURCENTAGE_FRAIS_GESTION = "pourcentage.frais_gestion_defaut";
export const CLE_POURCENTAGE_ECO_PARTICIPATION = "pourcentage.eco_participation_defaut";
export const CLE_IA_CLE_API = "ia.cle_api";
export const CLE_IA_MODELE = "ia.modele";
export const CLE_IA_EFFORT = "ia.effort";
export const CLE_POURCENTAGE_ACOMPTE = "pourcentage.acompte_defaut";
export const CLE_TAUX_RETRIBUTION_NORMAL_MIN = "retribution.taux_normal_min";
export const CLE_TAUX_RETRIBUTION_NORMAL_MAX = "retribution.taux_normal_max";
export const CLE_DUREE_RECETTE_INTERMEDIAIRE = "duree_recette_intermediaire_semaines";
export const CLE_DUREE_RECETTE_FINALE = "duree_recette_finale_semaines";
export const CLE_DELAI_VALIDITE_PROPOSITION = "delai_validite_proposition_jours";
export const CLE_SIGNATURE_ADRESSE_PRESIDENT = "signature.adresse_president";
export const CLE_PRIX_JEH_DEFAUT = "montant.prix_jeh_defaut";
export const CLE_SIGNATURE_VALIDITE_JOURS = "signature.validite_jours";
export const CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS = "signature.rappel_expiration_jours";
export const CLE_SLACK_CANAL_ALERTES = "slack.canal_alertes";
export const CLE_SEUIL_FRAICHEUR_HEURES = "seuil.fraicheur_heures";

/** Le nombre est admis par le registre du serveur : dans ses bornes, et entier s'il le faut. */
export function nombreAdmis(regle: ReglageParametre, nombre: number): boolean {
  const { minimum, minimum_exclu, maximum, maximum_exclu } = regle.bornes;
  return (
    Number.isFinite(nombre) &&
    (!regle.entier || Number.isInteger(nombre)) &&
    (minimum == null || nombre >= minimum) &&
    (minimum_exclu == null || nombre > minimum_exclu) &&
    (maximum == null || nombre <= maximum) &&
    (maximum_exclu == null || nombre < maximum_exclu)
  );
}

/** Nombre lu dans une saisie libre, ou `null` si ce n'est pas un nombre.
 *  Tolère la virgule décimale et les espaces ; avec `pourcentage`, un « % » final. */
export function analyserNombre(texte: string, pourcentage = false): number | null {
  let saisie = texte.trim().replace(/\s/g, "");
  if (pourcentage) saisie = saisie.replace(/%$/, "");
  saisie = saisie.replace(",", ".");
  if (saisie === "") return null;
  const nombre = Number(saisie);
  return Number.isFinite(nombre) ? nombre : null;
}

/** Copie de `_MOTIF_CANAL_SLACK` : identifiant de canal (`C0123ABCD`) ; vide, les alertes sont coupées. */
const MOTIF_CANAL_SLACK = /^[CG][A-Z0-9]{6,20}$/;

export function canalSlackValide(texte: string): boolean {
  return texte === "" || MOTIF_CANAL_SLACK.test(texte);
}

/**
 * Aperçu d'un secret servi par l'API, ou `null` si la valeur n'en est pas un.
 *
 * Un secret d'intégration n'est jamais renvoyé en clair (NFR-02) : sa valeur
 * arrive sous la forme `{"secret": true, "apercu": "sk-ant-api03-1FL...ZwAA"}`. Le contrat
 * généré type `valeur` en `unknown` — cette forme se reconnaît donc à
 * l'exécution, et l'aperçu est la SEULE chose qui puisse s'afficher.
 */
export function apercuSecret(valeur: unknown): string | null {
  if (valeur === null || typeof valeur !== "object" || Array.isArray(valeur)) return null;
  const objet = valeur as Record<string, unknown>;
  if (objet["secret"] !== true) return null;
  return typeof objet["apercu"] === "string" ? objet["apercu"] : null;
}

/**
 * Vrai si le secret servi est à ressaisir : l'API le dit `lisible: false`
 * quand il a été chiffré avec une autre clé que la clé courante du serveur.
 */
export function secretARessaisir(valeur: unknown): boolean {
  if (valeur === null || typeof valeur !== "object" || Array.isArray(valeur)) return false;
  const objet = valeur as Record<string, unknown>;
  return objet["secret"] === true && objet["lisible"] === false;
}

/** Copie de `_MOTIF_EMAIL` et `_LONGUEUR_MAX_EMAIL` : en ASCII, partie locale en `._%+-`,
 *  lettres et chiffres, domaine d'au moins deux segments non vides. */
const MOTIF_EMAIL = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/;
const LONGUEUR_MAX_EMAIL = 254;

export function emailValide(texte: string): boolean {
  return texte.length <= LONGUEUR_MAX_EMAIL && MOTIF_EMAIL.test(texte);
}

/** Valeur de `signature.adresse_president` (copie d'`adresse_president_valide`) : la case, et
 *  l'adresse gardée même décochée. */
export interface AdressePresident {
  active: boolean;
  email: string | null;
}

/** Réglage enregistré, ou `null` s'il est absent ou n'a pas la forme admise. */
export function adressePresidentDepuisValeur(valeur: unknown): AdressePresident | null {
  if (valeur === null || typeof valeur !== "object" || Array.isArray(valeur)) return null;
  const objet = valeur as Record<string, unknown>;
  const { active, email } = objet;
  if (Object.keys(objet).length !== 2 || typeof active !== "boolean") return null;
  if (email === null) return active ? null : { active, email };
  return typeof email === "string" && emailValide(email) ? { active, email } : null;
}

/** Bornes d'une clé API, copiées de `_LONGUEUR_MIN_CLE_API` / `_LONGUEUR_MAX_CLE_API`. */
export const LONGUEUR_MIN_CLE_API = 16;
export const LONGUEUR_MAX_CLE_API = 500;

/** Points de suspension d'un aperçu, copiés de `SUITE_APERCU` : aucune clé ne les porte. */
const SUITE_APERCU = "...";

/** Vrai si le serveur acceptera cette clé API — longueur mesurée sans les espaces
 *  de bord, qu'il retire lui aussi avant de chiffrer ; jamais un aperçu recopié. */
export function cleApiValide(texte: string): boolean {
  const saisie = texte.trim();
  return (
    saisie.length >= LONGUEUR_MIN_CLE_API &&
    saisie.length <= LONGUEUR_MAX_CLE_API &&
    !saisie.includes(SUITE_APERCU)
  );
}

/** Copie de `_MOTIF_MODELE_IA` : identifiant de modèle, sans espace (`claude-opus-5`). */
const MOTIF_MODELE_IA = /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/;

export function modeleIaValide(texte: string): boolean {
  return MOTIF_MODELE_IA.test(texte);
}

/** Copie de `EFFORTS_IA`, du plus rapide au plus approfondi : le libellé de la liste, et le
 *  nom court que cite l'infobulle du ↶ (« Faible »). */
export const EFFORTS_IA: readonly { valeur: string; libelle: string; court: string }[] = [
  { valeur: "low", libelle: "Faible — le plus rapide", court: "Faible" },
  { valeur: "medium", libelle: "Moyen", court: "Moyen" },
  { valeur: "high", libelle: "Élevé — le plus lent", court: "Élevé" },
];

/** Pourcentages et prix vont au centième. */
const DECIMALES_POURCENTAGE = 2;

/** Pourcentage, prix ou montant arrondi au centième, demi vers le haut sur son
 *  écriture à 9 décimales : la règle du serveur (`core/typographie.au_centime`,
 *  `backend/tests/parite_frais.json`). */
export function arrondiAuCentieme(nombre: number): number {
  // Au-delà, un flottant n'a plus de centimes (et `toFixed` passe en notation exponentielle).
  if (!Number.isFinite(nombre) || Math.abs(nombre) >= 1e15) return nombre;
  return (Math.sign(nombre) * Math.round(Number(`${Math.abs(nombre).toFixed(9)}e2`))) / 100;
}

/** Pourcentage ou prix à afficher pour une valeur enregistrée : 15 → « 15 »,
 *  2.5 → « 2,5 ». Chaîne vide si la valeur stockée n'est pas un nombre — champ
 *  laissé vide plutôt qu'un « NaN » présenté comme un réglage. */
export function nombreAuCentieme(valeur: unknown): string {
  if (typeof valeur !== "number" || !Number.isFinite(valeur)) return "";
  return valeur.toLocaleString("fr-FR", {
    maximumFractionDigits: DECIMALES_POURCENTAGE,
    useGrouping: false,
  });
}

/**
 * Prix du JEH d'une phase du JSON d'étude, saisi dans l'éditeur de corrections : copie de
 * `prix_jeh_admis` (`schemas/etude_json`) — strictement positif, au centime, au plus
 * `PRIX_JEH_MAXIMUM` (`backend/app/core/constants.py`). La saisie est arrondie au centime avant
 * l'envoi. (Le réglage du prix par défaut, lui, suit le registre : `nombreAdmis`.)
 */
export const PRIX_JEH_MAXIMUM = 5000;

/** Vrai si le serveur acceptera ce prix une fois arrondi au centime. */
export function prixJehValide(prix: number): boolean {
  if (!Number.isFinite(prix)) return false;
  const envoye = arrondiAuCentieme(prix);
  return envoye > 0 && envoye <= PRIX_JEH_MAXIMUM;
}
