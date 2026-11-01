import { useState } from "react";
import { useSupprimerDocument } from "../../hooks/useDocuments";
import { confirmationRequise } from "../../lib/erreurs";
import type { Document } from "../../types/api";
import { ModaleConfirmation } from "../ModaleConfirmation";

/** Motif d'un refus qui n'attend qu'une confirmation (un numéro en jeu, §15.38), `null` pour
 *  tout autre échec — un conflit (document signé, en cours de signature) est un refus ferme. */
function motifAConfirmer(erreur: unknown): string | null {
  return confirmationRequise(erreur, "query.confirmation")?.msg ?? null;
}

/**
 * DATA-04 — suppression d'un document non signé, après confirmation. En deux temps pour un
 * avenant ou un RM envoyé (§15.38), comme la suppression d'une étude : le serveur dit pourquoi
 * la suppression mérite réflexion, la question se reformule, et « Supprimer quand même » la
 * rejoue confirmée. Un document signé ou envoyé en signature entre-temps est refusé (409) : son
 * message s'affiche dans la boîte.
 */
export function ModaleSuppressionDocument({
  document,
  onFermer,
}: {
  document: Document;
  onFermer: () => void;
}) {
  const suppression = useSupprimerDocument();
  // Gardé hors de la mutation : la relance remet son erreur à zéro, la question ne doit pas
  // revenir à sa première forme pendant qu'elle part. Avenant ou RM envoyé, avenant qui n'est
  // pas le dernier de son type : le serveur dit ce que la suppression ferait.
  const [motif, setMotif] = useState<string | null>(null);

  function confirmer() {
    suppression.mutate(
      { document, confirmation: motif !== null },
      {
        onSuccess: onFermer,
        // Un refus ferme après confirmation (signé, envoyé en signature, modifié entre-temps)
        // efface la question : « Supprimer quand même » ne le changerait pas.
        onError: (erreur) => setMotif(motifAConfirmer(erreur)),
      },
    );
  }

  return (
    <ModaleConfirmation
      titre="Supprimer le document"
      message={
        motif !== null ? (
          <>{motif} Le supprimer quand même ?</>
        ) : (
          <>Supprimer « {document.nom_fichier} » d'ETIC Docs ?</>
        )
      }
      details={
        <p className="text-muted">
          Son fichier et son PDF partent à la corbeille du Drive, d'où ils restent récupérables
          30 jours.
        </p>
      }
      libelleConfirmer={motif !== null ? "Supprimer quand même" : "Supprimer"}
      erreur={motifAConfirmer(suppression.error) === null ? suppression.error : null}
      occupe={suppression.isPending}
      onConfirmer={confirmer}
      onAnnuler={onFermer}
    />
  );
}
