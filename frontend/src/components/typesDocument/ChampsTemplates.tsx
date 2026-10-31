import { useTemplatesDrive } from "../../hooks/useTypesDocument";
import { TYPES_CONTRAT, libelleTypeContrat } from "../../lib/libelles";
import type { TypeContrat } from "../../types/api";
import { ErrorState } from "../ErrorState";
import { ChampTemplate } from "./ChampTemplate";
import { LienDossierTemplates } from "./LienDossierTemplates";

/**
 * Template d'un type : un seul pour tous les contrats, ou un par type de contrat de la
 * transaction (CE, CC, BC) — une case bascule de l'un à l'autre, et l'écran ne montre que les
 * sélecteurs du choix retenu. Chaque sélecteur dit ce que donne son choix : un contrat sans
 * template est un contrat où le type n'est pas proposé à la génération.
 */
export function ChampsTemplates({
  parContrat,
  template,
  templates,
  erreur,
  erreursContrat,
  onParContrat,
  onTemplate,
  onTemplateContrat,
}: {
  parContrat: boolean;
  template: string;
  templates: Record<TypeContrat, string>;
  erreur: string | null;
  erreursContrat: Record<TypeContrat, string | null>;
  onParContrat: (parContrat: boolean) => void;
  onTemplate: (template: string) => void;
  onTemplateContrat: (contrat: TypeContrat, template: string) => void;
}) {
  const liste = useTemplatesDrive();
  return (
    <fieldset className="grid gap-3 rounded-md border border-line p-3">
      <legend className="px-1 text-xs font-medium text-muted">Template</legend>
      <label className="flex items-center gap-2 text-sm text-ink">
        <input
          type="checkbox"
          checked={parContrat}
          // Sans la liste, basculer changerait des templates que l'écran ne montre pas.
          disabled={Boolean(liste.error)}
          onChange={(e) => onParContrat(e.target.checked)}
        />
        Le template dépend du type de contrat
      </label>

      {liste.error ? (
        // Un seul encart pour le bloc, plutôt qu'un par sélecteur.
        <ErrorState erreur={liste.error} compact onReessayer={() => void liste.refetch()} />
      ) : parContrat ? (
        <div className="grid gap-3">
          {TYPES_CONTRAT.map((contrat) => (
            <ChampTemplate
              key={contrat}
              libelle={`${libelleTypeContrat(contrat)} (${contrat})`}
              libelleVide="Aucun — type non proposé pour ce contrat"
              valeur={templates[contrat]}
              erreur={erreursContrat[contrat]}
              onChanger={(valeur) => onTemplateContrat(contrat, valeur)}
            />
          ))}
        </div>
      ) : (
        <ChampTemplate
          libelle="Template pour tous les contrats"
          libelleVide="Aucun — type non proposé à la génération"
          valeur={template}
          erreur={erreur}
          onChanger={onTemplate}
        />
      )}

      {/* Pour déposer un template qui manque à la liste. */}
      <LienDossierTemplates className="justify-self-start text-sm" />
    </fieldset>
  );
}
