import { ExternalLink } from "@etic-insa/ui";
import { useDossierTemplates } from "../../hooks/useTypesDocument";

/**
 * Le dossier Templates du Drive, pour y déposer ou retoucher un template. Sans Google, rien :
 * l'écran qui le porte reste utilisable, il n'a simplement pas de raccourci.
 */
export function LienDossierTemplates() {
  const dossier = useDossierTemplates();
  if (!dossier.data?.lien_drive) return null;
  return (
    <ExternalLink variant="ghost" href={dossier.data.lien_drive}>
      Dossier des templates
    </ExternalLink>
  );
}
