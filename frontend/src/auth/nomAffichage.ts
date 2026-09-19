import type { Me } from "../types/api";

/**
 * Libellé humain de la session, avec repli explicite.
 *
 * ETIC Members est seul à savoir nommer un membre et sert le résultat tout
 * calculé (`display_name`, AUTHENTICATION.md §3.5) : « Prénom Nom » pour une
 * personne, le **rôle** pour un compte fonctionnel — qui n'a ni prénom ni nom —,
 * l'e-mail à défaut. Ce module ne rejoue donc AUCUNE de ces règles : surtout pas
 * une concaténation prénom + nom, qui afficherait un compte fonctionnel vide.
 *
 * Il n'ajoute qu'un repli, pour le seul cas où le backend n'a pas de libellé :
 * une requête de carte HubSpot, qui ne passe par aucune introspection. Ordre :
 * nom d'affichage → e-mail → identifiant de membre. Les deux derniers sont des
 * pis-aller assumés (une adresse, un UUID) : on ne fabrique jamais un faux nom,
 * et on n'affiche jamais une case vide.
 */
export function nomAffichage(me: Me | null | undefined): string {
  if (!me) return LIBELLE_SESSION_INCONNUE;
  return (
    me.nom_affichage?.trim() ||
    me.email?.trim() ||
    me.membre_id.trim() ||
    LIBELLE_SESSION_INCONNUE
  );
}

/**
 * E-mail à rappeler sous le libellé de la session, ou `null` s'il EST déjà le libellé
 * (repli de `nomAffichage`) : deux fois la même ligne ne renseigne personne.
 */
export function emailDistinct(me: Me | null | undefined): string | null {
  const email = me?.email?.trim();
  return email && email !== nomAffichage(me) ? email : null;
}

/** Dernier recours : une session existe, mais rien ne permet de la nommer. */
export const LIBELLE_SESSION_INCONNUE = "Session";
