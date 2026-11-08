import {
  FormField,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@etic-insa/ui";
import type { ReactNode } from "react";

export interface OptionChoix<V extends string = string> {
  valeur: V;
  libelle: string;
  desactive?: boolean;
}

/**
 * Liste de choix d'un formulaire : le `Select` de la bibliothèque dans son `FormField`.
 * `valeur` nulle : rien n'est choisi, le `placeholder` s'affiche — aucune option « Choisir… »
 * ne le remplace, elle serait sélectionnable et cochée.
 */
export function ChampChoix<V extends string>({
  libelle,
  valeur,
  options,
  onChange,
  placeholder,
  description,
  erreur,
  obligatoire,
  desactive,
  className,
  vide,
  action,
}: {
  libelle: string;
  valeur: V | null;
  options: readonly OptionChoix<V>[];
  onChange: (valeur: V) => void;
  placeholder?: string;
  description?: ReactNode;
  /** Message d'erreur, ou plusieurs (un par ligne). */
  erreur?: string | string[] | null;
  obligatoire?: boolean;
  desactive?: boolean;
  /** Classes du champ (sa largeur). */
  className?: string;
  /** Affiché à la place des options quand il n'y en a aucune. */
  vide?: ReactNode;
  /** Bouton à droite de la liste : le ↶ d'un champ qui a une valeur par défaut. */
  action?: ReactNode;
}) {
  return (
    <Select
      items={options.map((option) => ({ value: option.valeur, label: option.libelle }))}
      value={valeur}
      disabled={desactive}
      // Le type admet `null` (rien de choisi), mais aucune option ne le porte : un choix de
      // l'utilisateur est toujours une valeur.
      onValueChange={(choisie) => {
        if (choisie !== null) onChange(choisie);
      }}
    >
      <FormField
        libelle={libelle}
        description={description}
        erreur={erreur ?? undefined}
        obligatoire={obligatoire}
        className={className}
        action={action}
      >
        <SelectTrigger className="w-full">
          <SelectValue placeholder={placeholder} />
        </SelectTrigger>
      </FormField>
      <SelectContent vide={vide}>
        {options.map((option) => (
          <SelectItem key={option.valeur} value={option.valeur} disabled={option.desactive}>
            {option.libelle}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
