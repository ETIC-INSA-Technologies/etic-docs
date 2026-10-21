import { estTypeAvenant, estTypeIntervenant } from "../lib/typesDocument";
import type { TypeDocument } from "../types/api";
import { Field, Select } from "./Field";

/**
 * Choix du type d'un document à produire (import, génération).
 *
 * L'indice dit POURQUOI le champ « Intervenant » vient d'apparaître : c'est la famille du
 * type, et elle seule, qui décide qu'un document désigne un intervenant (MET-16).
 */
export function ChampTypeDocument({
  types,
  valeur,
  onChoisir,
}: {
  types: readonly TypeDocument[];
  valeur: string;
  onChoisir: (typeId: string) => void;
}) {
  const typeChoisi = types.find((type) => String(type.id) === valeur);
  return (
    <Field
      libelle="Type de document"
      indice={
        // Un avenant reprend l'intervenant de son document d'origine : rien à choisir.
        typeChoisi && estTypeIntervenant(typeChoisi) && !estTypeAvenant(typeChoisi)
          ? `Famille « ${typeChoisi.famille_libelle} » : ce document est celui d'un intervenant de l'étude, à choisir ci-dessous.`
          : undefined
      }
    >
      {(id) => (
        <Select id={id} value={valeur} onChange={(e) => onChoisir(e.target.value)}>
          <option value="">Choisir un type…</option>
          {types.map((type) => (
            <option key={type.id} value={String(type.id)}>
              {type.code_affiche} — {type.libelle}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
}
