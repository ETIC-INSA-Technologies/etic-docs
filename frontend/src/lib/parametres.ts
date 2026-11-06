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
export const CLE_IA_EFFORT = "ia.effort";
export const CLE_POURCENTAGE_ACOMPTE = "pourcentage.acompte_defaut";
export const CLE_DUREE_RECETTE_INTERMEDIAIRE = "duree_recette_intermediaire_semaines";
export const CLE_DUREE_RECETTE_FINALE = "duree_recette_finale_semaines";
export const CLE_DELAI_VALIDITE_PROPOSITION = "delai_validite_proposition_jours";
export const CLE_SIGNATURE_ADRESSE_PRESIDENT = "signature.adresse_president";
export const CLE_PRIX_JEH_DEFAUT = "montant.prix_jeh_defaut";
export const CLE_SIGNATURE_VALIDITE_JOURS = "signature.validite_jours";
export const CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS = "signature.rappel_expiration_jours";
export const CLE_SLACK_CANAL_ALERTES = "slack.canal_alertes";
export const CLE_SEUIL_FRAICHEUR_HEURES = "seuil.fraicheur_heures";

export const CLES_REGLAGES: readonly string[] = [
  CLE_SEUIL_FRAICHEUR_HEURES,
  CLE_SIGNATURE_ADRESSE_PRESIDENT,
  CLE_POURCENTAGE_FRAIS_GESTION,
  CLE_POURCENTAGE_ECO_PARTICIPATION,
  CLE_PRIX_JEH_DEFAUT,
  CLE_IA_CLE_API,
  CLE_IA_MODELE,
  CLE_IA_EFFORT,
  CLE_POURCENTAGE_ACOMPTE,
  CLE_DUREE_RECETTE_INTERMEDIAIRE,
  CLE_DUREE_RECETTE_FINALE,
  CLE_DELAI_VALIDITE_PROPOSITION,
  CLE_SIGNATURE_VALIDITE_JOURS,
  CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS,
  CLE_SLACK_CANAL_ALERTES,
];

/** Copie de `DUREE_RECETTE_SEMAINES_MAX` : une recette dure de 1 à 52 semaines entières. */
export const DUREE_RECETTE_MAX_SEMAINES = 52;

/** Copie de `DELAI_VALIDITE_PROPOSITION_JOURS_MAX` : une proposition vaut de 1 à 365 jours. */
export const DELAI_VALIDITE_MAX_JOURS = 365;

/** Copie de `SIGNATURE_VALIDITE_JOURS_MAX` : une demande de signature reste signable de 1 à 365 jours. */
export const SIGNATURE_VALIDITE_MAX_JOURS = 365;

/** Copie de `SIGNATURE_RAPPEL_EXPIRATION_JOURS_MAX` : le rappel part de 1 à 30 jours avant l'échéance. */
export const SIGNATURE_RAPPEL_MAX_JOURS = 30;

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

/** Copie de `duree_recette_valide` : un entier de 1 à 52. */
export function dureeRecetteValide(semaines: number): boolean {
  return entierEntre(semaines, DUREE_RECETTE_MAX_SEMAINES);
}

/** Copie de `_entier_entre` : un entier de 1 à `maximum`. */
export function entierEntre(nombre: number, maximum: number): boolean {
  return Number.isInteger(nombre) && nombre >= 1 && nombre <= maximum;
}

/** Copie de `delai_validite_valide` : un entier de 1 à 365. */
export function delaiValiditeValide(jours: number): boolean {
  return entierEntre(jours, DELAI_VALIDITE_MAX_JOURS);
}

/** Copie de `validite_signature_valide` : un entier de 1 à 365. */
export function signatureValiditeValide(jours: number): boolean {
  return entierEntre(jours, SIGNATURE_VALIDITE_MAX_JOURS);
}

/** Copie de `rappel_expiration_valide` : un entier de 1 à 30. */
export function signatureRappelValide(jours: number): boolean {
  return entierEntre(jours, SIGNATURE_RAPPEL_MAX_JOURS);
}

/** Copie de `seuil_heures_valide` : un nombre d'heures strictement positif. */
export function seuilFraicheurValide(heures: number): boolean {
  return Number.isFinite(heures) && heures > 0;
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

/** Copie de `EFFORTS_IA`, du plus rapide au plus approfondi, avec leur libellé. */
export const EFFORTS_IA: readonly { valeur: string; libelle: string }[] = [
  { valeur: "low", libelle: "Faible — le plus rapide" },
  { valeur: "medium", libelle: "Moyen" },
  { valeur: "high", libelle: "Élevé — le plus lent" },
];

/** Copie de `EFFORT_IA_DEFAUT`. */
export const EFFORT_IA_DEFAUT = "low";

/**
 * Frais par défaut : saisis et stockés en POURCENTAGE du montant total
 * de l'étude, frais compris (ADM-04, §5.4.4) — 15 pour 15 %.
 *
 * La transaction HubSpot porte, elle, des montants en euros, qu'ETIC Docs y
 * écrit depuis ce réglage à l'import du phasage, pour un frais sans règle fixée
 * dans la carte que la transaction ne porte pas (§15.39). Le serveur exige un nombre fini, de 0 inclus à
 * 100 exclu (`pourcentage_valide`) — ce que ce module reproduit à l'identique.
 */
const DECIMALES_POURCENTAGE = 2;

/** Copie de `pourcentage_valide` : de 0 inclus à 100 exclu. Des frais négatifs
 *  allégeraient le devis, et 100 % ne laisserait rien aux phases. */
export function pourcentageValide(pourcentage: number): boolean {
  return Number.isFinite(pourcentage) && pourcentage >= 0 && pourcentage < 100;
}

/** Acompte par défaut : de 1 à 99 inclus — ce que le serveur accepte pour
 *  `pourcentage.acompte_defaut`, au centième (la saisie est arrondie avant l'envoi). */
export function pourcentageAcompteValide(pourcentage: number): boolean {
  return Number.isFinite(pourcentage) && pourcentage >= 1 && pourcentage <= 99;
}

/** Pourcentage ou prix à envoyer au serveur : arrondi au centième, pour qu'une
 *  décimale flottante parasite ne rallume pas « Enregistrer » sur une valeur
 *  enregistrée. */
export function arrondiAuCentieme(nombre: number): number {
  return Number(nombre.toFixed(DECIMALES_POURCENTAGE));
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
 * Prix du JEH par défaut (ADM-04, PHA-04), en euros : celui d'une phase dont
 * le phasage technique ne donne pas le prix. Copie de `prix_jeh_valide` :
 * strictement positif, au centime, au plus `PRIX_JEH_MAXIMUM`
 * (`backend/app/core/constants.py`) — la saisie est arrondie au centime avant
 * l'envoi.
 */
export const PRIX_JEH_MAXIMUM = 5000;

/** Vrai si le serveur acceptera ce prix une fois arrondi au centime. */
export function prixJehValide(prix: number): boolean {
  if (!Number.isFinite(prix)) return false;
  const envoye = arrondiAuCentieme(prix);
  return envoye > 0 && envoye <= PRIX_JEH_MAXIMUM;
}
