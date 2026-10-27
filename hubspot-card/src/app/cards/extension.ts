/**
 * Types d'extension partages par les cartes de la fiche Transaction.
 *
 * Deux emplacements : la **barre laterale droite** (`crm.record.sidebar`, l'aperçu des
 * documents, `CarteResume.tsx`) et la **colonne du milieu** (`crm.record.tab`, la carte d'étude,
 * `CarteEtude.tsx`). L'emplacement d'une
 * carte est fixe par le champ `config.location` de son `*-hsmeta.json` ; ce fichier n'en derive
 * que les types manipules par le code React. Les deux emplacements fournissent le meme contexte
 * (`CrmContext`) et les memes actions (`CrmHostActions & UiePlatformActions`) : un composant
 * partage se type par `EmplacementCarte`, un point d'entree par son emplacement exact.
 */

import type {
  ExtensionPointApiActions,
  ExtensionPointApiContext,
} from '@hubspot/ui-extensions';

/** Barre laterale droite de la fiche Transaction. */
export type EmplacementBarreLaterale = 'crm.record.sidebar';

/** Colonne du milieu de la fiche Transaction, dans un onglet. */
export type EmplacementOnglet = 'crm.record.tab';

/** L'un ou l'autre : ce que type un composant monte par les deux cartes. */
export type EmplacementCarte = EmplacementBarreLaterale | EmplacementOnglet;

/**
 * Contexte et actions que HubSpot passe au point d'entree d'un emplacement : utilisateur, portail,
 * enregistrement CRM affiche ; `addAlert`, `reloadPage`, `fetchCrmObjectProperties`,
 * `refreshObjectProperties`, `onCrmPropertiesUpdate`, `openIframeModal`, `closeOverlay`,
 * `copyTextToClipboard`, `navigateToPage`.
 */
export interface ProprietesExtension<
  TEmplacement extends EmplacementCarte = EmplacementCarte,
> {
  context: ExtensionPointApiContext<TEmplacement>;
  actions: ExtensionPointApiActions<TEmplacement>;
}
