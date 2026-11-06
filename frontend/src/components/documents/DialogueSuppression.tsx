import { ConfirmDialog } from "@etic-insa/ui";
import { useState } from "react";
import { useSupprimerDocument } from "../../hooks/useDocuments";
import { confirmationRequise } from "../../lib/erreurs";
import type { Document } from "../../types/api";
import { RecapDocument } from "./RecapDocument";

/** Motif d'un refus qui n'attend qu'une confirmation (un numéro en jeu, §15.38), `null` pour
 *  tout autre échec — un conflit (document signé, en cours de signature) est un refus ferme. */
function motifAConfirmer(erreur: unknown): string | null {
  return confirmationRequise(erreur, "query.confirmation")?.msg ?? null;
}

/**
 * DATA-04 — suppression d'un document non signé. En deux temps pour un avenant ou un RM envoyé
 * (§15.38) : le serveur dit pourquoi la suppression mérite réflexion, la question se reformule,
 * et « Supprimer quand même » la rejoue confirmée. Un refus ferme (document signé ou envoyé en
 * signature entre-temps, `409`) s'affiche dans le dialogue, la liste est relue, et la question
 * revient à sa première forme : « quand même » n'y changerait rien.
 */
export function DialogueSuppression({
  document,
  ouvert,
  onOuvertChange,
  onReussite,
}: {
  document: Document;
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
  onReussite: (message: string) => void;
}) {
  const suppression = useSupprimerDocument();
  const [motif, setMotif] = useState<string | null>(null);

  async function confirmer() {
    try {
      await suppression.mutateAsync({ document, confirmation: motif !== null });
    } catch (erreur) {
      const aConfirmer = motif === null ? motifAConfirmer(erreur) : null;
      setMotif(aConfirmer);
      if (aConfirmer !== null) return false;
      throw erreur;
    }
    onReussite(
      `« ${document.nom_fichier} » est supprimé ; son fichier reste 30 jours dans la corbeille du Drive.`,
    );
  }

  return (
    <ConfirmDialog
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      titre="Supprimer le document"
      description={
        motif !== null
          ? `${motif} Le supprimer quand même ?`
          : `Supprimer « ${document.nom_fichier} » d'ETIC Docs ?`
      }
      taille="md"
      libelleConfirmer={motif !== null ? "Supprimer quand même" : "Supprimer"}
      onConfirmer={confirmer}
    >
      <div className="flex flex-col gap-4">
        <RecapDocument document={document} />
        <p className="text-sm text-muted-foreground">
          Son fichier et son PDF partent à la corbeille du Drive, d'où ils restent récupérables 30
          jours.
        </p>
      </div>
    </ConfirmDialog>
  );
}
