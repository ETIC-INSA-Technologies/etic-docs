/**
 * Désignation d'un intervenant ou d'un client à l'écran (MET-16, MET-18).
 *
 * ETIC Docs ne connaît d'une personne que son **identifiant de contact HubSpot** : le nom
 * est lu dans HubSpot au moment où il s'affiche (`GET /etudes/intervenants`,
 * `GET /etudes/{id}/clients`), jamais
 * stocké, jamais recopié dans une liste locale ni dans l'URL — qui, elle, ne porte que
 * l'identifiant. Ces fonctions sont donc le seul endroit où un contact prend un nom, et
 * elles retombent toujours sur son identifiant quand HubSpot n'a pas répondu.
 */
import { correspondance } from "@etic-insa/ui";
import type { ClientConnu, IntervenantConnu, IntervenantsConnus } from "../types/api";

/** Vrai si HubSpot n'a pas répondu : les intervenants connus sont alors listés sans nom. */
export function nomsIndisponibles(connus: IntervenantsConnus | undefined): boolean {
  return (connus?.sources_indisponibles ?? []).length > 0;
}

/** Un contact dont le nom manque : dit ce qu'on sait de lui, sans faire croire à un anonyme. */
export function libelleContactInconnu(hubspotContactId: string): string {
  return `Contact HubSpot ${hubspotContactId}`;
}

/** Un contact tel que le serveur le nomme : intervenant connu ou client d'une étude. */
type ContactNomme = Pick<IntervenantConnu | ClientConnu, "hubspot_contact_id" | "nom">;

/** Nom HubSpot du contact, ou son identifiant de contact à défaut. */
export function libelleIntervenant(contact: ContactNomme): string {
  return contact.nom ?? libelleContactInconnu(contact.hubspot_contact_id);
}

/** Nom d'un contact parmi ceux que le serveur a nommés (intervenants connus, clients d'une
 *  étude) — son identifiant tant qu'il n'y figure pas (liste non chargée, HubSpot muet,
 *  contact retiré d'un JSON d'étude). */
export function libelleContact(
  hubspotContactId: string,
  connus: readonly ContactNomme[] | undefined,
): string {
  const connu = connus?.find((contact) => contact.hubspot_contact_id === hubspotContactId);
  return connu ? libelleIntervenant(connu) : libelleContactInconnu(hubspotContactId);
}

/** Intervenants connus dont le nom (ou l'identifiant, sans nom) contient la saisie, sans
 *  casse ni accents. */
export function filtrerIntervenants(
  intervenants: readonly IntervenantConnu[],
  texte: string,
): IntervenantConnu[] {
  const correspond = correspondance(texte);
  return intervenants.filter((intervenant) => correspond(libelleIntervenant(intervenant)));
}

/**
 * L'intervenant désigné par son identifiant de contact (filtre de l'URL), ou `null` sans
 * identifiant. Absent des intervenants connus (lien ancien, liste pas encore lue), il reste
 * désigné par son identifiant : le filtre ne doit pas sembler retiré pendant qu'il filtre.
 */
export function intervenantDesigne(
  hubspotContactId: string,
  connus: readonly IntervenantConnu[] | undefined,
): IntervenantConnu | null {
  if (hubspotContactId === "") return null;
  return (
    connus?.find((connu) => connu.hubspot_contact_id === hubspotContactId) ?? {
      hubspot_contact_id: hubspotContactId,
      nom: null,
      nb_etudes: 0,
    }
  );
}
