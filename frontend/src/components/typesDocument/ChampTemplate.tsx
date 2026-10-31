import { useTemplatesDrive } from "../../hooks/useTypesDocument";
import { grouperTemplates } from "../../lib/typesDocument";
import { Field, Select } from "../Field";
import { LienExterne } from "../LienExterne";

/**
 * Template Drive d'un type : CHOISI dans la liste des Google Docs et Google Slides du dossier
 * Templates, jamais saisi — un identifiant tapé à la main ne se vérifierait qu'à
 * l'enregistrement, ou pire, à la première génération. Drive injoignable : c'est
 * `ChampsTemplates` qui le dit, une fois pour tous ses sélecteurs.
 *
 * Un template associé qui n'est plus dans la liste reste sélectionné et signalé : le faire
 * disparaître du menu l'effacerait au premier enregistrement, en silence.
 */
export function ChampTemplate({
  valeur,
  onChanger,
  erreur,
  libelle,
  libelleVide,
}: {
  valeur: string;
  onChanger: (valeur: string) => void;
  erreur?: string | null;
  /** « Template pour tous les contrats », ou un contrat : « Bon de commande (BC) ». */
  libelle: string;
  /** Option « pas de template » : dit ce que ce choix donne. */
  libelleVide: string;
}) {
  const templates = useTemplatesDrive();
  const liste = templates.data;
  const choisi = valeur === "" ? undefined : liste?.find((t) => t.drive_file_id === valeur);
  const disparu = valeur !== "" && liste !== undefined && choisi === undefined;

  return (
    <div className="grid gap-1">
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
            <option value="">{libelleVide}</option>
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
      {/* Le template choisi, à relire ou retoucher dans le Drive avant d'enregistrer. */}
      {choisi && (
        <LienExterne href={choisi.lien_drive} className="justify-self-start text-sm">
          Ouvrir le template
          {/* Plusieurs liens par contrat : chacun dit lequel il ouvre. */}
          <span className="sr-only">, {libelle}</span>
        </LienExterne>
      )}
    </div>
  );
}
