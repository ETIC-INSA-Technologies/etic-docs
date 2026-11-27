import { ConfirmDialog } from "@etic-insa/ui";
import { useCorriger } from "../../hooks/useActionsEtude";
import type { CorrectionEtude, Etude } from "../../types/api";

/** Corrections qui écrivent dans HubSpot ce que porte l'étude ; les autres font suivre l'étude. */
const ECRIVENT_DANS_HUBSPOT: ReadonlySet<CorrectionEtude["action"]> = new Set([
  "aligner_montants",
  "ecrire_type_hubspot",
  "ecrire_dates_hubspot",
]);

/**
 * Confirmation d'une correction d'incohérence (ADM-06, §5.1.1) : le détail rédigé par le serveur
 * (à défaut, le libellé) dit ce qui change, la phrase dessous où cela s'écrit. Le serveur recalcule la correction au
 * moment de l'appliquer : déjà faite ou devenue impossible, il la refuse, et le refus s'affiche
 * dans le dialogue.
 */
export function DialogueCorrection({
  etude,
  correction,
  titre,
  ouvert,
  onOuvertChange,
  onReussite,
}: {
  etude: Etude;
  correction: CorrectionEtude;
  titre: string;
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
  onReussite: (message: string) => void;
}) {
  const corriger = useCorriger(String(etude.id));
  const autreTransaction = correction.hubspot_deal_id !== etude.hubspot_deal_id;
  const ecritDansHubspot = ECRIVENT_DANS_HUBSPOT.has(correction.action);

  return (
    <ConfirmDialog
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      titre={titre}
      description={correction.detail ?? correction.libelle}
      destructif={false}
      taille="md"
      libelleConfirmer={titre}
      onConfirmer={async () => {
        await corriger.mutateAsync(correction);
        onReussite("Correction appliquée.");
      }}
    >
      <p className="text-sm text-muted-foreground">
        {ecritDansHubspot
          ? "La correction est revérifiée au moment de l'appliquer, puis écrite dans HubSpot."
          : autreTransaction
            ? `L'étude suivra désormais la transaction HubSpot ${correction.hubspot_deal_id}, puis sera synchronisée avec elle.`
          : "La correction est revérifiée au moment de l'appliquer, puis l'étude est synchronisée avec sa transaction."}
      </p>
    </ConfirmDialog>
  );
}
