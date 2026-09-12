/**
 * AUTH-05 — liage de compte unique.
 *
 * Le backend a répondu `account_link_required` (401) : aucun compte ETIC Members ne correspond
 * à cet utilisateur HubSpot, et le rapprochement automatique par email (AUTH-04) n'a rien donné.
 * La carte propose alors d'ouvrir le SSO ETIC Members **dans un onglet du navigateur**. Après un
 * liage réussi, la liaison `hubspot_user_id ↔ membre` est persistée côté backend : aucun
 * re-liage n'est demandé ensuite.
 *
 * **Pourquoi un onglet et non une modale iframe.** Le SSO ETIC Members n'est pas embarquable
 * dans une iframe, et ce n'est pas une limitation temporaire :
 *
 * - ETIC Members sert `frame-ancestors 'none'` sur toutes ses pages ;
 * - Google, qui porte l'authentification, refuse d'être affiché dans une iframe ;
 * - la session ETIC Members vit dans le `localStorage`, partitionné par navigateur dans une
 *   iframe tierce : même affichée, la fenêtre repartirait sans session.
 *
 * `openIframeModal` était donc voué à afficher une page vide. Une évolution du SSO côté serveur
 * ne lève aucun de ces trois points.
 *
 * **Conséquence sur l'enchaînement.** Un onglet ouvert par un lien ne rend pas la main à
 * l'extension : il n'y a pas de rappel de fermeture. C'est donc l'utilisateur qui signale son
 * retour, et le backend — réinterrogé à ce moment — qui fait foi. La carte ne suppose jamais
 * que le liage a abouti, ce qui était déjà la règle avec la modale.
 *
 * Ce qui n'est volontairement PAS fait ici :
 * - aucune saisie d'identifiants dans la carte — le SSO se déroule entièrement chez ETIC Members ;
 * - aucun secret et aucun jeton ne transite par l'extension ;
 * - aucune décision sur le refus ou l'échec du liage.
 *
 * TODO(Lot 1 — §15.4) : le comportement de la carte pour un utilisateur HubSpot sans compte
 * ETIC Members qui refuse ou échoue le liage n'est **pas tranché** (carte bloquée avec message
 * explicite vs lecture minimale sans compte, déconseillée). En attendant l'arbitrage, la carte
 * affiche un message explicite et laisse l'utilisateur relancer le liage — elle ne présume
 * d'aucune des deux options. Voir CAHIER_DES_CHARGES.md §15.
 */

import { Button, ErrorState, Link, Text } from '@hubspot/ui-extensions';

interface ProprietesEtatLiageRequis {
  /**
   * Lien de connexion, **émis par le backend** pour cet utilisateur HubSpot (AUTH-05).
   * `null` tant qu'il n'a pas été obtenu : aucun lien n'est alors affiché — mieux vaut inviter
   * à réessayer qu'offrir un lien mort.
   */
  urlLiage: string | null;
  /** Appelée quand l'utilisateur déclare son retour : le backend seul dit si le liage a pris. */
  onRetourLiage: () => void;
}

export function EtatLiageRequis({
  urlLiage,
  onRetourLiage,
}: ProprietesEtatLiageRequis) {
  return (
    <ErrorState title="Liez votre compte ETIC Members" type="lock">
      <Text>
        Votre utilisateur HubSpot n’est associé à aucun compte ETIC Members, et
        aucun compte ne porte la même adresse email. Liez votre compte une seule
        fois : les prochaines ouvertures de la carte seront reconnues
        automatiquement.
      </Text>
      {urlLiage ? (
        <>
          <Text>
            La connexion s’ouvre dans un nouvel onglet. Revenez ensuite ici et
            cliquez sur « J’ai lié mon compte ».
          </Text>
          <Link href={{ url: urlLiage, external: true }}>
            Se connecter avec ETIC Members
          </Link>
        </>
      ) : (
        <Text>
          Le lien de connexion n’a pas pu être préparé. Rechargez la fiche pour
          réessayer.
        </Text>
      )}
      <Button variant="primary" onClick={onRetourLiage}>
        J’ai lié mon compte
      </Button>
    </ErrorState>
  );
}
