import { NOUVEL_ONGLET, StatusBadge, type StatusTon } from "@etic-insa/ui";
import { ValeurAbsente } from "../ValeurAbsente";
import { useTemplatesDrive } from "../../hooks/useTypesDocument";
import {
  etatTemplate,
  templateAssocie,
  templateOuvrable,
  type EtatTemplate,
} from "../../lib/typesDocument";
import { TYPES_CONTRAT } from "../../lib/libelles";
import type { TemplateDrive, TypeDocument } from "../../types/api";

const AFFICHAGE: Record<EtatTemplate, { ton: StatusTon; libelle: string } | null> = {
  non_generable: null,
  aucun: { ton: "neutral", libelle: "Aucun" },
  par_contrat: { ton: "neutral", libelle: "Selon le contrat" },
  valide: { ton: "success", libelle: "Rattaché" },
  introuvable: { ton: "warning", libelle: "Introuvable" },
  // Associé, mais sans la liste du Drive : ni « rattaché » ni « introuvable », qu'on ignore.
  inconnu: { ton: "neutral", libelle: "Associé" },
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
 *
 * Un template unique, rattaché, s'ouvre d'un clic sur le badge (`templateOuvrable`).
 */
export function CelluleTemplate({ type }: { type: TypeDocument }) {
  const templates = useTemplatesDrive();
  const etat = etatTemplate(type, templates.data);
  const affichage = AFFICHAGE[etat];
  if (affichage === null) return <ValeurAbsente />;
  const badge = (
    <StatusBadge ton={affichage.ton} title={infobulle(type, templates.data)}>
      {affichage.libelle}
    </StatusBadge>
  );
  const ouvrable = templateOuvrable(type, templates.data);
  if (!ouvrable) return badge;
  return (
    <a
      href={ouvrable.lien_drive}
      {...NOUVEL_ONGLET}
      className="rounded-md focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
    >
      {badge}
      <span className="sr-only">, ouvrir le template {ouvrable.nom} dans le Drive</span>
    </a>
  );
}
