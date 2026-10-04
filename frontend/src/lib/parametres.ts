/**
 * Règles partagées de l'écran des paramètres applicatifs (ADM-04).
 *
 * Ces fonctions reproduisent ce que fait le serveur, pour que l'écran refuse ou
 * compare EXACTEMENT comme lui — un écart ici se traduirait par un refus en
 * `400` inattendu, ou par un bouton « Enregistrer » qui reste actif sur une
 * valeur déjà enregistrée.
 */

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

/** Clés lues par le backend (`backend/app/services/parametres.py`) et présentées
 *  avec leur propre champ, hors du tableau générique : leur valeur a un sens
 *  métier qu'un JSON brut n'exprime pas — et celle d'un secret ne se réécrit
 *  même pas telle qu'elle s'affiche. */
export const CLE_POURCENTAGE_FRAIS_GESTION = "pourcentage.frais_gestion_defaut";
export const CLE_POURCENTAGE_ECO_PARTICIPATION = "pourcentage.eco_participation_defaut";
export const CLE_IA_CLE_API = "ia.cle_api";
export const CLE_IA_MODELE = "ia.modele";

export const CLES_REGLAGES: readonly string[] = [
  CLE_POURCENTAGE_FRAIS_GESTION,
  CLE_POURCENTAGE_ECO_PARTICIPATION,
  CLE_IA_CLE_API,
  CLE_IA_MODELE,
];

/**
 * Aperçu d'un secret servi par l'API, ou `null` si la valeur n'en est pas un.
 *
 * Un secret d'intégration n'est jamais renvoyé en clair (NFR-02) : sa valeur
 * arrive sous la forme `{"secret": true, "apercu": "sk-ant…"}`. Le contrat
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

/** Bornes d'une clé API, copiées de `_LONGUEUR_MIN_CLE_API` / `_LONGUEUR_MAX_CLE_API`. */
export const LONGUEUR_MIN_CLE_API = 16;
export const LONGUEUR_MAX_CLE_API = 500;

/** Vrai si le serveur acceptera cette clé API — longueur mesurée sans les espaces
 *  de bord, qu'il retire lui aussi avant de chiffrer. */
export function cleApiValide(texte: string): boolean {
  const saisie = texte.trim();
  return saisie.length >= LONGUEUR_MIN_CLE_API && saisie.length <= LONGUEUR_MAX_CLE_API;
}

/** Copie de `_MOTIF_MODELE_IA` : identifiant de modèle, sans espace (`claude-opus-5`). */
const MOTIF_MODELE_IA = /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/;

export function modeleIaValide(texte: string): boolean {
  return MOTIF_MODELE_IA.test(texte);
}

/**
 * Frais par défaut : saisis et stockés en POURCENTAGE du prix total signé
 * de l'étude, frais compris (ADM-04, §5.4.4) — 15 pour 15 %.
 *
 * Le JSON d'étude porte, lui, des montants en euros, que le serveur calcule
 * depuis ce réglage quand ni la carte ni la transaction n'en fixent un
 * (décision du 2026-10-04). Le serveur exige un nombre fini, de 0 inclus à
 * 100 exclu (`pourcentage_valide`) — ce que ce module reproduit à l'identique.
 */
const DECIMALES_POURCENTAGE = 2;

/** Pourcentage lu dans une saisie libre, ou `null` si ce n'est pas un nombre.
 *  Tolère la virgule décimale, les espaces et un « % » final. */
export function analyserPourcentage(texte: string): number | null {
  const saisie = texte.trim().replace(/\s/g, "").replace(/%$/, "").replace(",", ".");
  if (saisie === "") return null;
  const nombre = Number(saisie);
  return Number.isFinite(nombre) ? nombre : null;
}

/** Copie de `pourcentage_valide` : de 0 inclus à 100 exclu. Des frais négatifs
 *  allégeraient le devis, et 100 % ne laisserait rien aux phases. */
export function pourcentageValide(pourcentage: number): boolean {
  return Number.isFinite(pourcentage) && pourcentage >= 0 && pourcentage < 100;
}

/** Pourcentage à envoyer au serveur : arrondi au centième, pour qu'une décimale
 *  flottante parasite ne rallume pas « Enregistrer » sur une valeur enregistrée. */
export function pourcentageArrondi(pourcentage: number): number {
  return Number(pourcentage.toFixed(DECIMALES_POURCENTAGE));
}

/** Pourcentage à afficher pour une valeur enregistrée : 15 → « 15 », 2.5 → « 2,5 ».
 *  Chaîne vide si la valeur stockée n'est pas un nombre — champ laissé vide
 *  plutôt qu'un « NaN » présenté comme un réglage. */
export function pourcentageDepuisValeur(valeur: unknown): string {
  if (typeof valeur !== "number" || !Number.isFinite(valeur)) return "";
  return valeur.toLocaleString("fr-FR", {
    maximumFractionDigits: DECIMALES_POURCENTAGE,
    useGrouping: false,
  });
}
