import type { ReactNode } from "react";
import { useRechercheUrl } from "../hooks/useRechercheUrl";
import { Button } from "./Button";
import { Field, Input } from "./Field";

/** Ce que la recherche lit et écrit de la liste (`useParametresListe`). */
interface ListeRecherchable {
  params: URLSearchParams;
  definirFiltre: (cle: string, valeur: string) => void;
  reinitialiserFiltres: () => void;
}

/**
 * Filtres d'une liste : la recherche libre (`?recherche=`, recopiée après une pause de
 * frappe), puis les autres filtres de la page (`children`), puis « Réinitialiser » tant
 * qu'un filtre est actif.
 *
 * Réunis parce que la réinitialisation doit aussi vider la saisie en cours : une frappe
 * pas encore recopiée dans l'URL y serait sinon écrite après coup.
 */
export function ChampRecherche({
  liste,
  placeholder,
  largeur = "w-60",
  filtresActifs,
  children,
}: {
  liste: ListeRecherchable;
  placeholder: string;
  /** Classe de largeur du champ. */
  largeur?: string;
  /** Affiche « Réinitialiser ». */
  filtresActifs: boolean;
  children?: ReactNode;
}) {
  const [recherche, setRecherche] = useRechercheUrl(liste.params.get("recherche") ?? "", (valeur) =>
    liste.definirFiltre("recherche", valeur),
  );

  function reinitialiser() {
    setRecherche("");
    liste.reinitialiserFiltres();
  }

  return (
    <>
      <div className={largeur}>
        <Field libelle="Rechercher" invisible>
          {(id) => (
            <Input
              id={id}
              type="search"
              value={recherche}
              placeholder={placeholder}
              autoComplete="off"
              onChange={(e) => setRecherche(e.target.value)}
            />
          )}
        </Field>
      </div>
      {children}
      {filtresActifs && (
        <Button variante="discret" taille="sm" onClick={reinitialiser}>
          Réinitialiser
        </Button>
      )}
    </>
  );
}
