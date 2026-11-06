import { Badge, ButtonLink } from "@etic-insa/ui";
import type { EvenementAudit } from "../../types/api";
import { adresseCible, designationCible, nomCible } from "./cibles";

/** La cible d'un événement : son type en clair et ce qui la désigne (numéro d'étude, code du
 *  type…), en lien quand l'admin sait l'ouvrir (R11). */
export function Cible({ evenement }: { evenement: EvenementAudit }) {
  const designation = designationCible(evenement);
  const contenu = designation
    ? `${nomCible(evenement.cible_type)} ${designation}`
    : nomCible(evenement.cible_type);
  const adresse = adresseCible(evenement);
  return adresse ? (
    <ButtonLink href={adresse} variant="link" size="inline">
      {contenu}
    </ButtonLink>
  ) : (
    <span>{contenu}</span>
  );
}

/** L'auteur d'un événement : le système ou un membre. Le journal ne connaît pas son nom, et
 *  son identifiant n'apprend rien au lecteur (R11). Une catégorie, pas un état (R7). */
export function Acteur({ evenement }: { evenement: EvenementAudit }) {
  return <Badge variant="outline">{evenement.acteur_type_libelle}</Badge>;
}
