import { type ReactNode, useId } from "react";
import {
  Button,
  Field,
  FieldLabel,
  FieldLegend,
  FieldSet,
  FormField,
  Input,
  RadioGroup,
  RadioGroupItem,
  TooltipButton,
} from "@etic-insa/ui";
import { PlusIcon, XIcon } from "lucide-react";
import {
  LONGUEUR_MAX_OBJECTIF,
  OBJECTIFS_CC_MAXIMUM,
  type ObjectifSaisi,
  TYPES_CLIENT,
} from "../lib/conventionCadre";
import type { TypeClient } from "../types/api";

/**
 * Les objectifs d'une convention cadre, un champ par objectif — fenêtre de génération (GEN-20)
 * comme correction de l'aperçu de son analyse (§5.6). Chacun est une puce du document et tient
 * sur une ligne : un champ texte n'en admet pas d'autre, un retour à la ligne collé y est retiré.
 * « Ajouter un objectif » et « Retirer » en règlent le nombre, de `minimum` à quinze.
 * `actions` : ce qui suit « Ajouter un objectif » sur sa ligne (l'enregistrement, par exemple).
 */
export function ChampsObjectifs({
  objectifs,
  onChange,
  minimum = 0,
  desactive = false,
  actions,
}: {
  objectifs: readonly ObjectifSaisi[];
  onChange: (objectifs: ObjectifSaisi[]) => void;
  minimum?: number;
  desactive?: boolean;
  actions?: ReactNode;
}) {
  function ajouter() {
    // L'identifiant d'une ligne ajoutée suit le plus grand en place : calculé au clic, il reste
    // unique même après des retraits.
    const id = Math.max(-1, ...objectifs.map((objectif) => objectif.id)) + 1;
    onChange([...objectifs, { id, texte: "" }]);
  }

  return (
    <>
      {objectifs.length > 0 && (
        <ol className="flex flex-col gap-2">
          {objectifs.map((objectif, rang) => (
            <li key={objectif.id} className="flex items-end gap-2">
              <FormField libelle={`Objectif ${rang + 1}`} className="min-w-0 flex-1">
                <Input
                  required
                  maxLength={LONGUEUR_MAX_OBJECTIF}
                  value={objectif.texte}
                  disabled={desactive}
                  onChange={(e) =>
                    onChange(
                      objectifs.map((o) =>
                        o.id === objectif.id ? { ...o, texte: e.target.value } : o,
                      ),
                    )
                  }
                />
              </FormField>
              {objectifs.length > minimum && (
                <TooltipButton
                  variant="ghost"
                  size="icon"
                  destructif
                  infobulle={`Retirer l'objectif ${rang + 1}`}
                  disabled={desactive}
                  onClick={() => onChange(objectifs.filter((o) => o.id !== objectif.id))}
                >
                  <XIcon />
                </TooltipButton>
              )}
            </li>
          ))}
        </ol>
      )}
      {(objectifs.length < OBJECTIFS_CC_MAXIMUM || actions) && (
        <div className="flex flex-wrap items-center gap-2">
          {objectifs.length < OBJECTIFS_CC_MAXIMUM && (
            <Button size="sm" variant="ghost" disabled={desactive} onClick={ajouter}>
              <PlusIcon data-icon="inline-start" />
              Ajouter un objectif
            </Button>
          )}
          {actions}
        </div>
      )}
    </>
  );
}

/** Valeur du bouton « Non précisé » : un groupe de boutons radio ne porte que des chaînes non
 *  vides. */
const NON_PRECISE = "non_precise";

/**
 * GEN-14 — le client est-il un particulier ou une entreprise ? Un bouton radio par type, et
 * `nonPrecise` en ajoute un pour ne rien dire (`null`) : la correction de l'aperçu d'une CC,
 * dont l'application garde alors le type de l'étude (§5.6). Fenêtre de génération comme
 * correction de l'aperçu.
 */
export function ChoixTypeClient({
  valeur,
  onChange,
  nonPrecise = false,
  desactive = false,
}: {
  valeur: TypeClient | null;
  onChange: (valeur: TypeClient | null) => void;
  nonPrecise?: boolean;
  desactive?: boolean;
}) {
  const prefixe = useId();
  const choix: readonly { valeur: string; libelle: string }[] = nonPrecise
    ? [...TYPES_CLIENT, { valeur: NON_PRECISE, libelle: "Non précisé" }]
    : TYPES_CLIENT;

  return (
    <FieldSet>
      <FieldLegend variant="label">Type de client</FieldLegend>
      <RadioGroup
        value={valeur ?? NON_PRECISE}
        onValueChange={(choisie) =>
          onChange(choisie === NON_PRECISE ? null : (choisie as TypeClient))
        }
        disabled={desactive}
        className="flex flex-wrap gap-4"
      >
        {choix.map((option) => (
          <Field key={option.valeur} orientation="horizontal" className="w-auto">
            <RadioGroupItem value={option.valeur} id={`${prefixe}-${option.valeur}`} />
            <FieldLabel htmlFor={`${prefixe}-${option.valeur}`} className="font-normal">
              {option.libelle}
            </FieldLabel>
          </Field>
        ))}
      </RadioGroup>
    </FieldSet>
  );
}
