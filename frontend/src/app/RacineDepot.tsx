import { QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Outlet, useRouteError } from "react-router-dom";
import { ErrorState } from "../components/ErrorState";
import { creerQueryClient } from "../lib/queryClient";

const CLASSE_PAGE_DEPOT = "page-depot";

/** Fond et échelle propres à la page, posés sur `<html>` (voir `index.css`) : la page
 *  s'affiche dans une fenêtre HubSpot et doit s'y fondre. */
function useAspectPageDepot() {
  useEffect(() => {
    document.documentElement.classList.add(CLASSE_PAGE_DEPOT);
    return () => document.documentElement.classList.remove(CLASSE_PAGE_DEPOT);
  }, []);
}

/**
 * Racine de la page de dépôt (AUTH-09) — délibérément PLUS PAUVRE que `Root`.
 *
 * Elle fournit le client de requêtes, et rien d'autre. Surtout pas
 * `AuthProvider` : celui-ci constate la session au montage (`GET /auth/me`) et
 * traduit tout 401 en retour vers le SSO. Sur cette page, le titulaire du lien
 * n'a pas de session — il serait renvoyé vers un écran de connexion qui n'a rien
 * à voir avec ce qu'il est venu faire, et le refus d'un jeton expiré
 * disparaîtrait derrière une redirection.
 *
 * Conséquence voulue : aucun contexte d'identité n'existe sous cette racine, et
 * donc aucun écran de l'admin ne peut y être monté par inadvertance.
 */
export function RacineDepot() {
  const [queryClient] = useState(creerQueryClient);
  useAspectPageDepot();
  return (
    <QueryClientProvider client={queryClient}>
      <Outlet />
    </QueryClientProvider>
  );
}

/**
 * Dernier filet de la page de dépôt. Le filet de l'admin propose « Revenir à
 * l'accueil » ; ici, il n'y a pas d'accueil à proposer — la page ne donne accès
 * à aucune autre donnée ni action, et un lien vers l'admin en serait une.
 */
export function ErreurDepot() {
  const erreur = useRouteError();
  useAspectPageDepot();
  const message =
    erreur instanceof Error ? erreur.message : "Erreur inattendue au chargement de la page.";
  return (
    <main className="p-1">
      <ErrorState erreur={new Error(message)} />
      <p className="mt-4 max-w-prose text-sm text-muted">
        Rouvrez le dépôt depuis la carte ETIC Docs de la transaction pour obtenir un nouveau
        lien.
      </p>
    </main>
  );
}
