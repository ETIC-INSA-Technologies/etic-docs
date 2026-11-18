import { correspondance } from "@etic-insa/ui";
import type { ActeurAudit, ParamsAudit } from "../types/api";

/** Comment un auteur se nomme dans le filtre : son nom d'annuaire (« Prénom Nom », ou le titre
 *  d'un compte fonctionnel), « Système », ou, faute de nom, son identifiant — seul moyen de
 *  distinguer deux membres que l'annuaire ne nomme pas. */
export function libelleActeur(acteur: ActeurAudit): string {
  return acteur.acteur_nom ?? acteur.acteur_id ?? acteur.acteur_type_libelle;
}

/** Clé d'un auteur dans le filtre : son identifiant, ou `systeme`, qui n'en a pas. */
export function cleActeur(acteur: ActeurAudit): string {
  return acteur.acteur_id ?? acteur.acteur_type;
}

/** Auteurs dont le nom (ou le titre d'un compte fonctionnel, ou « Système ») contient la
 *  saisie, sans casse ni accents. */
export function filtrerActeurs(acteurs: readonly ActeurAudit[], texte: string): ActeurAudit[] {
  const correspond = correspondance(texte);
  return acteurs.filter((acteur) => correspond(libelleActeur(acteur)));
}

/** Les paramètres du contrat que désigne la clé d'un auteur (`?acteur=` de l'URL) : un seul
 *  paramètre d'URL, pour qu'un choix soit une seule navigation et jamais deux filtres
 *  contradictoires. */
export function filtreActeur(cle: string): Pick<ParamsAudit, "acteur_id" | "acteur_type"> {
  if (cle === "") return {};
  return cle === "systeme" ? { acteur_type: "systeme" } : { acteur_id: cle };
}

/**
 * L'auteur que désigne sa clé (`?acteur=`), ou `null` sans clé. Absent de la liste des
 * auteurs (lien ancien, liste pas encore lue), un membre reste désigné par son identifiant :
 * le filtre ne doit pas sembler retiré pendant qu'il filtre.
 */
export function acteurDesigne(
  cle: string,
  acteurs: readonly ActeurAudit[] | undefined,
): ActeurAudit | null {
  if (cle === "") return null;
  return (
    acteurs?.find((acteur) => cleActeur(acteur) === cle) ??
    (cle === "systeme"
      ? { acteur_type: "systeme", acteur_type_libelle: "Système" }
      : { acteur_type: "membre", acteur_id: cle, acteur_type_libelle: "Membre" })
  );
}
