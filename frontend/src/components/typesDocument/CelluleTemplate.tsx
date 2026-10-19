import { useTemplatesDrive } from "../../hooks/useTypesDocument";
import { etatTemplate, templateAssocie, type EtatTemplate } from "../../lib/typesDocument";
import type { TypeDocument } from "../../types/api";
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
    <Badge ton={affichage.ton} title={templateAssocie(type, templates.data)?.nom}>
      {affichage.libelle}
    </Badge>
  );
}
