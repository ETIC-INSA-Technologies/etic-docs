import { Link } from "react-router-dom";
import { EmptyState } from "../components/EmptyState";

export function NotFoundPage() {
  return (
    <EmptyState
      titre="Page introuvable"
      description="L'adresse demandée ne correspond à aucun écran d'ETIC Docs."
      action={<Link to="/documents">Retour à l'explorateur de documents</Link>}
    />
  );
}
