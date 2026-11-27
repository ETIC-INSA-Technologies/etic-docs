/**
 * Ce que montrent d'un document toutes les vues qui le listent ou le détaillent (explorateur,
 * documents d'une étude, tiroir) : badge de statut, code du type, libellés des gestes, avancement
 * de la signature. Les tons suivent R7 (`frontend/README.md`) ; les libellés d'état
 * restent ceux que sert le serveur.
 */
import { compte, type StatusTon } from "@etic-insa/ui";
import type {
  ActionSignature,
  Document,
  SignatureDocument,
  StatutDocument,
} from "../../types/api";

export const TONS_STATUT_DOCUMENT: Record<StatutDocument, StatusTon> = {
  brouillon: "neutral",
  envoye: "info",
  signe: "success",
};

/** État d'un envoi en signature (« Signé », « Refusé »…). */
export const TONS_SIGNATURE: Record<NonNullable<SignatureDocument["statut"]>, StatusTon> = {
  brouillon: "neutral",
  envoye: "info",
  signe: "success",
  refuse: "destructive",
  expire: "warning",
  annule: "neutral",
};

type SuiviSignataire = SignatureDocument["signataires"][number];

/** Où en est un signataire : « à signer » et « en attente » sont deux attentes. */
export const TONS_SIGNATAIRE: Record<SuiviSignataire["statut"], StatusTon> = {
  en_attente: "neutral",
  envoye: "neutral",
  ouvert: "info",
  signe: "success",
  refuse: "destructive",
};

/** « CE AV », jamais une case vide : le code affiché, sinon le code, sinon l'identifiant. */
export function codeTypeDocument(
  document: Pick<Document, "type_code_affiche" | "type_code" | "type_document_id">,
): string {
  return document.type_code_affiche ?? document.type_code ?? `#${document.type_document_id}`;
}

const GESTES_STATUT: Record<StatutDocument, string> = {
  brouillon: "Remettre en brouillon",
  envoye: "Marquer comme envoyé",
  signe: "Marquer comme signé",
};

/** Ordre des actions de signature à l'écran (SIG-04, SIG-08), quel que soit celui du serveur. */
export const ORDRE_SIGNATURE: readonly ActionSignature[] = ["envoyer", "relancer", "annuler"];

/** Textes de chaque action de signature : le titre nomme l'action, l'explication ce qu'elle
 *  change — l'envoi passe aussi le document à « Envoyé ». */
export const TEXTES_SIGNATURE: Record<
  ActionSignature,
  { libelle: string; confirmer: string; explication: string; reussite: (nom: string) => string }
> = {
  envoyer: {
    libelle: "Envoyer en signature",
    confirmer: "Envoyer",
    explication:
      "Le PDF à jour est exporté puis envoyé aux signataires, qui signent chacun à son tour, dans cet ordre. Le document passe au statut « Envoyé ».",
    reussite: (nom) => `« ${nom} » est envoyé en signature et passe au statut « Envoyé ».`,
  },
  relancer: {
    libelle: "Relancer les signataires",
    confirmer: "Relancer",
    explication:
      "Une nouvelle notification est envoyée aux signataires qui n'ont pas encore signé, et la demande reste valable plus longtemps.",
    reussite: (nom) => `Les signataires de « ${nom} » sont relancés.`,
  },
  annuler: {
    libelle: "Annuler l'envoi en signature",
    confirmer: "Annuler l'envoi",
    explication:
      "La demande est abandonnée chez le prestataire et le document revient en brouillon. Les signatures déjà apposées sont perdues.",
    reussite: (nom) =>
      `L'envoi en signature de « ${nom} » est annulé\xa0: le document revient en brouillon.`,
  },
};

/** Libellé du geste qui mène un document à ce statut, à la main. */
export function libelleTransition(vers: StatutDocument): string {
  return GESTES_STATUT[vers];
}

/** Ce que la cellule de statut ajoute au badge : le texte vu et le texte lu. */
export type AvancementSignature = { visuel: string; accessible: string };

/**
 * L'avancement de la signature, à droite du badge de statut dans une liste : « 1/2 » (lu
 * « Signature en cours, 1 signataire sur 2 »), ou l'issue d'un envoi qui n'a pas abouti
 * (« Signature : refusé »). Rien sans envoi, ni pour un document signé, ni quand aucun
 * signataire n'est connu : le badge suffit. Le détail est dans le tiroir.
 */
export function avancementSignature(
  signature: SignatureDocument | null | undefined,
): AvancementSignature | null {
  if (!signature?.statut || signature.statut === "brouillon" || signature.statut === "signe") {
    return null;
  }
  if (signature.statut === "envoye") {
    const total = signature.signataires.length;
    if (total === 0) return null;
    const signes = signature.signataires.filter((s) => s.statut === "signe").length;
    return {
      visuel: `${signes}/${total}`,
      accessible: `Signature en cours, ${compte(signes, "signataire")} sur ${total}`,
    };
  }
  if (!signature.statut_libelle) return null;
  const texte = `Signature\xa0: ${signature.statut_libelle.toLocaleLowerCase("fr-FR")}`;
  return { visuel: texte, accessible: texte };
}
