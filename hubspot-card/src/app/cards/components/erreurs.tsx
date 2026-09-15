/**
 * Rendu des erreurs de la carte.
 *
 * Règle NFR-06 : **aucun écran vide, aucune erreur brute**. Chaque code d'erreur métier du
 * backend (ARCHITECTURE.md §3.3) a ici un rendu explicite en français, avec la conduite à tenir.
 * Un code inconnu retombe sur un état dégradé lisible plutôt que sur un message technique.
 *
 * C'est le **seul** endroit où sont rédigés les messages d'erreur de la carte : un libellé
 * n'existe qu'une fois, et les états MET-14 / MET-15 / AUTH-05 / NFR-06 ne peuvent pas diverger
 * d'un écran à l'autre.
 */

import { Alert, Button, ErrorState, Text } from '@hubspot/ui-extensions';

import type { ErreurApi } from '../api/client.ts';
import {
  CODE_ACCOUNT_ALUMNI,
  CODE_ACCOUNT_DISABLED,
  CODE_ACCOUNT_LINK_REQUIRED,
  CODE_CONTRACT_TYPE_MISMATCH,
  CODE_EXTERNAL_SERVICE_UNAVAILABLE,
  CODE_FRAMEWORK_AGREEMENT_UNRESOLVED,
  CODE_INVALID_CONTRACT_TYPE,
  CODE_FORBIDDEN,
  CODE_INVALID_DEAL_NAME,
  CODE_NOT_FOUND,
  CODE_NOT_IMPLEMENTED,
  CODE_STUDY_ALREADY_EXISTS,
  CODE_STUDY_IDENTIFIER_TAKEN,
  CODE_STUDY_NUMBER_MISMATCH,
  CODE_UNAUTHENTICATED,
} from '../api/types.ts';

function texteDetail(
  details: Record<string, unknown> | null,
  cle: string,
): string | null {
  const valeur = details?.[cle];
  return typeof valeur === 'string' || typeof valeur === 'number'
    ? String(valeur)
    : null;
}

interface Presentation {
  titre: string;
  message: string;
  /** `lock` : droits ou compte. `support` : action humaine attendue. `error` : panne. */
  type: 'error' | 'lock' | 'support';
  /** Un rechargement peut résoudre le problème. */
  reessayable: boolean;
}

/** Traduit une erreur backend en message actionnable. */
export function presenterErreur(erreur: ErreurApi): Presentation {
  switch (erreur.code) {
    // MET-14 — le nom de la transaction ne permet pas de dériver l'identifiant d'étude.
    // La carte n'a rien à corriger : elle invite à corriger le NOM DE LA TRANSACTION.
    case CODE_INVALID_DEAL_NAME: {
      const nom = texteDetail(erreur.details, 'dealname');
      return {
        titre: 'Nom de transaction non conforme',
        message:
          `Le nom de la transaction${nom ? ` (« ${nom} »)` : ''} doit commencer par les quatre ` +
          'chiffres du numéro (forme « NNNN - libellé »), ou prendre la forme « NNNN - BC n » ' +
          'pour un bon de commande. Corrigez le nom de la transaction dans HubSpot, puis ' +
          'rechargez la carte. Aucune étude n’a été créée ni modifiée.',
        type: 'support',
        reessayable: true,
      };
    }

    // MET-15 — écart apparu après renommage. Jamais corrigé automatiquement : on corrige HubSpot,
    // ou, s'il est juste, on renumérote l'étude depuis le bandeau (§5.1.1).
    case CODE_STUDY_NUMBER_MISMATCH: {
      const enBase = texteDetail(erreur.details, 'numero_en_base');
      const derive = texteDetail(erreur.details, 'numero_derive');
      const precision =
        enBase && derive
          ? ` Identifiant enregistré : ${enBase} ; identifiant désigné par le nom actuel : ${derive}.`
          : '';
      return {
        titre: 'Transaction renommée',
        message:
          'Le nom de la transaction a changé et ne correspond plus à l’étude enregistrée.' +
          precision +
          ' Si HubSpot est juste, renumérotez l’étude depuis le bandeau de la carte ; sinon, ' +
          'corrigez le nom de la transaction dans HubSpot, puis rechargez la carte.',
        type: 'support',
        reessayable: true,
      };
    }

    // §5.1.1 — la transaction ne permet pas de créer ou de synchroniser l'étude : type de
    // contrat absent ou contradictoire, identifiant déjà attribué, convention cadre introuvable.
    // Le serveur rédige la conduite à tenir ; la carte en fixe seulement le titre.
    case CODE_INVALID_CONTRACT_TYPE:
      return {
        titre: 'Type de contrat à renseigner',
        message:
          erreur.message ||
          'Renseignez le type de contrat de la transaction dans HubSpot.',
        type: 'support',
        reessayable: true,
      };
    case CODE_CONTRACT_TYPE_MISMATCH:
      return {
        titre: 'Type de contrat incohérent',
        message:
          erreur.message ||
          'Le type de contrat ne correspond pas au nom de la transaction. Corrigez-le dans HubSpot.',
        type: 'support',
        reessayable: true,
      };
    case CODE_STUDY_IDENTIFIER_TAKEN:
      return {
        titre: 'Identifiant d’étude déjà attribué',
        message:
          erreur.message ||
          'Cet identifiant est déjà celui d’une autre étude. Corrigez le nom de la transaction dans HubSpot.',
        type: 'support',
        reessayable: true,
      };
    case CODE_FRAMEWORK_AGREEMENT_UNRESOLVED:
      return {
        titre: 'Convention cadre introuvable',
        message:
          erreur.message ||
          'La convention cadre de ce bon de commande est introuvable dans HubSpot.',
        type: 'support',
        reessayable: true,
      };
    case CODE_STUDY_ALREADY_EXISTS:
      return {
        titre: 'Étude déjà créée',
        message:
          erreur.message || 'Cette transaction est déjà rattachée à une étude.',
        type: 'support',
        reessayable: true,
      };

    // AUTH-05 — normalement traité en amont par l'écran dédié `EtatLiageRequis`.
    case CODE_ACCOUNT_LINK_REQUIRED:
      return {
        titre: 'Compte ETIC Docs non lié',
        message:
          'Votre utilisateur HubSpot n’est associé à aucun compte ETIC Members. Liez votre ' +
          'compte pour accéder aux documents de l’étude.',
        type: 'lock',
        reessayable: false,
      };

    // AUTH-06 — le compte ETIC Members lié n'est plus actif dans l'annuaire. Distinct d'un
    // manque de droits : il n'y a rien à demander à un administrateur ETIC Docs.
    case CODE_ACCOUNT_DISABLED:
      return {
        titre: 'Compte ETIC Members désactivé',
        message:
          'Votre compte ETIC Members est désactivé : ETIC Docs n’applique aucun droit à un ' +
          'compte inactif. La réactivation relève d’un administrateur ETIC Members.',
        type: 'lock',
        reessayable: false,
      };

    // AUTH-06 — ancien membre : l'accès aux études d'ETIC n'a plus lieu d'être.
    case CODE_ACCOUNT_ALUMNI:
      return {
        titre: 'Compte ancien membre',
        message:
          'Votre compte ETIC Members est celui d’un ancien membre. Les études ne sont ' +
          'accessibles qu’aux membres en activité.',
        type: 'lock',
        reessayable: false,
      };

    // AUTH-06 — les droits appliqués sont ceux du compte ETIC Members associé.
    case CODE_FORBIDDEN:
      return {
        titre: 'Accès refusé',
        message:
          'Votre compte ETIC Members ne dispose pas des droits nécessaires sur ETIC Docs. ' +
          'Contactez un administrateur de l’association.',
        type: 'lock',
        reessayable: false,
      };

    case CODE_UNAUTHENTICATED:
      return {
        titre: 'Session non reconnue',
        message:
          'ETIC Docs n’a pas pu authentifier cette requête. Rechargez la fiche ; si le problème ' +
          'persiste, signalez-le à un administrateur.',
        type: 'lock',
        reessayable: true,
      };

    case CODE_NOT_FOUND:
      return {
        titre: 'Ressource introuvable',
        message: 'La ressource demandée n’existe pas, ou plus, dans ETIC Docs.',
        type: 'support',
        reessayable: true,
      };

    // Stub assumé du socle (ARCHITECTURE.md §1.1) : un stub ne ment pas sur son état.
    case CODE_NOT_IMPLEMENTED:
      return {
        titre: 'Fonction pas encore disponible',
        message:
          'Cette opération n’est pas encore implémentée dans ETIC Docs. Elle le sera avec la ' +
          'suite du socle.',
        type: 'support',
        reessayable: false,
      };

    // NFR-06 — HubSpot, Drive ou ETIC Members indisponible : état dégradé LISIBLE.
    case CODE_EXTERNAL_SERVICE_UNAVAILABLE: {
      const service = texteDetail(erreur.details, 'service');
      return {
        titre: 'Service externe indisponible',
        message:
          `Un service externe${service ? ` (${service})` : ''} ne répond pas. Aucune donnée n’a ` +
          'été modifiée. Réessayez dans quelques instants.',
        type: 'error',
        reessayable: true,
      };
    }

    default:
      return {
        titre: 'ETIC Docs indisponible',
        message:
          erreur.message ||
          'La carte n’a pas pu joindre ETIC Docs. Réessayez dans quelques instants.',
        type: 'error',
        reessayable: true,
      };
  }
}

interface ProprietesEtatErreur {
  erreur: ErreurApi;
  onReessayer: () => void;
}

/** Erreur bloquante : la carte ne peut rien afficher d'autre. */
export function EtatErreurCarte({ erreur, onReessayer }: ProprietesEtatErreur) {
  const presentation = presenterErreur(erreur);
  return (
    <ErrorState title={presentation.titre} type={presentation.type}>
      <Text>{presentation.message}</Text>
      {presentation.reessayable ? (
        <Button variant="secondary" onClick={onReessayer}>
          Réessayer
        </Button>
      ) : null}
    </ErrorState>
  );
}

/**
 * Erreur non bloquante : la carte reste affichée et signale l'incident au-dessus des sections
 * (échec d'une resynchronisation, écart de numéro…).
 */
export function AlerteErreur({ erreur }: { erreur: ErreurApi }) {
  const presentation = presenterErreur(erreur);
  return (
    <Alert
      title={presentation.titre}
      variant={presentation.type === 'error' ? 'error' : 'warning'}
    >
      {presentation.message}
    </Alert>
  );
}
