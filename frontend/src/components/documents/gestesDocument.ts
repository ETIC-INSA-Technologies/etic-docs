/**
 * Les gestes proposés sur un document, dans l'ordre où le menu « … » d'une ligne et « Plus
 * d'actions » du tiroir les présentent. Toutes les conditions viennent du serveur —
 * `transitions_possibles`, `signature.actions`, `supprimable`, `livrable`, `origine`,
 * `types_avenant_possibles` : l'écran ne recopie aucune règle métier.
 */
import { adresseNouveauDocument } from "../../lib/etudes";
import type { Document } from "../../types/api";
import type { GestesActions } from "./actionsDocument";
import { ORDRE_SIGNATURE, TEXTES_SIGNATURE, libelleTransition } from "./presentation";

/** Un geste proposé sur un document : une action, ou un lien qui s'ouvre ailleurs. */
export interface GesteDocument {
  cle: string;
  libelle: string;
  onChoisir?: () => void;
  /** Lien externe (Drive), ouvert dans un nouvel onglet. */
  href?: string;
  destructif?: boolean;
  /** Geste impossible, et pourquoi : visible, mais inactif (R2). */
  verrou?: string;
  /** Précision sous le libellé : ce que le geste change. */
  aide?: string;
  /** Groupe du geste : un menu trace un trait entre deux groupes. */
  groupe: "etat" | "fichier" | "suppression";
}

/** Pourquoi « Supprimer » est inactif : le serveur dit seulement `supprimable`. */
function raisonNonSupprimable(document: Document): string {
  if (document.statut === "signe") return "Un document signé ne se supprime pas.";
  if (document.signature?.actions.includes("annuler")) {
    return "Le document est en cours de signature\xa0: annulez d'abord l'envoi.";
  }
  return "Ce document ne peut pas être supprimé.";
}

/**
 * Tous les gestes possibles sur un document : signature, statut, avenants, PDF, rattachement,
 * suppression. `naviguer` ouvre la génération d'un avenant.
 */
export function gestesDocument(
  document: Document,
  actions: GestesActions,
  naviguer: (adresse: string) => void,
): GesteDocument[] {
  const gestes: GesteDocument[] = [];
  for (const signature of ORDRE_SIGNATURE) {
    if (!document.signature?.actions.includes(signature)) continue;
    gestes.push({
      cle: `signature:${signature}`,
      libelle: TEXTES_SIGNATURE[signature].libelle,
      destructif: signature === "annuler",
      groupe: "etat",
      onChoisir: () => actions.demander({ action: "signature", document, signature }),
    });
  }
  for (const vers of document.transitions_possibles) {
    gestes.push({
      cle: `statut:${vers}`,
      libelle: libelleTransition(vers),
      groupe: "etat",
      onChoisir: () => actions.demander({ action: "statut", document, vers }),
    });
  }
  for (const type of document.types_avenant_possibles ?? []) {
    gestes.push({
      cle: `avenant:${type.id}`,
      // Le libellé, pas « avenant » : un bon de commande rectificatif n'en est pas un.
      libelle: `Faire un ${type.libelle.toLocaleLowerCase("fr-FR")}`,
      groupe: "etat",
      onChoisir: () =>
        naviguer(adresseNouveauDocument(document.etude_id, { de: document.id, type: type.id })),
    });
  }
  if (document.lien_pdf) {
    gestes.push({
      cle: "pdf:ouvrir",
      libelle: "Ouvrir le PDF",
      href: document.lien_pdf,
      groupe: "fichier",
    });
  }
  if (document.signature?.lien_pdf_signe) {
    gestes.push({
      cle: "pdf:signe",
      libelle: "Ouvrir le PDF signé",
      href: document.signature.lien_pdf_signe,
      groupe: "fichier",
    });
  }
  // Réservé aux documents générés : un fichier importé n'est pas un document Google, le
  // serveur refuse de l'exporter. Un document corrigé à la main se réexporte.
  if (document.origine === "genere") {
    gestes.push({
      cle: "pdf:exporter",
      libelle: "Exporter en PDF",
      groupe: "fichier",
      verrou: actions.exportsEnCours.has(document.id) ? "Export en cours." : undefined,
      // Le bouton dit « Exporter » ; l'aide dit qu'il remplace le PDF précédent (lexique).
      aide: document.lien_pdf
        ? "Remplace le PDF actuel, qui part à la corbeille du Drive."
        : undefined,
      onChoisir: () => actions.exporterPdf(document),
    });
  }
  if (document.livrable) {
    gestes.push({
      cle: "livrable",
      libelle: "Rattacher à un autre livrable",
      groupe: "fichier",
      onChoisir: () => actions.demander({ action: "livrable", document }),
    });
  }
  gestes.push({
    cle: "supprimer",
    libelle: "Supprimer",
    destructif: true,
    groupe: "suppression",
    verrou: document.supprimable ? undefined : raisonNonSupprimable(document),
    onChoisir: () => actions.demander({ action: "supprimer", document }),
  });
  return gestes;
}
