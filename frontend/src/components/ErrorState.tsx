import { CODE_DELAI_DEPASSE, CODE_RESEAU, ErreurApi } from "@etic-insa/auth";
import { Button } from "./Button";

/**
 * État dégradé LISIBLE (NFR-06) — pièce maîtresse de la résilience côté
 * interface. Toute erreur affichée à l'utilisateur passe par ici, ce qui
 * garantit trois choses :
 *   • jamais d'écran vide ni de spinner infini ;
 *   • un message en français qui dit ce qui s'est passé ET quoi faire ;
 *   • aucune fuite de détail technique inutile (le backend n'envoie déjà ni
 *     trace ni SQL — ARCHITECTURE.md §3.3 — et on n'en invente pas ici).
 *
 * Les cas sont distingués par le `code` machine de l'enveloppe, jamais par le
 * texte du message : un libellé peut changer, un code est un contrat.
 */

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

interface Presentation {
  titre: string;
  message: string;
  ton: "info" | "danger";
  reessayable: boolean;
}

function presenter(erreur: unknown): Presentation {
  if (erreur instanceof ErreurApi) {
    const titreHubspot = TITRES_CORRECTION_HUBSPOT[erreur.code];
    if (titreHubspot) {
      return { titre: titreHubspot, message: erreur.message, ton: "danger", reessayable: false };
    }
    if (erreur.code === "study_already_exists") {
      return {
        titre: "Étude déjà créée",
        message: erreur.message,
        ton: "info",
        reessayable: false,
      };
    }
    // 409 : transition refusée par la machine à états, ou statut modifié entre-temps. Le
    // message du serveur nomme les statuts en jeu ; réessayer à l'identique échouerait.
    if (erreur.code === "invalid_status_transition") {
      return {
        titre: "Changement de statut refusé",
        message: erreur.message,
        ton: "danger",
        reessayable: false,
      };
    }
    if (erreur.serviceIndisponible) {
      return {
        titre: "Service externe indisponible",
        message:
          "HubSpot, Google Drive ou ETIC Members ne répond pas pour le moment. " +
          "Aucune donnée n'a été modifiée : réessayez dans quelques instants.",
        ton: "danger",
        reessayable: true,
      };
    }
    if (erreur.code === CODE_RESEAU || erreur.code === CODE_DELAI_DEPASSE) {
      return {
        titre: "Serveur injoignable",
        message: "La connexion au serveur a échoué. Vérifiez votre réseau puis réessayez.",
        ton: "danger",
        reessayable: true,
      };
    }
    if (erreur.status === 403) {
      const requise = erreur.details?.["required_permission"];
      return {
        titre: "Permission insuffisante",
        message:
          typeof requise === "string"
            ? `Cette action requiert le droit « ${requise} », attribué depuis ETIC Members.`
            : erreur.message,
        ton: "danger",
        reessayable: false,
      };
    }
    if (erreur.status === 404) {
      return {
        titre: "Introuvable",
        message: erreur.message,
        ton: "danger",
        reessayable: false,
      };
    }
    return {
      titre: "Une erreur est survenue",
      message: erreur.message,
      ton: "danger",
      reessayable: erreur.status >= 500 || erreur.status === 0,
    };
  }

  return {
    titre: "Une erreur est survenue",
    message:
      erreur instanceof Error && erreur.message
        ? erreur.message
        : "Erreur inattendue de l'interface.",
    ton: "danger",
    reessayable: true,
  };
}

export function ErrorState({
  erreur,
  onReessayer,
  compact = false,
}: {
  erreur: unknown;
  onReessayer?: () => void;
  compact?: boolean;
}) {
  const { titre, message, ton, reessayable } = presenter(erreur);
  const code = erreur instanceof ErreurApi ? erreur.code : null;
  const bordure = ton === "danger" ? "border-danger/30 bg-danger/5" : "border-info/30 bg-info/5";
  const couleurTitre = ton === "danger" ? "text-danger" : "text-info";

  return (
    <div
      role="alert"
      className={`rounded-lg border ${bordure} ${compact ? "px-4 py-3" : "px-6 py-8"}`}
    >
      <p className={`text-sm font-semibold ${couleurTitre}`}>{titre}</p>
      <p className="mt-1 max-w-prose text-sm text-ink">{message}</p>
      {code && (
        // Le code machine est affiché discrètement : il rend un rapport
        // d'incident exploitable sans exposer d'interne.
        <p className="mt-2 font-mono text-xs text-muted">code : {code}</p>
      )}
      {reessayable && onReessayer && (
        <div className="mt-4">
          <Button taille="sm" variante="secondaire" onClick={onReessayer}>
            Réessayer
          </Button>
        </div>
      )}
    </div>
  );
}
