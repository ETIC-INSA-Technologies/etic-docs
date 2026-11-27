import { useId, type ReactNode } from "react";
import {
  CheckboxList,
  Field,
  FieldContent,
  FieldDescription,
  FieldLabel,
  FieldTitle,
  FormField,
  RadioGroup,
  RadioGroupItem,
  StatusBadge,
} from "@etic-insa/ui";
import type { RoleAvenants } from "../../lib/typesDocument";
import type { TypeDocument } from "../../types/api";

const ROLES: { valeur: RoleAvenants; libelle: string; detail?: string }[] = [
  { valeur: "recoit", libelle: "Reçoit des avenants", detail: "D'autres types le complètent" },
  { valeur: "avenant", libelle: "Est un avenant", detail: "Il complète un document signé" },
  { valeur: "aucun", libelle: "Aucun" },
];

/** Place d'un type parmi les avenants : trois choix exclusifs, en cartes cliquables (création
 *  et page du type). */
export function ChoixRoleAvenants({
  valeur,
  onChanger,
}: {
  valeur: RoleAvenants;
  onChanger: (valeur: RoleAvenants) => void;
}) {
  const prefixe = useId();
  return (
    <RadioGroup
      aria-label="Place parmi les avenants"
      value={valeur}
      onValueChange={(role) => onChanger(role as RoleAvenants)}
      className="grid max-w-3xl gap-2 sm:grid-cols-3"
    >
      {ROLES.map((role) => (
        <FieldLabel key={role.valeur} htmlFor={`${prefixe}-${role.valeur}`}>
          <Field orientation="horizontal">
            <RadioGroupItem value={role.valeur} id={`${prefixe}-${role.valeur}`} />
            <FieldContent>
              <FieldTitle>{role.libelle}</FieldTitle>
              {role.detail && <FieldDescription>{role.detail}</FieldDescription>}
            </FieldContent>
          </Field>
        </FieldLabel>
      ))}
    </RadioGroup>
  );
}

/**
 * Les types liés à un type par ses avenants, cochés parmi ceux proposés : le code, puis le
 * libellé, qui passe à la ligne plutôt que de déborder sur un téléphone ; un type archivé reste
 * cochable (un lien peut le viser), et le dit d'un badge sur la même ligne — une ligne de plus
 * creuserait la grille.
 */
export function ChampTypesLies({
  libelle,
  obligatoire,
  erreur,
  proposes,
  ids,
  onChanger,
  vide,
}: {
  libelle: string;
  obligatoire?: boolean;
  erreur?: string | null;
  proposes: readonly TypeDocument[];
  ids: readonly number[];
  onChanger: (ids: number[]) => void;
  vide: ReactNode;
}) {
  return (
    <FormField libelle={libelle} obligatoire={obligatoire} erreur={erreur ?? undefined}>
      <CheckboxList
        className="max-w-3xl grid-cols-1 sm:grid-cols-2"
        options={proposes.map((type) => ({
          valeur: String(type.id),
          libelle: (
            <span className="flex min-w-0 items-baseline gap-2">
              <span className="w-12 shrink-0 font-mono text-xs font-medium">
                {type.code_affiche}
              </span>
              <span className="min-w-0 break-words">{type.libelle}</span>
              {type.archive && <StatusBadge ton="neutral">Archivé</StatusBadge>}
            </span>
          ),
        }))}
        valeurs={ids.map(String)}
        onValeursChange={(valeurs) => onChanger(valeurs.map(Number))}
        vide={vide}
      />
    </FormField>
  );
}
