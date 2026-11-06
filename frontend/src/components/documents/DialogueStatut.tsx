import { useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  AlertDescription,
  ConfirmDialog,
  DetailItem,
  ErrorBanner,
  StatusBadge,
} from "@etic-insa/ui";
import { ErreurApi } from "@etic-insa/auth";
import { useState } from "react";
import { invaliderDocuments, useChangerStatutDocument } from "../../hooks/useDocuments";
import { libelleStatut } from "../../lib/libelles";
import type { Document, StatutDocument } from "../../types/api";
import { BadgeStatutDocument } from "./BadgeStatutDocument";
import { TONS_STATUT_DOCUMENT, libelleTransition } from "./presentation";
import { RecapDocument } from "./RecapDocument";

/**
 * DATA-03 — confirmation d'un changement de statut à la main. Rien ne part avant la
 * confirmation ; le passage à « Signé » est signalé, puisque le statut atteste l'état
 * contractuel réel du document.
 *
 * Un 409 dit que la transition n'est plus admissible (refusée, ou le statut a changé
 * entre-temps) : la confirmer à nouveau échouerait. Le dialogue le dit et propose de recharger
 * la liste, qui affichera le statut réel et les seuls changements encore possibles.
 */
export function DialogueStatut({
  document,
  vers,
  ouvert,
  onOuvertChange,
  onReussite,
}: {
  document: Document;
  vers: StatutDocument;
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
  onReussite: (message: string) => void;
}) {
  const changement = useChangerStatutDocument();
  const queryClient = useQueryClient();
  const [conflit, setConflit] = useState<ErreurApi | null>(null);

  async function confirmer() {
    if (conflit) {
      invaliderDocuments(queryClient);
      return;
    }
    try {
      const document_ = await changement.mutateAsync({ id: document.id, statut: vers });
      onReussite(
        `« ${document_.nom_fichier} » est passé au statut « ${document_.statut_libelle} ». Le changement est journalisé.`,
      );
    } catch (erreur) {
      if (erreur instanceof ErreurApi && erreur.status === 409) {
        setConflit(erreur);
        return false;
      }
      throw erreur;
    }
  }

  return (
    <ConfirmDialog
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      titre={libelleTransition(vers)}
      description="Le changement est journalisé et ne peut pas être annulé depuis l'admin."
      destructif={false}
      taille="md"
      libelleConfirmer={conflit ? "Recharger la liste" : libelleTransition(vers)}
      libelleAnnuler={conflit ? "Fermer" : "Annuler"}
      onConfirmer={confirmer}
    >
      <div className="flex flex-col gap-4">
        <RecapDocument document={document}>
          <DetailItem libelle="Statut">
            <span className="inline-flex flex-wrap items-center gap-2">
              <BadgeStatutDocument document={document} />
              <span aria-hidden="true">→</span>
              <span className="sr-only">vers</span>
              <StatusBadge ton={TONS_STATUT_DOCUMENT[vers]}>{libelleStatut(vers)}</StatusBadge>
            </span>
          </DetailItem>
        </RecapDocument>
        {vers === "signe" && !conflit && (
          <Alert variant="warning">
            <AlertDescription>
              « Signé » atteste que le document a été signé par toutes les parties. Ne l'appliquez
              qu'une fois la version signée en main.
            </AlertDescription>
          </Alert>
        )}
        {conflit && (
          <ErrorBanner
            erreur={conflit}
            titre="Changement de statut refusé"
            description={`${conflit.message} La liste affichée n'est peut-être plus à jour\xa0: rechargez-la pour voir le statut actuel du document et les changements encore possibles.`}
          />
        )}
      </div>
    </ConfirmDialog>
  );
}
