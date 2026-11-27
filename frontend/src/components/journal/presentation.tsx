import { Badge, ButtonLink, Toggletip } from "@etic-insa/ui";
import { CircleHelpIcon } from "lucide-react";
import type { EvenementAudit } from "../../types/api";
import { LienCellule } from "../LienCellule";
import { adresseCible, designationCible } from "./cibles";

/** Les identifiants techniques d'un événement : leur libellé, et ce qu'ils sont. */
const IDENTIFIANTS = {
  correlation: {
    libelle: "Corrélation",
    explication:
      "Identifiant de la requête qui a produit l'événement : les événements d'une même opération le partagent, et les journaux du serveur le citent.",
  },
  cible: {
    libelle: "Identifiant de la cible",
    explication:
      "Identifiant interne de l'élément concerné (étude, document, type de document, paramètre…). Il ne change pas quand l'élément est renommé.",
  },
  acteur: {
    libelle: "Identifiant de l'auteur",
    explication:
      "Identifiant du membre dans ETIC Members. Il ne change pas quand le membre change de nom.",
  },
} as const;

/** Libellé d'un identifiant technique (filtres et détail), suivi d'une icône d'aide qui dit ce
 *  qu'il est, au survol, au focus ou au toucher. */
export function LibelleIdentifiant({ quoi }: { quoi: keyof typeof IDENTIFIANTS }) {
  const { libelle, explication } = IDENTIFIANTS[quoi];
  return (
    <span className="inline-flex items-center gap-1">
      {libelle}
      <Toggletip explication={explication} className="rounded-full text-muted-foreground">
        <CircleHelpIcon className="size-3.5" aria-hidden />
      </Toggletip>
    </span>
  );
}

/** La cible d'un événement : son type en clair (nommé par le serveur) et ce qui la désigne
 *  (numéro d'étude, code du type…), en lien quand l'admin sait l'ouvrir (R11). `dansCellule` :
 *  dans une cellule de tableau, un `LienCellule` (R19). */
export function Cible({
  evenement,
  dansCellule = false,
}: {
  evenement: EvenementAudit;
  dansCellule?: boolean;
}) {
  const designation = designationCible(evenement);
  const contenu = designation
    ? `${evenement.cible_libelle} ${designation}`
    : evenement.cible_libelle;
  const adresse = adresseCible(evenement);
  if (!adresse) return <span>{contenu}</span>;
  return dansCellule ? (
    <LienCellule href={adresse}>{contenu}</LienCellule>
  ) : (
    <ButtonLink href={adresse} variant="link" size="inline">
      {contenu}
    </ButtonLink>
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
