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
  DELAI_VALIDITE_MAX_JOURS,
  DUREE_RECETTE_MAX_SEMAINES,
  EFFORTS_IA,
  EFFORT_IA_DEFAUT,
  PRIX_JEH_MAXIMUM,
  SIGNATURE_RAPPEL_MAX_JOURS,
  SIGNATURE_VALIDITE_MAX_JOURS,
  adressePresidentDepuisValeur,
  analyserNombre,
  arrondiAuCentieme,
  canalSlackValide,
  cleApiValide,
  emailValide,
  entierEntre,
  formeCanonique,
  modeleIaValide,
  nombreAuCentieme,
  pourcentageAcompteValide,
  pourcentageValide,
  prixJehValide,
  seuilFraicheurValide,
} from "../../lib/parametres";
import type { Parametre } from "../../types/api";

/*
 * Les réglages de la page Paramètres, sans rendu : pour chacun, ce que la saisie vaut — modifiée
 * ou non, fautive ou non, et ce qu'« Enregistrer » enverrait. La page réunit ces états en un
 * seul formulaire ; chaque champ montre le sien.
 */

/** Une écriture `PUT /parametres/{cle}`. */
interface Envoi {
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

export interface ReglageNombre {
  cle: string;
  libelle: string;
  /** Repli du serveur quand la clé n'est pas réglée : le champ le montre, dit « par défaut ». */
  usuel: number;
  unite: string;
  inputMode: "decimal" | "numeric";
  analyser: (texte: string) => number | null;
  /** Copie de la validation du serveur, pour la saisie comme pour la valeur enregistrée. */
  valide: (nombre: number) => boolean;
  /** Valeur envoyée au serveur. */
  arrondir: (nombre: number) => number;
  /** Texte initial du champ pour la valeur enregistrée. */
  depuis: (valeur: unknown) => string;
  /** Ce que le champ dit d'une valeur enregistrée inexploitable (`valeurInexploitable`). */
  indiceInexploitable: string;
  messageNonNombre: string;
  messageHorsBornes: string;
}

const POURCENTAGE = {
  unite: "%",
  inputMode: "decimal",
  analyser: (texte: string) => analyserNombre(texte, true),
  valide: pourcentageValide,
  arrondir: arrondiAuCentieme,
  depuis: nombreAuCentieme,
  indiceInexploitable:
    "La valeur enregistrée n'est pas un pourcentage\xa0: elle est ignorée tant qu'elle n'est pas corrigée ici.",
  messageNonNombre: "Ce pourcentage s'écrit en chiffres\xa0: 15 pour 15 %.",
  // Même refus que le serveur : négatif, il allégerait le devis ; 100 % n'a pas de sens.
  messageHorsBornes: "Ce pourcentage se règle de 0 à moins de 100\xa0: 15 pour 15 %.",
} as const satisfies Partial<ReglageNombre>;

/** Un nombre entier de jours ou de semaines, de 1 à `maximum` (`entierEntre`, copie du
 *  serveur). */
function entier(unite: string, maximum: number, message: string, indiceInexploitable: string) {
  return {
    unite,
    inputMode: "numeric",
    analyser: (texte: string) => analyserNombre(texte),
    valide: (nombre: number) => entierEntre(nombre, maximum),
    arrondir: (nombre: number) => nombre,
    depuis: (valeur: unknown) => (typeof valeur === "number" ? String(valeur) : ""),
    indiceInexploitable,
    messageNonNombre: `${message}, de 1 à ${maximum}.`,
    messageHorsBornes: `${message}, de 1 à ${maximum}.`,
  } as const satisfies Partial<ReglageNombre>;
}

const DELAI_INEXPLOITABLE =
  "La valeur enregistrée n'est pas un délai admis\xa0: elle est ignorée tant qu'elle n'est pas corrigée ici.";

export const FRAIS_GESTION: ReglageNombre = {
  ...POURCENTAGE,
  cle: CLE_POURCENTAGE_FRAIS_GESTION,
  libelle: "Frais de gestion",
  usuel: 15,
};

export const ECO_PARTICIPATION: ReglageNombre = {
  ...POURCENTAGE,
  cle: CLE_POURCENTAGE_ECO_PARTICIPATION,
  libelle: "Éco-participation",
  usuel: 3,
};

/** Prix du JEH par défaut, en euros au centime (PHA-04). */
export const PRIX_JEH: ReglageNombre = {
  cle: CLE_PRIX_JEH_DEFAUT,
  libelle: "Prix du JEH",
  usuel: 450,
  unite: "€",
  inputMode: "decimal",
  analyser: (texte) => analyserNombre(texte.replace(/€\s*$/, "")),
  valide: prixJehValide,
  arrondir: arrondiAuCentieme,
  depuis: nombreAuCentieme,
  indiceInexploitable:
    "La valeur enregistrée n'est pas un prix admis\xa0: elle est ignorée tant qu'elle n'est pas corrigée ici.",
  messageNonNombre: "Le prix du JEH s'écrit en chiffres\xa0: 450 pour 450 €.",
  messageHorsBornes: `Le prix du JEH va de plus de 0 à ${PRIX_JEH_MAXIMUM} €, au centime.`,
};

/** L'acompte par défaut : de 1 % à 99 %, au centième. */
export const ACOMPTE: ReglageNombre = {
  ...POURCENTAGE,
  cle: CLE_POURCENTAGE_ACOMPTE,
  libelle: "Acompte",
  usuel: 30,
  valide: pourcentageAcompteValide,
  messageHorsBornes: "De 1 % à 99 %, au centième.",
};

const RECETTE = entier(
  "semaines",
  DUREE_RECETTE_MAX_SEMAINES,
  "La durée de recette est un nombre entier de semaines",
  "La valeur enregistrée n'est pas une durée admise\xa0: elle est ignorée tant qu'elle n'est pas corrigée ici.",
);

export const RECETTE_INTERMEDIAIRE: ReglageNombre = {
  ...RECETTE,
  cle: CLE_DUREE_RECETTE_INTERMEDIAIRE,
  libelle: "Recette d'un livrable intermédiaire",
  usuel: 1,
};

export const RECETTE_FINALE: ReglageNombre = {
  ...RECETTE,
  cle: CLE_DUREE_RECETTE_FINALE,
  libelle: "Recette du livrable final",
  usuel: 2,
};

export const VALIDITE_PROPOSITION: ReglageNombre = {
  ...entier(
    "jours",
    DELAI_VALIDITE_MAX_JOURS,
    "Le délai de validité est un nombre entier de jours",
    DELAI_INEXPLOITABLE,
  ),
  cle: CLE_DELAI_VALIDITE_PROPOSITION,
  libelle: "Validité d'une proposition",
  usuel: 30,
};

export const VALIDITE_SIGNATURE: ReglageNombre = {
  ...entier(
    "jours",
    SIGNATURE_VALIDITE_MAX_JOURS,
    "La validité est un nombre entier de jours",
    DELAI_INEXPLOITABLE,
  ),
  cle: CLE_SIGNATURE_VALIDITE_JOURS,
  libelle: "Validité d'une demande de signature",
  usuel: 30,
};

export const RAPPEL_SIGNATURE: ReglageNombre = {
  ...entier(
    "jours",
    SIGNATURE_RAPPEL_MAX_JOURS,
    "Le rappel se règle en nombre entier de jours",
    DELAI_INEXPLOITABLE,
  ),
  cle: CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS,
  libelle: "Rappel avant expiration",
  usuel: 5,
};

/** Âge au-delà duquel la synchronisation d'une étude avec HubSpot est dite périmée. */
export const SEUIL_FRAICHEUR: ReglageNombre = {
  cle: CLE_SEUIL_FRAICHEUR_HEURES,
  libelle: "Synchronisation périmée après",
  usuel: 24,
  unite: "heures",
  inputMode: "decimal",
  // Saisie lue arrondie, comme elle partira : 0,004 h deviendrait 0, que le serveur refuse.
  analyser: (texte) => {
    const heures = analyserNombre(texte);
    return heures === null ? null : arrondiAuCentieme(heures);
  },
  valide: seuilFraicheurValide,
  arrondir: arrondiAuCentieme,
  depuis: nombreAuCentieme,
  indiceInexploitable: DELAI_INEXPLOITABLE,
  messageNonNombre: "Ce délai s'écrit en heures, en chiffres : 24 pour un jour.",
  messageHorsBornes: "Ce délai est un nombre d'heures supérieur à 0.",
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
  VALIDITE_SIGNATURE,
  RAPPEL_SIGNATURE,
  SEUIL_FRAICHEUR,
];

/** Valeur en vigueur : celle enregistrée, sinon le repli du serveur. */
function enVigueur(reglage: ReglageNombre, parametre: Parametre | undefined): unknown {
  return parametre === undefined ? reglage.usuel : parametre.valeur;
}

/** Texte du champ pour ce qui est enregistré : la valeur en vigueur — le repli du serveur
 *  quand rien n'est réglé —, ou vide si la valeur enregistrée est inexploitable. */
export function texteInitialNombre(reglage: ReglageNombre, parametre: Parametre | undefined) {
  const valeur = enVigueur(reglage, parametre);
  return valeurInexploitable(reglage, valeur) ? "" : reglage.depuis(valeur);
}

/** Une valeur enregistrée que le serveur ignore (pas un nombre, ou refusée par sa validation) :
 *  le champ doit le dire. */
export function valeurInexploitable(reglage: ReglageNombre, valeur: unknown): boolean {
  return !(typeof valeur === "number" && reglage.valide(valeur));
}

/** Vrai si le champ montre le repli du serveur : rien n'est réglé, et la saisie le redit. */
export function nombreParDefaut(
  reglage: ReglageNombre,
  texte: string,
  parametre: Parametre | undefined,
): boolean {
  return parametre === undefined && reglage.analyser(texte) === reglage.usuel;
}

/**
 * Un champ vidé n'efface rien : la suppression d'une clé n'existe pas au contrat, et le serveur
 * se replie sur sa valeur usuelle. Rien ne part alors pour ce réglage — ni pour la valeur
 * usuelle saisie quand rien n'est réglé : c'est déjà elle qui s'applique.
 */
export function etatNombre(
  reglage: ReglageNombre,
  texte: string,
  parametre: Parametre | undefined,
): EtatReglage {
  const nombre = reglage.analyser(texte);
  if (texte.trim() !== "" && nombre === null) return aCorriger(reglage.messageNonNombre);
  if (nombre === null) return INCHANGE;
  if (!reglage.valide(nombre)) return aCorriger(reglage.messageHorsBornes);
  const valeur = reglage.arrondir(nombre);
  if (formeCanonique(valeur) === formeCanonique(enVigueur(reglage, parametre))) return INCHANGE;
  return aEnvoyer(reglage.cle, valeur);
}

/* -- Canal Slack des alertes ---------------------------------------------------------------- */

/** Un identifiant de canal, ou vide pour couper les alertes (une clé ne se supprime pas : le
 *  vide est la valeur « désactivé »). Collé en minuscules, il reste le même canal. */
export function etatCanal(texte: string, parametre: Parametre | undefined): EtatReglage {
  const saisie = texte.trim().toUpperCase();
  if (!canalSlackValide(saisie)) {
    return aCorriger("Un canal se désigne par son identifiant, comme C0123ABCD.");
  }
  if (saisie === texteEnregistre(parametre)) return INCHANGE;
  return aEnvoyer(CLE_SLACK_CANAL_ALERTES, saisie);
}

/* -- Analyse du phasage : clé API, modèle, effort -------------------------------------------- */

/** Écriture seule (NFR-02) : le champ part vide, ce qu'on y écrit remplace la clé enregistrée. */
export function etatCleApi(texte: string): EtatReglage {
  const saisie = texte.trim();
  if (saisie === "") return INCHANGE;
  if (!cleApiValide(texte)) {
    return aCorriger(
      "Cette clé semble incomplète\xa0: collez-la en entier, telle que le fournisseur l'a délivrée.",
    );
  }
  return aEnvoyer(CLE_IA_CLE_API, saisie);
}

export function etatModele(texte: string, parametre: Parametre | undefined): EtatReglage {
  const saisie = texte.trim();
  if (saisie === "") return INCHANGE;
  if (!modeleIaValide(saisie)) {
    return aCorriger("Un modèle se désigne par son identifiant, sans espace.");
  }
  if (formeCanonique(saisie) === formeCanonique(parametre?.valeur)) return INCHANGE;
  return aEnvoyer(CLE_IA_MODELE, saisie);
}

/** L'effort enregistré, s'il est l'un de la liste fermée. */
export function effortEnregistre(parametre: Parametre | undefined): string | null {
  return EFFORTS_IA.find((effort) => effort.valeur === parametre?.valeur)?.valeur ?? null;
}

export function choixEffort(parametre: Parametre | undefined): string {
  return effortEnregistre(parametre) ?? EFFORT_IA_DEFAUT;
}

/** Sans réglage, la liste montre le défaut présélectionné : c'est lui qui s'applique, il n'y a
 *  rien à enregistrer tant qu'on n'en choisit pas un autre. */
export function etatEffort(choix: string, parametre: Parametre | undefined): EtatReglage {
  return choix === choixEffort(parametre) ? INCHANGE : aEnvoyer(CLE_IA_EFFORT, choix);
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
 * pas l'enregistrement.
 */
export function etatAdresse(saisie: SaisieAdresse, parametre: Parametre | undefined): EtatReglage {
  const enregistre = adressePresidentDepuisValeur(parametre?.valeur);
  // Sans réglage exploitable, l'état en vigueur est la case décochée sans adresse (celui que
  // l'écran montre) : rien ne part sans un geste.
  const enVigueur = enregistre ?? { active: false, email: null };
  const texte = saisie.texte.trim();
  if (saisie.active && texte === "") {
    return aCorriger("Saisissez l'adresse à laquelle envoyer les demandes du président.");
  }
  if (saisie.active && !emailValide(texte)) {
    return aCorriger("Saisissez une adresse e-mail valide (ex. signature@etic-insa.com).");
  }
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
