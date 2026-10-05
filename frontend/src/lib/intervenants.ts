/**
 * Désignation d'un intervenant à l'écran (MET-16, MET-18).
 *
 * ETIC Docs ne connaît d'une personne que son **identifiant de contact HubSpot** : le nom
 * est lu dans HubSpot au moment où il s'affiche (`GET /etudes/intervenants`), jamais
 * stocké, jamais recopié dans une liste locale ni dans l'URL — qui, elle, ne porte que
 * l'identifiant. Ces fonctions sont donc le seul endroit où un contact prend un nom, et
 * elles retombent toujours sur son identifiant quand HubSpot n'a pas répondu.
 */
import type { IntervenantConnu, IntervenantsConnus } from "../types/api";

/** Vrai si HubSpot n'a pas répondu : les intervenants connus sont alors listés sans nom. */
export function nomsIndisponibles(connus: IntervenantsConnus | undefined): boolean {
  return (connus?.sources_indisponibles ?? []).length > 0;
}

/** Un contact dont le nom manque : dit ce qu'on sait de lui, sans faire croire à un anonyme. */
export function libelleContactInconnu(hubspotContactId: string): string {
  return `Contact HubSpot ${hubspotContactId}`;
}

/** Nom HubSpot de l'intervenant, ou son identifiant de contact à défaut. */
export function libelleIntervenant(intervenant: IntervenantConnu): string {
  return intervenant.nom ?? libelleContactInconnu(intervenant.hubspot_contact_id);
}

/** Nom d'un contact parmi les intervenants connus — son identifiant tant qu'il n'y figure
 *  pas (liste non chargée, HubSpot muet, intervenant retiré d'un JSON d'étude). */
export function libelleContact(
  hubspotContactId: string,
  connus: readonly IntervenantConnu[] | undefined,
): string {
  const connu = connus?.find((intervenant) => intervenant.hubspot_contact_id === hubspotContactId);
  return connu ? libelleIntervenant(connu) : libelleContactInconnu(hubspotContactId);
}
