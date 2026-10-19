import { useTemplatesDrive } from "../../hooks/useTypesDocument";
import { grouperTemplates } from "../../lib/typesDocument";
import { ErrorState } from "../ErrorState";
import { Field, Select } from "../Field";

/**
 * Template Drive d'un type : CHOISI dans la liste des Google Docs et Google Slides du dossier
 * Templates, jamais saisi — un identifiant tapé à la main ne se vérifierait qu'à
 * l'enregistrement, ou pire, à la première génération.
 *
 * Drive injoignable : l'écran le dit, garde l'association en place et laisse le reste du
 * formulaire s'enregistrer. Un template associé qui n'est plus dans la liste reste sélectionné
 * et signalé : le faire disparaître du menu l'effacerait au premier enregistrement, en silence.
 */
export function ChampTemplate({
  valeur,
  onChanger,
  erreur,
  libelle = "Template",
}: {
  valeur: string;
  onChanger: (valeur: string) => void;
  erreur?: string | null;
  /** « Template », ou celui d'un type de contrat : « Template pour une étude sous BC ». */
  libelle?: string;
}) {
  const templates = useTemplatesDrive();
  const liste = templates.data;
  const disparu =
    valeur !== "" && liste !== undefined && !liste.some((t) => t.drive_file_id === valeur);

  if (templates.error) {
    return (
      <div>
        <p className="mb-1 text-xs font-medium text-muted">{libelle}</p>
        <ErrorState
          erreur={templates.error}
          compact
          onReessayer={() => void templates.refetch()}
        />
      </div>
    );
  }

  return (
    <Field
      libelle={libelle}
      erreur={erreur}
      indice={
        disparu
          ? "Ce template n'est plus dans le dossier Templates du Drive : choisissez-en un autre."
          : liste?.length === 0
            ? "Aucun template n'a été déposé dans le dossier Templates du Drive."
            : undefined
      }
    >
      {(id) => (
        <Select
          id={id}
          value={valeur}
          disabled={templates.isPending}
          aria-invalid={disparu || undefined}
          onChange={(e) => onChanger(e.target.value)}
        >
          <option value="">Aucun template</option>
          {grouperTemplates(liste ?? []).map((groupe) => (
            <optgroup key={groupe.cle} label={groupe.libelle}>
              {groupe.elements.map((template) => (
                <option key={template.drive_file_id} value={template.drive_file_id}>
                  {template.nom}
                </option>
              ))}
            </optgroup>
          ))}
          {/* Le template associé garde son option tant que la liste n'est pas là. */}
          {templates.isPending && valeur !== "" && (
            <option value={valeur}>Template associé…</option>
          )}
          {disparu && <option value={valeur}>Template introuvable</option>}
        </Select>
      )}
    </Field>
  );
}
