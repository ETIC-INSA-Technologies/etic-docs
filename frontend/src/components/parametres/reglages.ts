import { type Unite, uniteAccordee } from "@etic-insa/ui";
import {
  CLE_DELAI_VALIDITE_PROPOSITION,
  CLE_DUREE_RECETTE_FINALE,
  CLE_DUREE_RECETTE_INTERMEDIAIRE,
  CLE_IA_CLE_API,
  CLE_IA_EFFORT,
  CLE_IA_MODELE,
  CLE_POURCENTAGE_ACOMPTE,
  CLE_POURCENTAGE_ECO_PARTICIPATION,
  CLE_POURCENTAGE_FRAIS_GESTION,
  CLE_PRIX_JEH_DEFAUT,
  CLE_SEUIL_FRAICHEUR_HEURES,
  CLE_SIGNATURE_ADRESSE_PRESIDENT,
  CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS,
  CLE_SIGNATURE_VALIDITE_JOURS,
  CLE_SLACK_CANAL_ALERTES,
  CLE_TAUX_RETRIBUTION_NORMAL_MAX,
  CLE_TAUX_RETRIBUTION_NORMAL_MIN,
  EFFORTS_IA,
  adressePresidentDepuisValeur,
  analyserNombre,
  arrondiAuCentieme,
  canalSlackValide,
  cleApiValide,
  emailValide,
  formeCanonique,
  modeleIaValide,
  nombreAdmis,
  nombreAuCentieme,
} from "../../lib/parametres";
import type { Parametre, ReglageParametre } from "../../types/api";

/*
 * Les réglages de la page Paramètres, sans rendu : pour chacun, ce que la saisie vaut — modifiée
 * ou non, fautive ou non, et ce qu'« Enregistrer » enverrait. La page réunit ces états en un
 * seul formulaire ; chaque champ montre le sien.
 */

/** Une écriture `PUT /parametres/{cle}`. */
export interface Envoi {
  cle: string;
  valeur: unknown;
}

/** Une saisie est modifiée — la quitter la perdrait — dès qu'elle a une erreur ou un envoi. */
export interface EtatReglage {
  /** Ce que le serveur refuserait : rien ne part tant qu'il en reste un. */
  erreur: string | null;
  /** Ce qu'« Enregistrer » enverrait ; `null` si rien n'a changé. */
  envoi: Envoi | null;
}

const INCHANGE: EtatReglage = { erreur: null, envoi: null };

function aCorriger(erreur: string): EtatReglage {
  return { erreur, envoi: null };
}

function aEnvoyer(cle: string, valeur: unknown): EtatReglage {
  return { erreur: null, envoi: { cle, valeur } };
}

/** La valeur enregistrée quand c'est une chaîne (canal, modèle), sinon vide. */
export function texteEnregistre(parametre: Parametre | undefined): string {
  return typeof parametre?.valeur === "string" ? parametre.valeur : "";
}

/* -- Nombres : pourcentages, montant, durées ------------------------------------------------ */

/**
 * Comment la page présente et lit un réglage chiffré. Ce qu'il admet — bornes, entier, message
 * de refus — et son défaut viennent du registre du serveur (`ReglageParametre`).
 */
export interface ReglageNombre {
  cle: string;
  libelle: string;
  /** Au pluriel dans le champ ; accordée au nombre dans l'infobulle du ↶. */
  unite: Unite;
  inputMode: "decimal" | "numeric";
  analyser: (texte: string) => number | null;
  /** Valeur envoyée au serveur. */
  arrondir: (nombre: number) => number;
  /** Texte initial du champ pour la valeur enregistrée. */
  depuis: (valeur: unknown) => string;
  /** Ce que le champ dit d'une valeur enregistrée inexploitable (`valeurInexploitable`). */
  indiceInexploitable: string;
  /** Une saisie qui n'est pas un nombre ; sans lui, le refus du registre. */
  messageNonNombre?: string;
}

const POURCENTAGE = {
  unite: { singulier: "%", pluriel: "%" },
  inputMode: "decimal",
  analyser: (texte: string) => analyserNombre(texte, true),
  arrondir: arrondiAuCentieme,
  depuis: nombreAuCentieme,
  indiceInexploitable:
    "La valeur enregistrée n'est pas un pourcentage\xa0: elle est ignorée tant qu'elle n'est pas corrigée ici.",
  messageNonNombre: "Ce pourcentage s'écrit en chiffres\xa0: 15 pour 15 %.",
} as const satisfies Partial<ReglageNombre>;

/** Un nombre entier (jours, semaines, euros) : une saisie qui n'en est pas un reçoit le refus du
 *  registre, qui le dit. */
function entier(unite: Unite, indiceInexploitable: string) {
  return {
    unite,
    inputMode: "numeric",
    analyser: (texte: string) => analyserNombre(texte),
    arrondir: (nombre: number) => nombre,
    depuis: (valeur: unknown) => (typeof valeur === "number" ? String(valeur) : ""),
    indiceInexploitable,
  } as const satisfies Partial<ReglageNombre>;
}

const JOURS: Unite = { singulier: "jour", pluriel: "jours" };
const SEMAINES: Unite = { singulier: "semaine", pluriel: "semaines" };

const DELAI_INEXPLOITABLE =
  "La valeur enregistrée n'est pas un délai admis\xa0: elle est ignorée tant qu'elle n'est pas corrigée ici.";

export const FRAIS_GESTION: ReglageNombre = {
  ...POURCENTAGE,
  cle: CLE_POURCENTAGE_FRAIS_GESTION,
  libelle: "Frais de gestion",
};

export const ECO_PARTICIPATION: ReglageNombre = {
  ...POURCENTAGE,
  cle: CLE_POURCENTAGE_ECO_PARTICIPATION,
  libelle: "Éco-participation",
};

/** Prix du JEH par défaut, en euros entiers (PHA-04) : une saisie décimale reçoit le refus du
 *  registre, qui le dit. */
export const PRIX_JEH: ReglageNombre = {
  ...entier(
    { singulier: "€", pluriel: "€" },
    "La valeur enregistrée n'est pas un prix admis\xa0: elle est ignorée tant qu'elle n'est pas corrigée ici.",
  ),
  cle: CLE_PRIX_JEH_DEFAUT,
  libelle: "Prix du JEH",
  analyser: (texte) => analyserNombre(texte.replace(/€\s*$/, "")),
  // Une ancienne valeur au centime, devenue inexploitable, s'affiche à la française (412,5).
  depuis: nombreAuCentieme,
  messageNonNombre: "Le prix du JEH s'écrit en chiffres\xa0: 450 pour 450 €.",
};

/** L'acompte par défaut, au centième. */
export const ACOMPTE: ReglageNombre = {
  ...POURCENTAGE,
  cle: CLE_POURCENTAGE_ACOMPTE,
  libelle: "Acompte",
};

const RECETTE = entier(
  SEMAINES,
  "La valeur enregistrée n'est pas une durée admise\xa0: elle est ignorée tant qu'elle n'est pas corrigée ici.",
);

export const RECETTE_INTERMEDIAIRE: ReglageNombre = {
  ...RECETTE,
  cle: CLE_DUREE_RECETTE_INTERMEDIAIRE,
  libelle: "Recette d'un livrable intermédiaire",
};

export const RECETTE_FINALE: ReglageNombre = {
  ...RECETTE,
  cle: CLE_DUREE_RECETTE_FINALE,
  libelle: "Recette du livrable final",
};

export const VALIDITE_PROPOSITION: ReglageNombre = {
  ...entier(JOURS, DELAI_INEXPLOITABLE),
  cle: CLE_DELAI_VALIDITE_PROPOSITION,
  libelle: "Validité d'une proposition",
};

export const VALIDITE_SIGNATURE: ReglageNombre = {
  ...entier(JOURS, DELAI_INEXPLOITABLE),
  cle: CLE_SIGNATURE_VALIDITE_JOURS,
  libelle: "Validité d'une demande de signature",
};

export const RAPPEL_SIGNATURE: ReglageNombre = {
  ...entier(JOURS, DELAI_INEXPLOITABLE),
  cle: CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS,
  libelle: "Rappel avant expiration",
};

/** Les bornes de l'intervalle normal du taux de rétribution, en % entiers : hors de lui, la
 *  fenêtre de rétribution avertit. */
const TAUX_RETRIBUTION = entier(
  { singulier: "%", pluriel: "%" },
  "La valeur enregistrée n'est pas un taux admis\xa0: elle est ignorée tant qu'elle n'est pas corrigée ici.",
);

export const TAUX_NORMAL_MIN: ReglageNombre = {
  ...TAUX_RETRIBUTION,
  cle: CLE_TAUX_RETRIBUTION_NORMAL_MIN,
  libelle: "Taux normal, à partir de",
};

export const TAUX_NORMAL_MAX: ReglageNombre = {
  ...TAUX_RETRIBUTION,
  cle: CLE_TAUX_RETRIBUTION_NORMAL_MAX,
  libelle: "Taux normal, jusqu'à",
};

export const MESSAGE_INTERVALLE_INVERSE =
  "La borne basse du taux normal ne peut pas dépasser la borne haute.";

/**
 * Les deux bornes du taux normal ensemble : la basse ne dépasse jamais la haute, et une saisie
 * qui les croise est à corriger sur le champ modifié. `basse` et `haute` : les valeurs à l'écran
 * (saisies, sinon en vigueur).
 */
export function etatsIntervalleRetribution(
  etatBasse: EtatReglage,
  etatHaute: EtatReglage,
  basse: number | null,
  haute: number | null,
): { basse: EtatReglage; haute: EtatReglage } {
  const inverse = basse !== null && haute !== null && basse > haute;
  const juger = (etat: EtatReglage) =>
    inverse && etat.erreur === null && etat.envoi !== null
      ? aCorriger(MESSAGE_INTERVALLE_INVERSE)
      : etat;
  return { basse: juger(etatBasse), haute: juger(etatHaute) };
}

/**
 * Les envois dans l'ordre où le serveur les admet. Il juge chaque borne du taux normal contre
 * l'autre **en vigueur** : une borne haute qui monte part donc avant la basse — sinon la basse
 * d'abord. Aucune des deux écritures ne croise alors l'autre ; les autres envois gardent leur
 * ordre.
 */
export function ordonnerEnvois(envois: readonly Envoi[], hauteEnVigueur: unknown): Envoi[] {
  const haute = envois.find((envoi) => envoi.cle === CLE_TAUX_RETRIBUTION_NORMAL_MAX);
  const monte =
    typeof haute?.valeur === "number" &&
    typeof hauteEnVigueur === "number" &&
    haute.valeur > hauteEnVigueur;
  if (!monte) return [...envois];
  return [haute, ...envois.filter((envoi) => envoi !== haute)];
}

/** Âge au-delà duquel la synchronisation d'une étude avec HubSpot est dite périmée. */
export const SEUIL_FRAICHEUR: ReglageNombre = {
  cle: CLE_SEUIL_FRAICHEUR_HEURES,
  libelle: "Synchronisation périmée après",
  unite: { singulier: "heure", pluriel: "heures" },
  inputMode: "decimal",
  // Saisie lue arrondie, comme elle partira : 0,004 h deviendrait 0, que le serveur refuse.
  analyser: (texte) => {
    const heures = analyserNombre(texte);
    return heures === null ? null : arrondiAuCentieme(heures);
  },
  arrondir: arrondiAuCentieme,
  depuis: nombreAuCentieme,
  indiceInexploitable: DELAI_INEXPLOITABLE,
  messageNonNombre: "Ce délai s'écrit en heures, en chiffres : 24 pour un jour.",
};

/** Tous les réglages chiffrés, dans l'ordre de la page. */
export const REGLAGES_NOMBRE: readonly ReglageNombre[] = [
  PRIX_JEH,
  FRAIS_GESTION,
  ECO_PARTICIPATION,
  ACOMPTE,
  RECETTE_INTERMEDIAIRE,
  RECETTE_FINALE,
  VALIDITE_PROPOSITION,
  TAUX_NORMAL_MIN,
  TAUX_NORMAL_MAX,
  VALIDITE_SIGNATURE,
  RAPPEL_SIGNATURE,
  SEUIL_FRAICHEUR,
];

/** Le défaut chiffré d'un réglage, tel que le registre le donne ; `null` s'il n'en a pas. */
export function defautNombre(regle: ReglageParametre): number | null {
  return typeof regle.defaut === "number" ? regle.defaut : null;
}

/** Le défaut d'un réglage à valeur textuelle (modèle, effort) ; `null` s'il n'en a pas. */
export function defautTexte(regle: ReglageParametre): string | null {
  return typeof regle.defaut === "string" ? regle.defaut : null;
}

/** Valeur en vigueur : celle enregistrée, sinon le défaut du serveur (`null` sans défaut). */
export function enVigueur(parametre: Parametre | undefined, defaut: unknown): unknown {
  return parametre === undefined ? (defaut ?? null) : parametre.valeur;
}

/** Texte du champ pour la valeur en vigueur, ou vide si elle est inexploitable. */
export function texteInitialNombre(reglage: ReglageNombre, regle: ReglageParametre, valeur: unknown) {
  return valeurInexploitable(regle, valeur) ? "" : reglage.depuis(valeur);
}

/** Le défaut tel que l'infobulle du ↶ le dit : « 450 € », « 1 semaine ». */
export function defautAffiche(reglage: ReglageNombre, defaut: number): string {
  return `${reglage.depuis(defaut)}\xa0${uniteAccordee(defaut, reglage.unite)}`;
}

/** La saisie vaut le défaut, telle qu'« Enregistrer » l'enverrait (arrondie). */
export function nombreAuDefaut(reglage: ReglageNombre, texte: string, defaut: number): boolean {
  const nombre = reglage.analyser(texte);
  return nombre !== null && reglage.arrondir(nombre) === defaut;
}

/** La valeur en vigueur vaut le défaut. Une valeur inexploitable s'en écarte : rétablir le
 *  défaut la corrige. */
export function vautDefaut(valeur: unknown, defaut: unknown): boolean {
  return formeCanonique(valeur) === formeCanonique(defaut);
}

/** Une valeur enregistrée que le serveur ignore (pas un nombre, ou hors de ce qu'admet le
 *  registre) : le champ doit le dire. */
export function valeurInexploitable(regle: ReglageParametre, valeur: unknown): boolean {
  return !(typeof valeur === "number" && nombreAdmis(regle, valeur));
}

/** La saisie telle qu'elle partirait, arrondie ; `null` si le champ est vide ou n'est pas un
 *  nombre. */
export function valeurSaisie(reglage: ReglageNombre, texte: string): number | null {
  const nombre = reglage.analyser(texte);
  return nombre === null ? null : reglage.arrondir(nombre);
}

/**
 * La saisie est jugée arrondie, comme elle partirait : 0,004 € deviendrait 0, que le registre
 * refuse. Un champ vidé ne change rien — le ↶ ramène au défaut. Le défaut saisi part s'il
 * remplace un réglage (le serveur supprime alors la clé) ; sans réglage, c'est déjà lui qui
 * s'applique, rien ne part.
 */
export function etatNombre(
  reglage: ReglageNombre,
  regle: ReglageParametre,
  texte: string,
  vigueur: unknown,
): EtatReglage {
  const valeur = valeurSaisie(reglage, texte);
  if (texte.trim() !== "" && valeur === null) {
    return aCorriger(reglage.messageNonNombre ?? regle.refus);
  }
  if (valeur === null) return INCHANGE;
  if (!nombreAdmis(regle, valeur)) return aCorriger(regle.refus);
  if (formeCanonique(valeur) === formeCanonique(vigueur)) return INCHANGE;
  return aEnvoyer(reglage.cle, valeur);
}

/* -- Canal Slack des alertes ---------------------------------------------------------------- */

/** Un identifiant de canal, ou vide pour couper les alertes (le vide est la valeur
 *  « désactivé »). Collé en minuscules, il reste le même canal. `refus` : celui du registre. */
export function etatCanal(
  texte: string,
  parametre: Parametre | undefined,
  refus: string,
): EtatReglage {
  const saisie = texte.trim().toUpperCase();
  if (!canalSlackValide(saisie)) return aCorriger(refus);
  if (saisie === texteEnregistre(parametre)) return INCHANGE;
  return aEnvoyer(CLE_SLACK_CANAL_ALERTES, saisie);
}

/* -- Analyse du phasage : clé API, modèle, effort -------------------------------------------- */

/** Écriture seule (NFR-02) : le champ part vide, ce qu'on y écrit remplace la clé enregistrée. */
export function etatCleApi(texte: string, refus: string): EtatReglage {
  const saisie = texte.trim();
  if (saisie === "") return INCHANGE;
  if (!cleApiValide(texte)) return aCorriger(refus);
  return aEnvoyer(CLE_IA_CLE_API, saisie);
}

/** Texte initial du modèle : celui enregistré, sinon le défaut du serveur, qui s'applique. Une
 *  valeur enregistrée qui n'est pas un modèle laisse le champ vide (son indice le dit). */
export function texteInitialModele(vigueur: unknown) {
  return typeof vigueur === "string" ? vigueur : "";
}

/** `vigueur` : sans réglage, le défaut — saisi, il ne part pas : c'est déjà lui qui s'applique. */
export function etatModele(texte: string, vigueur: unknown, refus: string): EtatReglage {
  const saisie = texte.trim();
  if (saisie === "") return INCHANGE;
  if (!modeleIaValide(saisie)) return aCorriger(refus);
  if (formeCanonique(saisie) === formeCanonique(vigueur)) return INCHANGE;
  return aEnvoyer(CLE_IA_MODELE, saisie);
}

/** L'effort enregistré, s'il est l'un de la liste fermée. */
export function effortEnregistre(parametre: Parametre | undefined): string | null {
  return EFFORTS_IA.find((effort) => effort.valeur === parametre?.valeur)?.valeur ?? null;
}

export function choixEffort(parametre: Parametre | undefined, defaut: string | null): string {
  return effortEnregistre(parametre) ?? defaut ?? "";
}

/** Sans réglage, la liste montre le défaut présélectionné : c'est lui qui s'applique, il n'y a
 *  rien à enregistrer tant qu'on n'en choisit pas un autre. */
export function etatEffort(
  choix: string,
  parametre: Parametre | undefined,
  defaut: string | null,
): EtatReglage {
  return choix === choixEffort(parametre, defaut) ? INCHANGE : aEnvoyer(CLE_IA_EFFORT, choix);
}

/* -- Adresse de signature du président ----------------------------------------------------- */

export interface SaisieAdresse {
  active: boolean;
  texte: string;
}

export function saisieAdresse(parametre: Parametre | undefined): SaisieAdresse {
  const enregistre = adressePresidentDepuisValeur(parametre?.valeur);
  return { active: enregistre?.active ?? false, texte: enregistre?.email ?? "" };
}

/**
 * Cochée, la demande de signature du président part à cette adresse ; décochée, l'adresse est
 * gardée pour la prochaine fois — la dernière valable : une saisie fautive, masquée, ne bloque
 * pas l'enregistrement. `refus` : celui du registre.
 */
export function etatAdresse(
  saisie: SaisieAdresse,
  parametre: Parametre | undefined,
  refus: string,
): EtatReglage {
  const enregistre = adressePresidentDepuisValeur(parametre?.valeur);
  // Sans réglage exploitable, l'état en vigueur est la case décochée sans adresse (celui que
  // l'écran montre) : rien ne part sans un geste.
  const enVigueur = enregistre ?? { active: false, email: null };
  const texte = saisie.texte.trim();
  if (saisie.active && texte === "") {
    return aCorriger("Saisissez l'adresse à laquelle envoyer les demandes du président.");
  }
  if (saisie.active && !emailValide(texte)) return aCorriger(refus);
  const email = saisie.active || emailValide(texte) ? texte || null : (enregistre?.email ?? null);
  const valeur = { active: saisie.active, email };
  if (formeCanonique(valeur) === formeCanonique(enVigueur)) return INCHANGE;
  return aEnvoyer(CLE_SIGNATURE_ADRESSE_PRESIDENT, valeur);
}

/* -- Autres paramètres, en JSON ------------------------------------------------------------- */

/** Le paramètre est un JSON typé (scalaire ou objet, DATABASE.md §4.8) : ce qui n'est pas
 *  parsable est refusé localement plutôt qu'envoyé au hasard. */
export function analyserJson(texte: string): { valeur: unknown; erreur: string | null } {
  try {
    return { valeur: JSON.parse(texte), erreur: null };
  } catch {
    return { valeur: undefined, erreur: 'JSON invalide (exemples : 12, "texte", true, {"a":1}).' };
  }
}

/** Comparaison des VALEURS, pas du texte : `{ "a" : 1 }` enregistré revient `{"a":1}`.
 *  `formeEnregistree` : la `formeCanonique` de la valeur enregistrée. */
export function etatJson(cle: string, formeEnregistree: string, texte: string): EtatReglage {
  const { valeur, erreur } = analyserJson(texte);
  if (erreur !== null) return aCorriger(erreur);
  if (formeCanonique(valeur) === formeEnregistree) return INCHANGE;
  return aEnvoyer(cle, valeur);
}
