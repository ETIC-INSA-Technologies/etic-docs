/**
 * Constantes de la carte ETIC Docs.
 *
 * Une UI Extension est empaquetee et servie par HubSpot : elle n'a ni fichier `.env` ni
 * configuration a l'execution. Toute valeur d'environnement est donc figee ici, en UN SEUL
 * endroit, et doit rester coherente avec `src/app/app-hsmeta.json` (`permittedUrls`) : un appel
 * `hubspot.fetch()` vers une URL absente de `permittedUrls.fetch` est rejete en 403 par HubSpot.
 *
 * References : CAHIER_DES_CHARGES.md §4.3, §6.1, §7 ; ARCHITECTURE.md §5.2, §7, §9.
 */

/**
 * Base des endpoints de la carte (ARCHITECTURE.md §7 : `/api/v1/carte/*`).
 *
 * TODO(Lot 1 - DEP-01) : confirmer que l'API est bien exposee sur `docs.etic-insa.com/api`
 * derriere le reverse proxy du VPS, et non sur un sous-domaine dedie. ARCHITECTURE.md §12
 * decrit une seule entree publique (`docs.etic-insa.com`) devant les conteneurs `api` et
 * `frontend`, d'ou cette valeur ; toute autre valeur impose de mettre a jour `permittedUrls.fetch`
 * dans `app-hsmeta.json` DANS LE MEME COMMIT.
 */
export const BASE_API_CARTE = 'https://docs.etic-insa.com/api/v1/carte';

/**
 * Base de l'admin web, pour le lien profond « Ouvrir l'admin » (HUB-05).
 * Correspond a la variable backend `ADMIN_BASE_URL` (ARCHITECTURE.md §3.2).
 */
export const BASE_ADMIN = 'https://docs.etic-insa.com';

/**
 * Point d'entree SSO ETIC Members ouvert dans la popup de liage de compte (AUTH-05).
 * Le backend genere le `state` anti-CSRF et redirige vers ETIC Members (ARCHITECTURE.md §5.1) :
 * la carte ne connait ni le protocole SSO ni le moindre secret.
 *
 * TODO(Lot 1 - AUTH-05) : confirmer que `permittedUrls.iframe` doit lister, en plus de cette
 * URL, le domaine d'arrivee de la redirection (`admin.etic-insa.com`). La documentation HubSpot
 * decrit `permittedUrls` comme une liste de prefixes autorises sans preciser le traitement des
 * redirections ; les deux domaines sont declares par prudence dans `app-hsmeta.json`.
 */
export const URL_LIAGE_SSO = 'https://docs.etic-insa.com/api/v1/auth/login';

/** Dimensions de la popup SSO (AUTH-05). `openIframeModal` exige une taille explicite. */
export const TAILLE_POPUP_SSO = { hauteur: 720, largeur: 560 };

/** Droits applicatifs ETIC Members (AUTH-02, ARCHITECTURE.md §3.6). */
export const PERMISSION_MANAGE = 'eticdocs.manage';
export const PERMISSION_READ = 'eticdocs.read';

/**
 * Identifiant de type d'objet HubSpot des contacts, utilise pour construire le lien vers la
 * fiche contact depuis la section « Gestion intervenants » (HUB-03).
 */
export const OBJECT_TYPE_ID_CONTACT = '0-1';

/**
 * Lien profond vers une fiche contact HubSpot.
 *
 * TODO(Lot 1 - HUB-03) : format `app.hubspot.com/contacts/{portalId}/record/{objectTypeId}/{id}`
 * a confirmer sur le portail ETIC lors de la premiere installation (HubSpot a fait evoluer ce
 * format ; l'ancien etait `/contacts/{portalId}/contact/{id}`).
 */
export function lienFicheContact(portalId: number, contactId: string): string {
  return `https://app.hubspot.com/contacts/${portalId}/record/${OBJECT_TYPE_ID_CONTACT}/${contactId}`;
}

/** Lien profond vers la vue d'une etude dans l'admin (HUB-05). */
export function lienAdminEtude(etudeId: number | string): string {
  return `${BASE_ADMIN}/etudes/${etudeId}`;
}
