import { SectionCard } from "@etic-insa/ui";
import { useState } from "react";
import { useCorrigerContenu } from "../../hooks/useActionsEtude";
import type { CibleCorrection } from "../../lib/corrections";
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
 * Le bouton d'une incohérence dans « À traiter » (« Rattacher aux phases », « Corriger la
 * répartition des JEH ») l'ouvre sur les seuls éléments en cause (`cible`), les phases à
 * reprendre signalées (`phasesAReprendre`). Comme la correction d'une analyse, une cible n'envoie que sa liste : les autres,
 * que l'éditeur ne montre pas, ne sont ni réécrites ni contrôlées — des phases renvoyées
 * seraient écrites dans HubSpot (MET-19), et refusées pour une phase à 0 JEH.
 *
 * Une répartition qui omet un intervenant ajouté dans HubSpot depuis l'ouverture est refusée
 * sans rien écrire : les listes relues (invalidées avec le JSON) l'ajoutent à chaque phase, et
 * une ligne dit d'y saisir sa part.
 */
export function CorrectionContenu({
  etudeId,
  corrections,
  intervenantsOuverture,
  cible,
  phasesAReprendre,
  objectifHubspot,
  onFermer,
  onEnregistree,
}: {
  etudeId: string;
  corrections: Corrections;
  /** Les intervenants servis à l'ouverture : ceux qu'une relecture ajoute sont signalés. */
  intervenantsOuverture: readonly string[];
  /** Ce que l'éditeur montre ; absente : tout. */
  cible?: CibleCorrection;
  /** Numéros des phases qu'une incohérence envoie reprendre, signalées dans l'éditeur. */
  phasesAReprendre?: readonly number[];
  /** Ce que HubSpot porte, quand l'éditeur s'ouvre pour le reprendre dans les phases. */
  objectifHubspot?: string | null;
  onFermer: () => void;
  /** Correction écrite ; `incoherences` : le nombre d'incohérences qu'elle a créées. */
  onEnregistree: (incoherences: number) => void;
}) {
  const correction = useCorrigerContenu(etudeId);
  // Une correction modifiée retient la fermeture de l'onglet du navigateur et le départ de la
  // fiche (`GardeFiche`) ; changer d'onglet de la fiche la garde (l'Aperçu reste monté).
  // L'Aperçu la lit (`useSaisieEnCours`) avant de la remplacer.
  const [modifiee, setModifiee] = useState(false);
  useSaisieFiche("correction", modifiee);
  // Vrai pour une liste envoyée : toutes sans cible, la seule visée avec.
  const envoyee = (type: CibleCorrection["type"]) => cible === undefined || cible.type === type;

  return (
    <SectionCard titre="Corriger phases, livrables et éléments client">
      <div className="flex flex-col gap-4">
        {objectifHubspot && <p className="text-sm text-muted-foreground">{objectifHubspot}</p>}
        {envoyee("phase") && (
          <IntervenantsAjoutes
            intervenants={corrections.intervenants}
            ouverture={intervenantsOuverture}
          />
        )}
        <EditeurCorrections
          phases={envoyee("phase") ? corrections.phases : null}
          livrables={envoyee("livrable") ? corrections.livrables : null}
          elementsClient={envoyee("element_client") ? corrections.elements_client : null}
          optionsPhases={corrections.phases.map(({ numero, titre }) => ({ numero, titre }))}
          intervenants={corrections.intervenants}
          repartitionStricte={false}
          cible={cible}
          phasesAReprendre={phasesAReprendre}
          // L'éditeur complet ajoute, retire les phases et corrige leur prix ; une liste
          // visée seule se corrige en place.
          phasesModulables={cible === undefined}
          prixJeh={
            cible === undefined ? { defaut: corrections.prix_jeh_defaut, phases: [] } : null
          }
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
