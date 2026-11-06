import { useDossierTemplates } from "../../hooks/useTypesDocument";
import { LienExterne } from "../LienExterne";

/**
 * Le dossier Templates du Drive, pour y déposer ou retoucher un template. Sans Google, rien :
 * l'écran qui le porte reste utilisable, il n'a simplement pas de raccourci.
 */
export function LienDossierTemplates() {
  const dossier = useDossierTemplates();
  if (!dossier.data?.lien_drive) return null;
  return (
    <LienExterne variant="ghost" href={dossier.data.lien_drive}>
      Dossier des templates
    </LienExterne>
  );
}
