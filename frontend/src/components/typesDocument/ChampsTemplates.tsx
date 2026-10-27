import { useTemplatesDrive } from "../../hooks/useTypesDocument";
import { TYPES_CONTRAT, libelleTypeContrat } from "../../lib/libelles";
import type { TypeContrat } from "../../types/api";
import { ErrorState } from "../ErrorState";
import { ChampTemplate } from "./ChampTemplate";

/** Ce que couvre chaque contrat : la convention cadre n'est pas une étude, c'est la
 *  transaction qui encadre les bons de commande. */
const PORTEE_CONTRAT: Record<TypeContrat, string> = {
  CE: "Étude sous convention d'étude.",
  CC: "Transaction de la convention cadre elle-même, pas ses bons de commande.",
  BC: "Bon de commande passé sous une convention cadre.",
};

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
  remplaceParContrat,
  onParContrat,
  onTemplate,
  onTemplateContrat,
}: {
  parContrat: boolean;
  template: string;
  templates: Record<TypeContrat, string>;
  erreur: string | null;
  erreursContrat: Record<TypeContrat, string | null>;
  /** Le type est enregistré par contrat, et la saisie revient à un template pour tous. */
  remplaceParContrat: boolean;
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
              indice={PORTEE_CONTRAT[contrat]}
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
          indice={
            remplaceParContrat
              ? "Enregistrer remplace les templates choisis contrat par contrat : celui-ci " +
                "servira pour tous les contrats."
              : "Utilisé quel que soit le type de contrat : convention d'étude, convention " +
                "cadre ou bon de commande."
          }
          valeur={template}
          erreur={erreur}
          onChanger={onTemplate}
        />
      )}
    </fieldset>
  );
}
