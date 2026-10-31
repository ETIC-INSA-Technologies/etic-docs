import { useSupprimerBalise } from "../../hooks/useBalises";
import type { Balise } from "../../types/api";
import { ModaleConfirmation } from "../ModaleConfirmation";

/**
 * Confirmation de la suppression d'une balise. Le serveur la retire des types qui l'emploient,
 * sauf si l'un de leurs templates l'écrit encore : il refuse alors en nommant ces templates, et
 * l'erreur s'affiche ici. L'écran nomme les types avant : le membre peut s'arrêter.
 */
export function ModaleSuppressionBalise({
  balise,
  codesTypes,
  onFermer,
}: {
  balise: Balise;
  /** Codes des types qui emploient la balise, dans l'ordre d'affichage. */
  codesTypes: readonly string[];
  onFermer: () => void;
}) {
  const suppression = useSupprimerBalise();
  return (
    <ModaleConfirmation
      titre="Supprimer la balise"
      message={
        <>
          La balise <span className="font-mono">{`{{${balise.cle}}}`}</span> sera supprimée.
          {codesTypes.length > 0 && <> Elle sera retirée de {codesTypes.join(", ")}.</>}
        </>
      }
      libelleConfirmer="Supprimer"
      occupe={suppression.isPending}
      erreur={suppression.error}
      onConfirmer={() => suppression.mutate(balise.id, { onSuccess: onFermer })}
      onAnnuler={onFermer}
    />
  );
}
