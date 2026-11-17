import { Badge, ButtonLink } from "@etic-insa/ui";
import type { EvenementAudit } from "../../types/api";
import { adresseCible, designationCible } from "./cibles";

/** La cible d'un événement : son type en clair (nommé par le serveur) et ce qui la désigne
 *  (numéro d'étude, code du type…), en lien quand l'admin sait l'ouvrir (R11). */
export function Cible({ evenement }: { evenement: EvenementAudit }) {
  const designation = designationCible(evenement);
  const contenu = designation
    ? `${evenement.cible_libelle} ${designation}`
    : evenement.cible_libelle;
  const adresse = adresseCible(evenement);
  return adresse ? (
    <ButtonLink href={adresse} variant="link" size="inline">
      {contenu}
    </ButtonLink>
  ) : (
    <span>{contenu}</span>
  );
}

/** L'auteur d'un événement : le membre par son nom, lu dans l'annuaire par le serveur ; à
 *  défaut (action système, annuaire muet), sa catégorie — son identifiant n'apprend rien au
 *  lecteur (R11). Une catégorie, pas un état (R7). */
export function Acteur({ evenement }: { evenement: EvenementAudit }) {
  return evenement.acteur_nom ? (
    <span className="whitespace-nowrap">{evenement.acteur_nom}</span>
  ) : (
    <Badge variant="outline">{evenement.acteur_type_libelle}</Badge>
  );
}
