import { useTemplatesDrive } from "../../hooks/useTypesDocument";
import { etatTemplate, templateAssocie, type EtatTemplate } from "../../lib/typesDocument";
import { TYPES_CONTRAT } from "../../lib/libelles";
import type { TemplateDrive, TypeDocument } from "../../types/api";
import { Badge, type TonBadge } from "../Badge";

const AFFICHAGE: Record<EtatTemplate, { ton: TonBadge; libelle: string } | null> = {
  non_generable: null,
  aucun: { ton: "neutre", libelle: "Aucun" },
  par_contrat: { ton: "neutre", libelle: "Selon le contrat" },
  valide: { ton: "ok", libelle: "Rattaché" },
  introuvable: { ton: "warn", libelle: "Introuvable" },
  // Associé, mais sans la liste du Drive : ni « rattaché » ni « introuvable », qu'on ignore.
  inconnu: { ton: "neutre", libelle: "Associé" },
};

/** Infobulle : le template du type, puis celui de chaque contrat qui a le sien (« CE : nom »). */
function infobulle(type: TypeDocument, templates: readonly TemplateDrive[] | undefined) {
  const propre = templateAssocie(type, templates)?.nom;
  const parContrat = TYPES_CONTRAT.flatMap((contrat) => {
    const fichier = type.templates_contrat[contrat];
    const nom = fichier ? templates?.find((t) => t.drive_file_id === fichier)?.nom : undefined;
    return nom ? [`${contrat} : ${nom}`] : [];
  });
  if (parContrat.length === 0) return propre;
  return (propre ? [propre, ...parContrat] : parContrat).join(" · ");
}

/**
 * Template d'un type, en un badge plutôt qu'en nom de fichier : la liste dit seulement s'il y
 * en a un et s'il est toujours dans le Drive. Le nom complet passe en infobulle ; la page du
 * type le montre en entier. Une facture, qui ne se génère pas, n'affiche rien.
 */
export function CelluleTemplate({ type }: { type: TypeDocument }) {
  const templates = useTemplatesDrive();
  const etat = etatTemplate(type, templates.data);
  const affichage = AFFICHAGE[etat];
  if (affichage === null) return <span className="text-muted">—</span>;
  return (
    <Badge ton={affichage.ton} title={infobulle(type, templates.data)}>
      {affichage.libelle}
    </Badge>
  );
}
