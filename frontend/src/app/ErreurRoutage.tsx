import { isRouteErrorResponse, useRouteError } from "react-router-dom";
import { Button } from "../components/Button";
import { ErrorState } from "../components/ErrorState";

/**
 * Dernier filet : erreur remontée AU NIVEAU DU ROUTEUR (route inconnue avant
 * montage du `Layout`, échec d'un chargement de module…). La `PageBoundary`
 * couvre les plantages DANS une page ; celle-ci couvre ce qui survient avant.
 * Aucun des deux ne doit jamais laisser une page blanche.
 */
export function ErreurRoutage() {
  const erreur = useRouteError();

  const message = isRouteErrorResponse(erreur)
    ? `${erreur.status} — ${erreur.statusText}`
    : erreur instanceof Error
      ? erreur.message
      : "Erreur inattendue au chargement de l'application.";

  return (
    <div className="mx-auto max-w-2xl space-y-4 p-8">
      <ErrorState erreur={new Error(message)} />
      <Button variante="secondaire" onClick={() => globalThis.location.assign("/")}>
        Revenir à l'accueil
      </Button>
    </div>
  );
}
