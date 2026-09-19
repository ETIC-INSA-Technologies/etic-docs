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
 * A verifier en recette (DEP-01) : l'API est bien exposee sur `docs.etic-insa.com/api` derriere
 * le reverse proxy du VPS, et non sur un sous-domaine dedie. ARCHITECTURE.md §12 decrit une seule
 * entree publique (`docs.etic-insa.com`) devant les conteneurs `api` et `frontend`, d'ou cette
 * valeur ; toute autre valeur impose de mettre a jour `permittedUrls.fetch` dans
 * `app-hsmeta.json` DANS LE MEME COMMIT (`tests/test_contrat_carte.py` verifie leur accord).
 */
export const BASE_API_CARTE = 'https://docs.etic-insa.com/api/v1/carte';

/*
 * Aucune base d'admin ici, volontairement (HUB-05). Le lien « Ouvrir l'admin » est le champ
 * `lien_admin` du contexte, construit par le backend depuis `ADMIN_BASE_URL` : le domaine de
 * l'admin differe entre dev, recette et production, et la carte n'a pas a le connaitre.
 */

/**
 * Contact de support de l'app, affiche quand seule une intervention humaine debloque la carte
 * (liaison de compte a reprendre). Miroir de `config.support.supportEmail` de
 * `src/app/app-hsmeta.json` : les deux se modifient ensemble.
 */
export const CONTACT_SUPPORT = 'responsable.dsi@etic-insa.com';

/*
 * Aucune URL de liage ici, volontairement (AUTH-05). Le lien de connexion est **emis par le
 * backend** avec son refus `account_link_required` (`details.url_liage`) : il porte un jeton a
 * usage unique qui scelle l'identite HubSpot etablie par la signature. Une URL en dur ne pourrait
 * pas la porter, et le liage ne peut pas aboutir sans elle — voir `components/EtatLiageRequis.tsx`.
 */

/**
 * Droit applicatif ETIC Members qui ouvre les ecritures de la carte (AUTH-02, ARCHITECTURE.md
 * §3.6). Les droits sont cumulatifs (`manage` ⇒ `write` ⇒ `read`) et le backend sert la liste
 * deja developpee. Seul `write` a une constante : le backend refuse la lecture sans `read`, et ne
 * sert le lien de l'admin qu'aux comptes `manage`.
 */
export const PERMISSION_WRITE = 'eticdocs.write';

/**
 * Identifiant de type d'objet HubSpot des contacts, utilise pour construire le lien vers la
 * fiche contact depuis la section « Gestion intervenants » (HUB-03).
 */
const OBJECT_TYPE_ID_CONTACT = '0-1';

/**
 * Lien profond vers une fiche contact HubSpot (HUB-03).
 *
 * `app.hubspot.com/contacts/{portalId}/record/{objectTypeId}/{id}` est le format actuel documente
 * par HubSpot pour les fiches d'objets CRM (l'ancien etait `/contacts/{portalId}/contact/{id}`).
 * A verifier en recette sur le portail ETIC : un clic depuis la section « Gestion intervenants »
 * ouvre la bonne fiche contact.
 */
export function lienFicheContact(portalId: number, contactId: string): string {
  return `https://app.hubspot.com/contacts/${portalId}/record/${OBJECT_TYPE_ID_CONTACT}/${contactId}`;
}
