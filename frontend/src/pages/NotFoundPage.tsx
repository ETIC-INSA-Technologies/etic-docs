import { ButtonLink, MessageScreen, useDocumentTitle } from "@etic-insa/ui";
import { ArrowLeftIcon, SearchXIcon } from "lucide-react";

/** Adresse inconnue : écran à part entière, hors de la coquille. */
export function NotFoundPage() {
  useDocumentTitle("Page introuvable | ETIC Docs");

  return (
    <MessageScreen
      icone={SearchXIcon}
      titre="Page introuvable"
      description="Le lien est peut-être incomplet, ou la page a été déplacée."
      actions={
        <ButtonLink href="/" variant="outline">
          <ArrowLeftIcon data-icon="inline-start" />
          Retour à l'accueil
        </ButtonLink>
      }
    />
  );
}
