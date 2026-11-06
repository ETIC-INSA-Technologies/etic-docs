import { ButtonLink, DetailTechnique, MessageScreen } from "@etic-insa/ui";
import { ArrowLeftIcon, TriangleAlertIcon } from "lucide-react";
import { isRouteErrorResponse, useRouteError } from "react-router-dom";
import { messageDe } from "../lib/erreurs";

/** La cause, telle que le routeur l'a reçue : à lire par qui dépanne, pas à afficher en titre. */
function causeTechnique(erreur: unknown): string | null {
  if (isRouteErrorResponse(erreur)) {
    const donnees = typeof erreur.data === "string" ? erreur.data : null;
    return [`${erreur.status} ${erreur.statusText}`.trim(), donnees].filter(Boolean).join("\n");
  }
  if (erreur instanceof Error && !erreur.message) return erreur.name;
  return messageDe(erreur);
}

/**
 * Dernier filet : erreur remontée AU NIVEAU DU ROUTEUR (échec d'un chargement de module, rendu
 * de la coquille ou des fournisseurs…). L'`ErrorBoundary` de la coquille couvre les plantages
 * DANS une page ; celui-ci couvre ce qui survient autour. Aucun des deux ne doit jamais laisser
 * une page blanche. Rendu à la place de `Root`, donc sans ses fournisseurs : le retour à
 * l'accueil est un vrai lien, qui recharge l'application. La cause technique reste lisible,
 * repliée, pour qui dépanne : sous le lien, sur une ligne à elle.
 */
export function ErreurRoutage() {
  const cause = causeTechnique(useRouteError());
  return (
    <MessageScreen
      icone={TriangleAlertIcon}
      titre="L'application n'a pas pu s'afficher"
      description="Revenez à l'accueil. Si l'erreur persiste, prévenez l'équipe technique."
      actions={
        <>
          <ButtonLink href="/" lien="a" variant="outline">
            <ArrowLeftIcon data-icon="inline-start" />
            Retour à l'accueil
          </ButtonLink>
          {cause && (
            <div className="basis-full [&_pre]:text-left">
              <DetailTechnique libelle="Détails techniques" detail={cause} />
            </div>
          )}
        </>
      }
    />
  );
}
