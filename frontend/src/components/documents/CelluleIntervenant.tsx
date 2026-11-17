import { useNomContact } from "../../hooks/useEtudes";
import { ValeurAbsente } from "../ValeurAbsente";

/**
 * Intervenant désigné par un document (MET-16), nommé depuis HubSpot.
 *
 * Le document ne porte que l'identifiant de contact : le nom est LU dans la liste des
 * intervenants connus — la requête du filtre, mutualisée par react-query — et jamais
 * stocké par ETIC Docs (MET-18). Liste absente ou HubSpot muet : l'identifiant s'affiche,
 * ce qui reste vrai, plutôt qu'un vide qui laisserait croire à un document d'étude.
 *
 * Un document d'une autre famille ne désigne personne : la cellule reste un tiret.
 */
export function CelluleIntervenant({
  hubspotContactId,
}: {
  hubspotContactId: string | null | undefined;
}) {
  const nomContact = useNomContact();
  if (!hubspotContactId) return <ValeurAbsente />;
  return <>{nomContact(hubspotContactId)}</>;
}
