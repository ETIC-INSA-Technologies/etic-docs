import { useSupprimerTypeDocument } from "../../hooks/useTypesDocument";
import type { TypeDocument } from "../../types/api";
import { ModaleConfirmation } from "../ModaleConfirmation";

/**
 * Suppression d'un type, après confirmation. Un type que des documents utilisent encore est
 * refusé par le serveur (409) : son message, affiché dans la boîte, propose l'archivage.
 * `onSupprime` : ce qui suit la suppression (la page du type revient à la liste).
 */
export function ModaleSuppressionType({
  type,
  onFermer,
  onSupprime = onFermer,
}: {
  type: TypeDocument;
  onFermer: () => void;
  onSupprime?: () => void;
}) {
  const suppression = useSupprimerTypeDocument();

  return (
    <ModaleConfirmation
      titre="Supprimer le type"
      message={
        <>
          Supprimer le type {type.code_affiche} — {type.libelle} ? Cette action est définitive.
        </>
      }
      details={
        <p className="text-muted">Ses balises et son template restent disponibles.</p>
      }
      libelleConfirmer="Supprimer"
      erreur={suppression.error}
      occupe={suppression.isPending}
      onConfirmer={() => suppression.mutate(type.id, { onSuccess: onSupprime })}
      onAnnuler={onFermer}
    />
  );
}
