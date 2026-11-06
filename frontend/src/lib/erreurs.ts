import { ErreurApi } from "@etic-insa/auth";
import { decrireErreur, type ErreurDecrite } from "@etic-insa/ui";

/**
 * Codes où la correction se fait DANS HUBSPOT (cahier §5.1.1) : nom ou type de
 * contrat de la transaction. Le message du serveur dit quoi corriger ; le
 * titre, lui, doit dire que ce n'est ni une panne ni un défaut d'ETIC Docs.
 */
const TITRES_CORRECTION_HUBSPOT: Record<string, string> = {
  invalid_deal_name: "Nom de transaction non conforme",
  invalid_contract_type: "Type de contrat à renseigner",
  contract_type_mismatch: "Type de contrat incohérent",
  study_number_mismatch: "Transaction renommée",
  study_identifier_taken: "Identifiant d'étude déjà attribué",
  framework_agreement_unresolved: "Convention cadre introuvable",
};

/** Le titre d'un refus à corriger dans HubSpot, `undefined` pour toute autre erreur (le
 *  bandeau garde alors son titre générique). */
export function titreCorrectionHubspot(erreur: unknown): string | undefined {
  return erreur instanceof ErreurApi ? TITRES_CORRECTION_HUBSPOT[erreur.code] : undefined;
}

/** Code d'une panne de service externe (`core/errors.py::external_service_unavailable`). */
const CODE_SERVICE_EXTERNE_INDISPONIBLE = "external_service_unavailable";

/** Une entrée de `details.errors[]` : champ refusé et motif du refus. */
interface ErreurChamp {
  /** Chemin du champ (`phases.0.nb_jeh`) ; vide pour la racine. */
  chemin: string;
  /** Motif lisible, rédigé par le serveur. */
  msg: string | null;
  /** Code machine du refus (`greater_than_equal`…). */
  type: string | null;
}

/** `details.errors[].type` d'un refus qui attend une confirmation explicite : chaîne machine
 *  unique du serveur (`core/errors.py::TYPE_CONFIRMATION_REQUISE`). */
const TYPE_CONFIRMATION_REQUISE = "confirmation_requise";

/** Une chaîne non vide d'un détail d'erreur, ou `null` : les détails d'une `ErreurApi` sont
 *  du JSON libre, et un champ absent, vide ou d'un autre type ne s'affiche pas. */
export function texte(valeur: unknown): string | null {
  return typeof valeur === "string" && valeur.trim() !== "" ? valeur : null;
}

/**
 * Détail d'un refus de validation (`details.errors[]` d'une `ErreurApi`), tel que le
 * serveur le sert pour un corps refusé (422) : `[{ loc, msg, type }]`. Vide pour toute
 * autre erreur ; une entrée mal formée donne des champs vides plutôt qu'une exception.
 */
export function erreursChamps(erreur: unknown): ErreurChamp[] {
  if (!(erreur instanceof ErreurApi)) return [];
  const entrees = erreur.details?.["errors"];
  if (!Array.isArray(entrees)) return [];
  return entrees.map((entree) => {
    const { loc, msg, type } = (entree ?? {}) as { loc?: unknown; msg?: unknown; type?: unknown };
    return { chemin: Array.isArray(loc) ? loc.join(".") : "", msg: texte(msg), type: texte(type) };
  });
}

/** Refus qui appellent une correction de la saisie, pas une nouvelle tentative. */
const STATUTS_SAISIE_REFUSEE: readonly number[] = [400, 409, 422];

export function saisieRefusee(erreur: unknown): erreur is ErreurApi {
  return erreur instanceof ErreurApi && STATUTS_SAISIE_REFUSEE.includes(erreur.status);
}

/**
 * Un refus de saisie, en lignes à placer sous le champ : le message du serveur, les motifs d'un
 * refus de schéma (`details.errors[].msg` — `loc` et `type` sont des internes du contrat, et un
 * motif qui redit le message n'est pas répété), puis les valeurs admises ou l'attendu.
 */
export function lignesRefus(erreur: ErreurApi): string[] {
  const motifs = erreursChamps(erreur)
    .map((champ) => champ.msg)
    .filter((msg): msg is string => msg !== null && msg !== erreur.message);
  const liste = erreur.details?.["valeurs_admises"];
  const admises = (Array.isArray(liste) ? liste : [])
    .filter((element) => ["string", "number", "boolean"].includes(typeof element))
    .map((element) => JSON.stringify(element));
  const attendu = texte(erreur.details?.["attendu"]);
  return [
    erreur.message,
    ...new Set(motifs),
    ...(admises.length > 0
      ? [`Valeurs admises\xa0: ${admises.join(", ")}`]
      : attendu
        ? [`Attendu\xa0: ${attendu}.`]
        : []),
  ];
}

/**
 * Le message d'un refus qui porte sur le champ `champ` du corps, ou `null`.
 *
 * Un refus de validation (`422`, `details.errors[].loc = body.<champ>`) en est un ; un `409`
 * dont `details.raison` figure dans `raisons` aussi — c'est le serveur qui dit que ce conflit
 * tient à ce champ-là. Le message est celui du serveur, jamais reformulé.
 */
export function refusChamp(
  erreur: unknown,
  champ: string,
  raisons: readonly string[] = [],
): string | null {
  if (!(erreur instanceof ErreurApi)) return null;
  const refus = erreursChamps(erreur).find((entree) => entree.chemin === `body.${champ}`);
  if (refus) return refus.msg ?? erreur.message;
  const raison = erreur.details?.["raison"];
  return typeof raison === "string" && raisons.includes(raison) ? erreur.message : null;
}

/**
 * Le refus « confirmation requise » du champ `chemin` (`body.confirmation` pour un corps,
 * `query.confirmation` pour un paramètre), ou `null` si l'erreur est d'une autre nature.
 */
export function confirmationRequise(
  erreur: unknown,
  chemin = "body.confirmation",
): ErreurChamp | null {
  return (
    erreursChamps(erreur).find(
      (entree) => entree.type === TYPE_CONFIRMATION_REQUISE && entree.chemin === chemin,
    ) ?? null
  );
}

/**
 * Lecture d'une erreur par les bandeaux de la bibliothèque (`ErrorBannerProvider`, avec
 * `masquerCode` : le code machine ne s'affiche jamais, R12). Celle de la bibliothèque,
 * sauf le détail d'un service externe indisponible (`service`, `raison`), qui ne sert qu'au
 * dépannage — les journaux du serveur le portent : le bandeau s'en tient au message, sans
 * « Détails » en JSON.
 */
export function decrireErreurDocs(erreur: unknown): ErreurDecrite {
  const decrite = decrireErreur(erreur);
  return decrite.code === CODE_SERVICE_EXTERNE_INDISPONIBLE
    ? { ...decrite, detail: undefined }
    : decrite;
}

/** Deux erreurs de même cause : même statut et même code (un Drive muet pour deux lectures). */
export function memeCause(a: unknown, b: unknown): boolean {
  return (
    a instanceof ErreurApi && b instanceof ErreurApi && a.status === b.status && a.code === b.code
  );
}

/** Le message d'une erreur de forme inconnue (une chaîne, ou le `message` d'un objet), `null`
 *  sans message. */
export function messageDe(erreur: unknown): string | null {
  if (typeof erreur === "string") return erreur || null;
  const message = (erreur as { message?: unknown } | null)?.message;
  return typeof message === "string" && message ? message : null;
}

/** Le message d'une erreur, à citer dans une phrase ; un repli générique sans message. */
export function messageErreur(erreur: unknown): string {
  return (
    messageDe(erreur) ??
    "Une erreur s'est produite. Réessayez ; si elle persiste, prévenez l'équipe technique."
  );
}
