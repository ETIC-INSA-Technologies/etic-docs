import { useTemplatesDrive } from "../../hooks/useTypesDocument";
import { templateAssocie } from "../../lib/typesDocument";
import type { TypeDocument } from "../../types/api";
import { Badge } from "../Badge";

/**
 * Template d'un type, dans la liste — trois états, jamais confondus (ADM-03) :
 *
 *   • aucun template associé : le type existe, mais rien ne s'en génère ;
 *   • template associé et toujours dans le Drive : son nom ;
 *   • template associé mais ABSENT de la liste du Drive : le fichier a été déplacé, mis à la
 *     corbeille ou supprimé. L'écran le signale au lieu de prétendre que rien n'est configuré,
 *     et n'efface rien : l'association reste en base jusqu'à ce qu'un membre en choisisse une
 *     autre.
 *
 * Tant que la liste du Drive n'est pas là — en cours de chargement, ou Google qui ne répond
 * pas —, l'écran dit seulement qu'un template est associé : sans la liste, il ne sait pas s'il
 * existe encore, et il ne l'invente pas.
 */
export function CelluleTemplate({ type }: { type: TypeDocument }) {
  const templates = useTemplatesDrive();

  if (type.template_drive_file_id === null) return <span className="text-muted">aucun</span>;
  const associe = templateAssocie(type, templates.data);
  if (associe) return <span>{associe.nom}</span>;
  // La liste du Drive obtenue sans ce template dedans : le fichier a bien disparu. Tant
  // qu'elle n'est pas là, on ne sait rien — et rien ne serait plus faux que de crier à la
  // disparition.
  if (templates.data !== undefined) {
    return <Badge ton="warn">Introuvable dans le Drive</Badge>;
  }
  return <span className="text-muted">Template associé</span>;
}
