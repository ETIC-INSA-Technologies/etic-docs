/**
 * Types d'extension partages par toute la carte.
 *
 * La carte est declaree en **barre laterale droite** de la fiche Transaction
 * (`crm.record.sidebar`, CAHIER_DES_CHARGES.md §6.1). L'emplacement est fixe par le champ
 * `config.location` de `etic-docs-card-hsmeta.json` ; ce fichier n'en derive que les types
 * manipules par le code React.
 */

import type {
  CrmContext,
  ExtensionPointApiActions,
} from '@hubspot/ui-extensions';

/** Emplacement de la carte : barre laterale droite de la fiche Transaction. */
export type EmplacementCarte = 'crm.record.sidebar';

/** Contexte fourni par HubSpot : utilisateur, portail, enregistrement CRM affiche. */
export type ContexteCarte = CrmContext;

/**
 * Actions fournies par HubSpot pour cet emplacement : `addAlert`, `reloadPage`,
 * `fetchCrmObjectProperties`, `refreshObjectProperties`, `onCrmPropertiesUpdate`,
 * `openIframeModal`, `closeOverlay`, `copyTextToClipboard`, `navigateToPage`.
 */
export type ActionsCarte = ExtensionPointApiActions<EmplacementCarte>;

export interface ProprietesExtension {
  context: ContexteCarte;
  actions: ActionsCarte;
}
