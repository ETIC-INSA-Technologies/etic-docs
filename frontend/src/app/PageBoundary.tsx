import { Component, type ErrorInfo, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { Button } from "../components/Button";
import { ErrorState } from "../components/ErrorState";

interface Props {
  children: ReactNode;
  onReinitialiser: () => void;
}

interface State {
  erreur: unknown;
}

class Boundary extends Component<Props, State> {
  override state: State = { erreur: null };

  static getDerivedStateFromError(erreur: unknown): State {
    return { erreur };
  }

  override componentDidCatch(erreur: unknown, info: ErrorInfo) {
    // Pas de télémétrie au Lot 1 : la console reste la trace exploitable en
    // développement, et l'utilisateur voit un écran lisible plutôt qu'un blanc.
    console.error("[PageBoundary] rendu de page interrompu", erreur, info.componentStack);
  }

  override render() {
    if (this.state.erreur !== null) {
      return (
        <div className="space-y-4">
          <ErrorState
            erreur={this.state.erreur}
            onReessayer={() => {
              this.setState({ erreur: null });
              this.props.onReinitialiser();
            }}
          />
          <Button variante="secondaire" onClick={() => globalThis.location.reload()}>
            Recharger l'application
          </Button>
        </div>
      );
    }
    return this.props.children;
  }
}

/**
 * Frontière d'erreur de PAGE (ARCHITECTURE.md §8).
 *
 * Point clé : la `key` vaut le chemin courant, donc React REMONTE la frontière
 * à chaque changement de route. Sans cela, une page qui plante laisserait
 * l'erreur affichée pour toutes les suivantes — l'utilisateur serait coincé.
 * Ici, la navigation (barre latérale, retour arrière) continue de fonctionner :
 * une page qui plante n'emporte pas l'application.
 */
export function PageBoundary({ children }: { children: ReactNode }) {
  const location = useLocation();
  return (
    <Boundary
      key={location.pathname}
      onReinitialiser={() => {
        /* le remontage suffit : l'état local de la page est reconstruit */
      }}
    >
      {children}
    </Boundary>
  );
}
