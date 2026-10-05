import type { ReactNode } from "react";
import { Button } from "./Button";
import { ErrorState } from "./ErrorState";
import { Modal } from "./Modal";

/**
 * Confirmation d'une action destructrice — reprise du `ConfirmDialog` d'ETIC Members.
 *
 * L'échec de l'action s'affiche DANS la boîte : elle reste ouverte sur une erreur, et un
 * bandeau rendu par la page derrière serait masqué par le voile — l'action paraîtrait
 * avoir échoué en silence.
 */
export function ModaleConfirmation({
  titre,
  message,
  details,
  libelleConfirmer,
  occupe = false,
  erreur,
  onConfirmer,
  onAnnuler,
}: {
  titre: string;
  message: ReactNode;
  /** Ce que l'action emporte, sous le message. */
  details?: ReactNode;
  libelleConfirmer: string;
  occupe?: boolean;
  erreur?: unknown;
  onConfirmer: () => void;
  onAnnuler: () => void;
}) {
  return (
    <Modal
      titre={titre}
      onFermer={occupe ? () => {} : onAnnuler}
      actions={
        <>
          <Button variante="secondaire" onClick={onAnnuler} disabled={occupe}>
            Annuler
          </Button>
          <Button variante="danger" occupe={occupe} onClick={onConfirmer}>
            {libelleConfirmer}
          </Button>
        </>
      }
    >
      <div className="grid gap-3">
        {erreur ? <ErrorState erreur={erreur} compact /> : null}
        <p>{message}</p>
        {details}
      </div>
    </Modal>
  );
}
