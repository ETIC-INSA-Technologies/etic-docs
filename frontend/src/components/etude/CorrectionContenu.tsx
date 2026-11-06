import { SectionCard } from "@etic-insa/ui";
import { useState } from "react";
import { useCorrigerContenu } from "../../hooks/useActionsEtude";
import type { ContenuCorrigeable } from "../../types/api";
import { EditeurCorrections } from "../corrections/EditeurCorrections";
import { IntervenantsAjoutes } from "../corrections/IntervenantsAjoutes";
import { useSaisieFiche } from "./GardeFiche";

type Corrections = NonNullable<ContenuCorrigeable["corrections"]>;

/**
 * GEN-17 hors génération — « Corriger » de l'Aperçu : l'éditeur de la fenêtre de génération,
 * pré-rempli du JSON en vigueur, pour une étude qui a des phases. Phases à leur place, livrables
 * et éléments client ajoutés, retirés, réordonnés ; rien à générer ni à relancer. Mêmes règles
 * que la fenêtre : la correction s'enregistre, et ce qu'elle rend incohérent est annoncé puis
 * listé dans « À traiter » (MET-17).
 *
 * Une répartition qui omet un intervenant ajouté dans HubSpot depuis l'ouverture est refusée
 * sans rien écrire : les listes relues (invalidées avec le JSON) l'ajoutent à chaque phase, et
 * une ligne dit d'y saisir sa part.
 */
export function CorrectionContenu({
  etudeId,
  corrections,
  intervenantsOuverture,
  onFermer,
  onEnregistree,
}: {
  etudeId: string;
  corrections: Corrections;
  /** Les intervenants servis à l'ouverture : ceux qu'une relecture ajoute sont signalés. */
  intervenantsOuverture: readonly string[];
  onFermer: () => void;
  /** Correction écrite ; `incoherences` : le nombre d'incohérences qu'elle a créées. */
  onEnregistree: (incoherences: number) => void;
}) {
  const correction = useCorrigerContenu(etudeId);
  // Une correction modifiée retient la fermeture de l'onglet du navigateur et le départ de la
  // fiche (`GardeFiche`) ; changer d'onglet de la fiche la garde (l'Aperçu reste monté).
  const [modifiee, setModifiee] = useState(false);
  useSaisieFiche("correction", modifiee);

  return (
    <SectionCard titre="Corriger phases, livrables et éléments client">
      <div className="flex flex-col gap-4">
        <IntervenantsAjoutes
          intervenants={corrections.intervenants}
          ouverture={intervenantsOuverture}
        />
        <EditeurCorrections
          phases={corrections.phases}
          livrables={corrections.livrables}
          elementsClient={corrections.elements_client}
          optionsPhases={[]}
          intervenants={corrections.intervenants}
          repartitionStricte={false}
          avertissement="Enregistrer modifie le JSON d'étude."
          libelleEnregistrer="Enregistrer la correction"
          occupe={correction.isPending}
          erreur={correction.error}
          onModification={setModifiee}
          onAnnuler={onFermer}
          onEnregistrer={(corps) =>
            correction.mutate(
              { ...corps, confirmation: true },
              { onSuccess: (resultat) => onEnregistree(resultat.incoherences_creees.length) },
            )
          }
        />
      </div>
    </SectionCard>
  );
}
