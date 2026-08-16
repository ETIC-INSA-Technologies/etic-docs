/**
 * AUTH-05 — liage de compte unique.
 *
 * Le backend a répondu `account_link_required` (401) : aucun compte ETIC Members ne correspond
 * à cet utilisateur HubSpot, et le rapprochement automatique par email (AUTH-04) n'a rien donné.
 * La carte propose alors une **popup SSO ETIC Members**. Après un liage réussi, la liaison
 * `hubspot_user_id ↔ membre` est persistée côté backend : aucun re-liage n'est demandé ensuite.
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

import { Button, ErrorState, Text } from '@hubspot/ui-extensions';

import { TAILLE_POPUP_SSO, URL_LIAGE_SSO } from '../config.ts';
import type { ActionsCarte } from '../extension.ts';

interface ProprietesEtatLiageRequis {
  actions: ActionsCarte;
  /** Appelée à la fermeture de la popup, quel qu'en soit le résultat. */
  onFermeturePopup: () => void;
}

export function EtatLiageRequis({
  actions,
  onFermeturePopup,
}: ProprietesEtatLiageRequis) {
  const ouvrirPopupSso = () => {
    actions.openIframeModal(
      {
        uri: URL_LIAGE_SSO,
        title: 'Lier mon compte ETIC Members',
        height: TAILLE_POPUP_SSO.hauteur,
        width: TAILLE_POPUP_SSO.largeur,
      },
      // La fermeture de la popup ne prouve pas la réussite du liage : c'est le backend,
      // réinterrogé juste après, qui fait foi. La carte ne suppose jamais que le liage a abouti.
      onFermeturePopup,
    );
  };

  return (
    <ErrorState title="Liez votre compte ETIC Members" type="lock">
      <Text>
        Votre utilisateur HubSpot n’est associé à aucun compte ETIC Members, et
        aucun compte ne porte la même adresse email. Liez votre compte une seule
        fois : les prochaines ouvertures de la carte seront reconnues
        automatiquement.
      </Text>
      <Button variant="primary" onClick={ouvrirPopupSso}>
        Lier mon compte ETIC Members
      </Button>
    </ErrorState>
  );
}
