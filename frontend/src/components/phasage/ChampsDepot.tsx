import { FileDropZone, FormField, SelectedFile } from "@etic-insa/ui";
import { ACCEPTER_PHASAGE, TAILLE_MAX_PHASAGE_OCTETS } from "../../api/phasage";
import type { FichierPhasage } from "../../hooks/useFichierPhasage";
import type { NatureSource } from "../../types/api";
import { ChampContexte } from "./ChampContexte";
import { ChampNature } from "./ChampNature";

/**
 * Les champs du dépôt d'un PDF, depuis la fiche d'une étude comme par le lien signé : sa
 * nature, parmi celles que l'étude admet, le fichier (format et taille refusés par la zone,
 * dès le choix) et le contexte de l'étude. `erreurFichier` : un refus à dire sous le fichier.
 */
export function ChampsDepot({
  pdf,
  natures,
  exemple,
  desactive,
  erreurFichier,
}: {
  pdf: FichierPhasage;
  natures: readonly NatureSource[];
  /** L'exemple du champ de contexte, selon le parcours d'analyse de l'étude. */
  exemple: string;
  desactive: boolean;
  erreurFichier?: string;
}) {
  return (
    <>
      <ChampNature
        valeur={pdf.nature}
        onChange={pdf.setNature}
        desactive={desactive}
        admises={natures}
      />
      <FormField libelle="Document" erreur={erreurFichier}>
        {pdf.fichier ? (
          <SelectedFile
            fichier={pdf.fichier}
            desactive={desactive}
            onChanger={() => pdf.choisir(null)}
          />
        ) : (
          <FileDropZone
            accepter={ACCEPTER_PHASAGE}
            tailleMax={TAILLE_MAX_PHASAGE_OCTETS}
            disabled={desactive}
            onChoisir={(fichiers) => pdf.choisir(fichiers[0] ?? null)}
          />
        )}
      </FormField>
      <ChampContexte
        libelle="Contexte de l'étude (facultatif)"
        valeur={pdf.contexte}
        onChange={pdf.setContexte}
        exemple={exemple}
        desactive={desactive}
      />
    </>
  );
}
