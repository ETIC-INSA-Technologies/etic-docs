import { Button, SectionCard } from "@etic-insa/ui";
import { PencilIcon } from "lucide-react";
import { useCorrigerPhasage } from "../../hooks/usePhasage";
import { useSaisieSignalee } from "../../hooks/useSaisies";
import type { CibleCorrection } from "../../lib/corrections";
import type { AnalysePhasage } from "../../types/api";
import { EditeurCorrections } from "../corrections/EditeurCorrections";

/**
 * PHA-06 corrigeable (GEN-17) — le résultat d'une analyse prête se corrige AVANT sa
 * confirmation, avec l'éditeur de la page de génération : phases (et la répartition de leurs
 * JEH quand plusieurs intervenants se les partagent), livrables, éléments client. Ici, les
 * phases s'ajoutent et se retirent aussi : le phasage n'est pas encore appliqué.
 *
 * La correction porte sur le RÉSULTAT de l'analyse, pas sur le JSON d'étude : le résultat
 * servi en retour est recalculé, et la confirmation applique ce qu'il montre. Une répartition
 * qui ne tombe pas juste n'est pas envoyée, et une correction que la transaction contredit est
 * refusée par le serveur, qui nomme l'écart : l'analyse reste prête.
 *
 * `ouverte` : la page passe le résultat en édition à sa place (le résultat lu est masqué).
 */
export function CorrectionApercu({
  etudeId,
  analyse,
  ouverte,
  onOuverteChange,
}: {
  etudeId: string;
  analyse: AnalysePhasage;
  ouverte: boolean;
  onOuverteChange: (ouverte: boolean) => void;
}) {
  if (!ouverte) {
    return (
      <div>
        <Button variant="outline" onClick={() => onOuverteChange(true)}>
          <PencilIcon data-icon="inline-start" />
          Corriger les phases, les livrables et les éléments client
        </Button>
      </div>
    );
  }

  return (
    <FormulaireCorrection
      etudeId={etudeId}
      analyse={analyse}
      titre="Corriger le résultat"
      onFermer={() => onOuverteChange(false)}
    />
  );
}

/**
 * PHA-10 — la correction d'UN élément, ouverte par sa ligne « À compléter » : la phase 2, ce
 * livrable, cet élément client, jamais le formulaire entier. Sur une analyse incomplète, le
 * résultat que le document a donné, trous compris, pré-remplit l'éditeur.
 */
export function FormulaireCorrection({
  etudeId,
  analyse,
  titre,
  cible,
  onFermer,
}: {
  etudeId: string;
  analyse: AnalysePhasage;
  titre: string;
  cible?: CibleCorrection;
  onFermer: () => void;
}) {
  const correction = useCorrigerPhasage(etudeId);
  // Ouverte, la correction retient la confirmation : la saisie serait perdue sans un mot.
  useSaisieSignalee("correction", true);
  // Prête : le payload que l'application écrirait ; incomplète : le résultat, sans aperçu.
  const source = analyse.apercu?.json_etude ?? analyse.resultat;
  const phases = source?.phases ?? [];
  // Intervenants entre qui répartir les JEH : ceux de la répartition (PHA-05), servie à
  // plusieurs seulement — seul, l'intervenant reçoit du serveur tous les JEH, sans saisie.
  const intervenants = analyse.repartition?.intervenants ?? [];
  // Une cible n'envoie que sa liste : les autres ne sont ni lues ni réécrites.
  const type = cible?.type;

  return (
    <SectionCard titre={titre}>
      <EditeurCorrections
        phases={type === undefined || type === "phase" ? phases : null}
        livrables={type === undefined || type === "livrable" ? (source?.livrables ?? []) : null}
        elementsClient={
          type === undefined || type === "element_client" ? (source?.elements_client ?? []) : null
        }
        optionsPhases={
          type === undefined || type === "phase"
            ? []
            : phases.map(({ numero, titre: nom }) => ({ numero, titre: nom }))
        }
        intervenants={intervenants}
        repartitionStricte
        phasesModulables
        // Le prix du JEH se corrige ici seulement (PHA-04) : vide, le prix par défaut.
        prixJeh={{
          defaut: analyse.prix_jeh_defaut?.prix_jeh ?? null,
          phases: analyse.prix_jeh_defaut?.phases ?? [],
        }}
        rangCible={cible?.rang}
        avertissement="Rien n'est écrit au JSON d'étude avant la confirmation."
        libelleEnregistrer={cible ? "Enregistrer" : "Enregistrer la correction"}
        occupe={correction.isPending}
        erreur={correction.error}
        onAnnuler={onFermer}
        onEnregistrer={(corps) => correction.mutate(corps, { onSuccess: onFermer })}
      />
    </SectionCard>
  );
}
