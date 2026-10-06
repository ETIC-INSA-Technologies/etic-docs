import { useSupprimerTypeDocument } from "../../hooks/useTypesDocument";
import type { TypeDocument } from "../../types/api";
import { ModaleConfirmation } from "../ModaleConfirmation";

/**
 * Suppression d'un type, après confirmation. Un type que des documents utilisent encore est
 * refusé par le serveur (409) : son message, affiché dans la boîte, propose l'archivage.
 */
export function ModaleSuppressionType({
  type,
  onFermer,
}: {
  type: TypeDocument;
  onFermer: () => void;
}) {
  const suppression = useSupprimerTypeDocument();

  return (
    <ModaleConfirmation
      titre="Supprimer le type"
      message={
        <>
          Supprimer le type {type.code} — {type.libelle} ? Cette action est définitive et
          journalisée.
        </>
      }
      details={
        <p className="text-muted">
          Ses balises sont supprimées avec lui. Son template reste sur le Drive.
        </p>
      }
      libelleConfirmer="Supprimer"
      erreur={suppression.error}
      occupe={suppression.isPending}
      onConfirmer={() => suppression.mutate(type.id, { onSuccess: onFermer })}
      onAnnuler={onFermer}
    />
  );
}
