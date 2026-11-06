import { Alert, AlertAction, AlertDescription, Button, ErrorBanner } from "@etic-insa/ui";
import { XIcon } from "lucide-react";
import type { ActionsDocument } from "./actionsDocument";

/** Le retour du dernier geste, à l'endroit où il a été fait (R10) : bandeau fermable. */
export function AnnonceDocument({
  actions,
}: {
  actions: Pick<ActionsDocument, "annonce" | "annoncer">;
}) {
  const { annonce, annoncer } = actions;
  if (!annonce) return null;
  if (annonce.ton === "destructive") {
    return <ErrorBanner erreur={annonce.erreur} titre={annonce.message} />;
  }
  return (
    <Alert variant={annonce.ton}>
      <AlertDescription>
        {annonce.message}
        {annonce.lien && (
          <>
            {" "}
            <a
              href={annonce.lien.href}
              target="_blank"
              rel="noreferrer"
              className="font-medium underline underline-offset-4"
            >
              {annonce.lien.libelle}
            </a>
          </>
        )}
      </AlertDescription>
      <AlertAction>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="Masquer"
          title="Masquer"
          onClick={() => annoncer(null)}
        >
          <XIcon />
        </Button>
      </AlertAction>
    </Alert>
  );
}
