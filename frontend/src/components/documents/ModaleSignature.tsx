import { useActionSignature, useApercuSignature } from "../../hooks/useDocuments";
import { LIBELLES_SIGNATURE } from "../../lib/signature";
import type { ActionSignature, ApercuSignature, Document } from "../../types/api";
import { Button } from "../Button";
import { ErrorState } from "../ErrorState";
import { Modal } from "../Modal";
import { Skeleton } from "../Skeleton";
import { EnTeteDocument } from "./EnTeteDocument";

/** Action de signature en attente de confirmation, sur le document tel qu'il était affiché. */
export interface DemandeSignature {
  document: Document;
  action: ActionSignature;
}

/** Les signataires de l'aperçu, dans l'ordre de signature : nom et e-mail, ou ce qui manque. */
function SignatairesPrevus({ apercu }: { apercu: ApercuSignature }) {
  const signataires = [...apercu.signataires].sort((a, b) => a.ordre - b.ordre);
  return (
    <ol className="divide-y divide-line rounded-md border border-line">
      {signataires.map((signataire) => (
        <li key={signataire.role} className="grid gap-0.5 px-3 py-2">
          <span className="font-medium">
            {signataire.ordre}. {signataire.role_libelle}
          </span>
          {signataire.refus ? (
            <span className="text-danger">{signataire.refus}</span>
          ) : (
            <span className="min-w-0 break-words text-muted">
              {signataire.nom}
              {signataire.email && <> · {signataire.email}</>}
            </span>
          )}
        </li>
      ))}
    </ol>
  );
}

/**
 * SIG-04, SIG-08 — confirmation d'une action de signature électronique : envoi, annulation ou
 * relance. Sur le modèle de `ModaleStatut` : l'échec s'affiche dans la boîte, qui reste ouverte.
 *
 * L'envoi lit d'abord ses signataires (`GET …/signature/apercu`), dans l'ordre où ils signeront,
 * et n'est proposé que si le serveur dit l'aperçu `envoyable`. L'emplacement des signatures
 * dans le PDF n'est contrôlé qu'à l'envoi : son refus arrive alors ici.
 */
export function ModaleSignature({
  demande,
  onFermer,
}: {
  demande: DemandeSignature;
  onFermer: () => void;
}) {
  const { document, action } = demande;
  const libelles = LIBELLES_SIGNATURE[action];
  const envoi = action === "envoyer";
  const apercu = useApercuSignature(document.id, envoi);
  const mutation = useActionSignature();
  const confirmable = !envoi || apercu.data?.envoyable === true;

  function confirmer() {
    mutation.mutate({ id: document.id, action }, { onSuccess: onFermer });
  }

  return (
    <Modal
      titre={libelles.titre}
      description={libelles.explication}
      // Pas de fermeture pendant l'action : son issue doit s'afficher ici.
      onFermer={() => {
        if (!mutation.isPending) onFermer();
      }}
      actions={
        <>
          <Button variante="secondaire" disabled={mutation.isPending} onClick={onFermer}>
            Fermer
          </Button>
          {confirmable && (
            <Button
              variante={action === "annuler" ? "danger" : "primaire"}
              occupe={mutation.isPending}
              onClick={confirmer}
            >
              {libelles.confirmer}
            </Button>
          )}
        </>
      }
    >
      <div className="grid gap-3">
        <EnTeteDocument document={document} />

        {envoi && apercu.isPending && <Skeleton lignes={2} />}
        {envoi && apercu.error && (
          <ErrorState erreur={apercu.error} compact onReessayer={() => void apercu.refetch()} />
        )}
        {envoi && apercu.data && (
          <>
            <SignatairesPrevus apercu={apercu.data} />
            {!apercu.data.envoyable && (
              <p className="text-muted">
                L'envoi n'est pas possible tant que ce qui est indiqué ci-dessus n'est pas
                corrigé.
              </p>
            )}
          </>
        )}

        {mutation.error && <ErrorState erreur={mutation.error} compact />}
      </div>
    </Modal>
  );
}
