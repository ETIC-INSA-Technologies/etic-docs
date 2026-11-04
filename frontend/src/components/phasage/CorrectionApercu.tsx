import { useState } from "react";
import { useCorrigerPhasage } from "../../hooks/usePhasage";
import { useSaisieSignalee } from "../../hooks/useSaisies";
import type { AnalysePhasage, ApercuPhasage } from "../../types/api";
import { Button } from "../Button";
import { Card, CardBody, CardHeader } from "../Card";
import { EditeurCorrections } from "../corrections/EditeurCorrections";

/**
 * PHA-06 corrigeable (GEN-17) — l'aperçu d'une analyse prête se corrige AVANT sa
 * confirmation, avec l'éditeur de la fenêtre de génération : phases (et la répartition de
 * leurs JEH quand plusieurs intervenants se les partagent), livrables, éléments client. Ici, les
 * phases s'ajoutent et se retirent aussi (2026-10-27) : le phasage n'est pas encore appliqué.
 *
 * La correction porte sur le RÉSULTAT de l'analyse, pas sur le JSON d'étude : l'aperçu servi
 * en retour est recalculé, et la confirmation applique ce qu'il montre. Une répartition qui ne
 * tombe pas juste n'est pas envoyée, et une correction que la transaction contredit est
 * refusée par le serveur, qui nomme l'écart : l'analyse reste prête.
 */
export function CorrectionApercu({
  etudeId,
  analyse,
  apercu,
}: {
  etudeId: string;
  analyse: AnalysePhasage;
  apercu: ApercuPhasage;
}) {
  const correction = useCorrigerPhasage(etudeId);
  const [ouverte, setOuverte] = useState(false);
  // Ouverte, la correction retient la confirmation : la saisie serait perdue sans un mot.
  useSaisieSignalee("correction", ouverte);
  const payload = apercu.json_etude;
  const phases = payload.phases ?? [];
  // Intervenants entre qui répartir les JEH : ceux de la répartition (PHA-05), servie à
  // plusieurs seulement — seul, l'intervenant reçoit du serveur tous les JEH, sans saisie.
  const intervenants = analyse.repartition?.intervenants ?? [];

  if (!ouverte) {
    return (
      <div>
        <Button
          taille="sm"
          variante="discret"
          onClick={() => {
            correction.reset();
            setOuverte(true);
          }}
        >
          Corriger les phases, les livrables et les éléments client
        </Button>
      </div>
    );
  }

  return (
    <Card>
      <CardHeader titre="Corriger avant de confirmer" />
      <CardBody>
        <EditeurCorrections
          phases={phases}
          livrables={payload.livrables ?? []}
          elementsClient={payload.elements_client ?? []}
          optionsPhases={[]}
          intervenants={intervenants}
          repartitionStricte
          phasesModulables
          // Le prix du JEH se corrige ici seulement (PHA-04) : vide, le prix par défaut.
          prixJeh={{
            defaut: analyse.prix_jeh_defaut?.prix_jeh ?? null,
            phases: analyse.prix_jeh_defaut?.phases ?? [],
          }}
          avertissement="Rien n'est écrit au JSON d'étude avant la confirmation."
          libelleEnregistrer="Corriger l'aperçu"
          occupe={correction.isPending}
          erreur={correction.error}
          onAnnuler={() => setOuverte(false)}
          onEnregistrer={(corps) =>
            correction.mutate(corps, { onSuccess: () => setOuverte(false) })
          }
        />
      </CardBody>
    </Card>
  );
}
