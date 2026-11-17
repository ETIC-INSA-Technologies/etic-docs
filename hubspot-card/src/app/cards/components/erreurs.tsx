/**
 * Rendu des erreurs de la carte.
 *
 * Règle NFR-06 : **aucun écran vide, aucune erreur brute**. Chaque code d'erreur du backend
 * (ARCHITECTURE.md §3.3) a ici un traitement : un rendu dédié en français avec la conduite à
 * tenir, ou l'un des deux replis génériques déclarés plus bas. `tests/test_contrat_carte.py`
 * échoue si un code du backend n'a ni l'un ni l'autre. Une réponse illisible ou un code inconnu
 * retombe sur un état dégradé neutre : jamais le message technique d'une exception.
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
  CODE_ACCOUNT_LINK_STALE,
  CODE_CONFLICT,
  CODE_CONTRACT_TYPE_MISMATCH,
  CODE_EXTERNAL_SERVICE_UNAVAILABLE,
  CODE_FRAMEWORK_AGREEMENT_UNRESOLVED,
  CODE_INTERNAL_ERROR,
  CODE_INVALID_CONTRACT_TYPE,
  CODE_INVALID_REQUEST,
  CODE_INVALID_STATUS_TRANSITION,
  CODE_FORBIDDEN,
  CODE_INVALID_DEAL_NAME,
  CODE_JSON_SCHEMA_INVALID,
  CODE_NOT_FOUND,
  CODE_NOT_IMPLEMENTED,
  CODE_PAYLOAD_TOO_LARGE,
  CODE_RATE_LIMITED,
  CODE_STUDY_ALREADY_EXISTS,
  CODE_STUDY_IDENTIFIER_TAKEN,
  CODE_STUDY_NUMBER_MISMATCH,
  CODE_UNAUTHENTICATED,
  CODE_VALIDATION_ERROR,
} from '../api/types.ts';
import { CONTACT_SUPPORT } from '../config.ts';

/**
 * Refus **métier attendus**, sans écran dédié : une donnée manque, l'analyse n'est pas prête,
 * l'étude est incohérente, une confirmation est due. Le message rédigé par le serveur dit
 * quoi faire, et la carte vient de relire ce qui en est cause : aucun renvoi au support.
 */
const CODES_REFUS_METIER_SANS_ECRAN: readonly string[] = [
  CODE_CONFLICT,
  CODE_VALIDATION_ERROR,
];

/**
 * Refus du serveur sans écran dédié : la requête a été lue et rejetée, et le message que le
 * serveur rédige pour l'utilisateur suffit. La carte n'envoie que l'identifiant de la
 * transaction : ces refus signalent un état inattendu des données plutôt qu'une saisie à
 * corriger, d'où le renvoi vers le support.
 */
const CODES_REFUS_SANS_ECRAN: readonly string[] = [
  CODE_INVALID_REQUEST,
  CODE_JSON_SCHEMA_INVALID,
  CODE_INVALID_STATUS_TRANSITION,
  CODE_PAYLOAD_TOO_LARGE,
];

/** Pannes d'ETIC Docs lui-même : rien à corriger, seulement à réessayer. */
const CODES_PANNE_SANS_ECRAN: readonly string[] = [CODE_INTERNAL_ERROR];

const MESSAGE_INDISPONIBLE =
  'La carte n’a pas pu joindre ETIC Docs. Réessayez dans quelques instants.';

interface Presentation {
  titre: string;
  message: string;
  /** `lock` : droits ou compte. `support` : action humaine attendue. `error` : panne. */
  type: 'error' | 'lock' | 'support';
  /** Un rechargement peut résoudre le problème. */
  reessayable: boolean;
}

/** Traduit une erreur backend en message actionnable. */
function presenterErreur(erreur: ErreurApi): Presentation {
  switch (erreur.code) {
    // §5.1.1 — la transaction ne permet pas de créer ou de synchroniser l'étude : nom qui ne
    // dérive aucun identifiant (MET-14), transaction renommée (MET-15), type de contrat absent ou
    // contradictoire, identifiant déjà attribué, convention cadre introuvable. Le serveur rédige
    // la conduite à tenir, règle de nommage et identifiants en jeu compris ; la carte en fixe
    // seulement le titre, et un repli court si le message manque.
    case CODE_INVALID_DEAL_NAME:
      return {
        titre: 'Nom de transaction non conforme',
        message:
          erreur.message ||
          'Le nom de la transaction ne permet pas de retrouver l’identifiant de l’étude. Corrigez-le dans HubSpot.',
        type: 'support',
        reessayable: true,
      };
    case CODE_STUDY_NUMBER_MISMATCH:
      return {
        titre: 'Transaction renommée',
        message:
          erreur.message ||
          'Le nom de la transaction ne correspond plus à l’étude enregistrée. Corrigez-le dans HubSpot.',
        type: 'support',
        reessayable: true,
      };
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

    // AUTH-06 — la liaison désigne un membre qu'ETIC Members ne connaît plus. Ni une panne (un
    // rechargement ne changerait rien) ni un liage à faire : un nouveau liage serait refusé tant
    // que l'ancienne liaison existe. Seul un administrateur peut la retirer.
    case CODE_ACCOUNT_LINK_STALE:
      return {
        titre: 'Liaison de compte à revoir',
        message:
          'Votre utilisateur HubSpot est lié à un compte ETIC Members qui n’existe plus : ' +
          'ETIC Docs ne peut pas vous attribuer de droits. Un administrateur ETIC Docs doit ' +
          `retirer cette liaison ; écrivez à ${CONTACT_SUPPORT} en indiquant votre adresse ` +
          'HubSpot. Vous pourrez ensuite lier votre compte depuis cette carte.',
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

    // Le serveur dit ce qui manque, et parfois où aller (une transaction fusionnée : la carte
    // de celle qui reste).
    case CODE_NOT_FOUND:
      return {
        titre: 'Ressource introuvable',
        message:
          erreur.message ||
          'La ressource demandée n’existe pas, ou plus, dans ETIC Docs.',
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

    // NFR-06 — HubSpot, Drive ou ETIC Members indisponible : état dégradé LISIBLE. Le message
    // du serveur nomme le service et dit ce qui a pu se faire malgré la panne : un envoi en
    // signature parti sans confirmation ne doit pas être renvoyé.
    case CODE_EXTERNAL_SERVICE_UNAVAILABLE: {
      const service = erreur.details?.service_libelle;
      return {
        titre: 'Service externe indisponible',
        message:
          erreur.message ||
          `${typeof service === 'string' ? service : 'Un service externe'} ne répond pas. ` +
            'Réessayez dans quelques instants.',
        type: 'error',
        reessayable: true,
      };
    }

    // Limiteur de débit du backend : le plafond de la carte est partagé par tous ses
    // utilisateurs (ARCHITECTURE.md §3.3). Rien n'est cassé, il suffit d'attendre.
    case CODE_RATE_LIMITED:
      return {
        titre: 'Trop de requêtes',
        message:
          'ETIC Docs reçoit trop de requêtes en ce moment. Réessayez dans une minute.',
        type: 'error',
        reessayable: true,
      };

    default:
      break;
  }

  if (CODES_REFUS_METIER_SANS_ECRAN.includes(erreur.code)) {
    return {
      titre: 'Opération refusée',
      message:
        erreur.message || 'ETIC Docs a refusé l’opération et n’a rien modifié.',
      type: 'support',
      reessayable: true,
    };
  }

  if (CODES_REFUS_SANS_ECRAN.includes(erreur.code)) {
    return {
      titre: 'Opération refusée',
      message:
        (erreur.message ||
          'ETIC Docs a refusé l’opération et n’a rien modifié.') +
        ` Si le problème persiste après rechargement, écrivez à ${CONTACT_SUPPORT}.`,
      type: 'support',
      reessayable: true,
    };
  }

  if (CODES_PANNE_SANS_ECRAN.includes(erreur.code)) {
    return {
      titre: 'ETIC Docs indisponible',
      message:
        'ETIC Docs n’a pas pu traiter la demande. Réessayez dans quelques instants.',
      type: 'error',
      reessayable: true,
    };
  }

  // Réponse illisible, service injoignable ou code inconnu de cette carte : le message porté
  // par l'erreur n'est pas affiché — il peut être technique. La cause est déjà journalisée par
  // `api/client.ts`.
  return {
    titre: 'ETIC Docs indisponible',
    message: MESSAGE_INDISPONIBLE,
    type: 'error',
    reessayable: true,
  };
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
 * Erreur non bloquante : la carte reste affichée et signale l'incident au-dessus des onglets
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
