/**
 * Types d'extension partages par toute la carte.
 *
 * ## Pourquoi ce fichier existe : le repli du risque 14.1
 *
 * L'emplacement souhaite est la **barre laterale droite** de la fiche Transaction
 * (`crm.record.sidebar`, CAHIER_DES_CHARGES.md §6.1). L'abonnement de l'association est
 * **HubSpot Pro**, et la disponibilite des UI Extensions React a cet emplacement doit etre
 * verifiee en debut de projet (risque 14.1). Le plan de repli est un onglet en colonne centrale
 * (`crm.record.tab`), **sans impact sur le backend**.
 *
 * Ce repli est un changement de configuration d'UNE LIGNE — le champ `config.location` de
 * `etic-docs-card-hsmeta.json` — et d'aucune ligne de code, parce que les deux emplacements
 * exposent exactement le meme contrat d'extension. Verifie dans les declarations de
 * `@hubspot/ui-extensions` 0.15.1 (`dist/shared/types/extension-points.d.ts`) :
 *
 * - `CrmSidebarExtensionPoint`  : `context: CrmContext`, `actions: CrmHostActions & UiePlatformActions`
 * - `StandardCrmExtensionPoint` : `context: CrmContext`, `actions: CrmHostActions & UiePlatformActions`
 *
 * Les deux ne different que par leurs `customComponents` : l'onglet central donne acces aux
 * composants de donnees CRM (`CrmPropertyList`, `CrmAssociationTable`, `CrmStatistics`…), la
 * barre laterale non. **La carte n'en utilise aucun** — uniquement des composants standard du
 * SDK (CHA-02). C'est cette contrainte qui rend le repli gratuit : l'introduire un jour
 * casserait le plan de repli en meme temps que la charte.
 */

import type {
  CrmContext,
  ExtensionPointApiActions,
} from '@hubspot/ui-extensions';

/** Emplacements retenus : souhaite (barre laterale) et repli (onglet central). */
export type EmplacementCarte = 'crm.record.sidebar' | 'crm.record.tab';

/** Contexte fourni par HubSpot : utilisateur, portail, enregistrement CRM affiche. */
export type ContexteCarte = CrmContext;

/**
 * Actions fournies par HubSpot. Identiques pour les deux emplacements (voir ci-dessus) :
 * `addAlert`, `reloadPage`, `fetchCrmObjectProperties`, `refreshObjectProperties`,
 * `onCrmPropertiesUpdate`, `openIframeModal`, `closeOverlay`, `copyTextToClipboard`,
 * `navigateToPage`.
 *
 * Le type est parametre par **l'union des deux emplacements** : si un jour les deux contrats
 * divergeaient, la compilation echouerait ici au lieu de laisser le plan de repli se casser en
 * silence. La garantie n'est donc plus un commentaire, elle est verifiee par le compilateur.
 * C'est le meme procede que l'exemple officiel `legacy-card-converter`, qui declare
 * `hubspot.extend<'crm.record.sidebar' | 'helpdesk.sidebar'>`
 * (https://github.com/HubSpot/ui-extensions-examples).
 */
export type ActionsCarte = ExtensionPointApiActions<EmplacementCarte>;

export interface ProprietesExtension {
  context: ContexteCarte;
  actions: ActionsCarte;
}
