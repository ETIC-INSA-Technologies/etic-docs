import { useQueryClient } from "@tanstack/react-query";
import { invaliderDocuments, useChangerStatutDocument } from "../../hooks/useDocuments";
import { libelleEtude } from "../../lib/etudes";
import { libelleStatut, tonStatut } from "../../lib/libelles";
import type { Document, StatutDocument } from "../../types/api";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { ErrorState } from "../ErrorState";
import { Modal } from "../Modal";
import { CelluleIntervenant } from "./CelluleIntervenant";

/** Changement de statut en attente de confirmation : le document tel qu'il était affiché. */
export interface DemandeStatut {
  document: Document;
  vers: StatutDocument;
}

/**
 * DATA-03 — Confirmation d'un changement de statut. Le passage à « Signé » n'est
 * pas anodin : le statut atteste l'état contractuel réel du document.
 *
 * Un 409 dit que la transition n'est plus admissible — refusée, ou le statut a
 * changé entre-temps (autre onglet, autre membre). Réessayer à l'identique
 * échouerait : la boîte propose de recharger la liste, qui affichera le statut
 * réel et les seuls changements encore possibles.
 */
export function ModaleStatut({
  demande,
  onFermer,
  onApplique,
}: {
  demande: DemandeStatut;
  onFermer: () => void;
  onApplique: (document: Document) => void;
}) {
  const { document, vers } = demande;
  const changement = useChangerStatutDocument();
  const queryClient = useQueryClient();
  const conflit = changement.error?.status === 409;

  function confirmer() {
    changement.mutate({ id: document.id, statut: vers }, { onSuccess: onApplique });
  }

  function recharger() {
    invaliderDocuments(queryClient);
    onFermer();
  }

  return (
    <Modal
      titre={`Passer au statut « ${libelleStatut(vers)} » ?`}
      description="Le changement est journalisé et ne peut pas être annulé depuis l'admin."
      // Pas de fermeture pendant l'envoi : le résultat doit s'afficher ici.
      onFermer={() => {
        if (!changement.isPending) onFermer();
      }}
      actions={
        conflit ? (
          <>
            <Button variante="secondaire" onClick={onFermer}>
              Fermer
            </Button>
            <Button variante="primaire" onClick={recharger}>
              Recharger la liste
            </Button>
          </>
        ) : (
          <>
            <Button variante="secondaire" disabled={changement.isPending} onClick={onFermer}>
              Annuler
            </Button>
            <Button variante="primaire" occupe={changement.isPending} onClick={confirmer}>
              Confirmer
            </Button>
          </>
        )
      }
    >
      <div className="grid gap-3">
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5">
          <dt className="text-muted">Fichier</dt>
          <dd className="min-w-0 break-words font-medium">{document.nom_fichier}</dd>
          <dt className="text-muted">Étude</dt>
          <dd>{libelleEtude(document.etude_numero, document.etude_id)}</dd>
          {/* Un document intervenant atteste l'état d'une mission : dire de qui il s'agit
              avant de confirmer évite de faire passer à « Signé » le RM d'un autre. */}
          {document.hubspot_contact_id && (
            <>
              <dt className="text-muted">Intervenant</dt>
              <dd>
                <CelluleIntervenant hubspotContactId={document.hubspot_contact_id} />
              </dd>
            </>
          )}
          <dt className="text-muted">Statut</dt>
          <dd className="flex items-center gap-2">
            <Badge ton={tonStatut(document.statut)}>{document.statut_libelle}</Badge>
            <span aria-hidden="true" className="text-muted">
              →
            </span>
            <span className="sr-only">vers</span>
            <Badge ton={tonStatut(vers)}>{libelleStatut(vers)}</Badge>
          </dd>
        </dl>

        {vers === "signe" && (
          <p className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2 text-ink">
            « Signé » atteste que le document a été signé par toutes les parties. Ne
            l'appliquez qu'une fois la version signée en main.
          </p>
        )}

        {changement.error && <ErrorState erreur={changement.error} compact />}
        {conflit && (
          <p className="text-muted">
            La liste affichée n'est peut-être plus à jour : rechargez-la pour voir le statut
            actuel du document et les changements encore possibles.
          </p>
        )}
      </div>
    </Modal>
  );
}
