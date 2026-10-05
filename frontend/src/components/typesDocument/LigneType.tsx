import type { MouseEvent } from "react";
import type { Colonne } from "../../hooks/useColonnes";
import { useModifierTypeDocument } from "../../hooks/useTypesDocument";
import { estActivationLigne } from "../../lib/ligne";
import type { TypeDocument } from "../../types/api";
import { Button } from "../Button";
import { CellulesColonnes } from "../Colonnes";
import { ErrorState } from "../ErrorState";
import { Td, Tr } from "../Table";

/** Une ligne du référentiel : un clic l'ouvre en modification ; ses balises s'ouvrent sous la
 *  liste, et le type se désactive ou se réactive sans quitter la ligne. */
export function LigneType({
  type,
  colonnes,
  balisesOuvertes,
  onBasculerBalises,
  onEditer,
}: {
  type: TypeDocument;
  colonnes: Colonne<TypeDocument>[];
  balisesOuvertes: boolean;
  onBasculerBalises: () => void;
  onEditer: () => void;
}) {
  const modification = useModifierTypeDocument();

  function editer(evenement: MouseEvent<HTMLTableRowElement>) {
    if (!estActivationLigne(evenement)) return;
    onEditer();
  }

  return (
    <Tr onClick={editer} title="Modifier le type">
      <Td className="font-mono font-medium text-ink">{type.code}</Td>
      <CellulesColonnes colonnes={colonnes} ligne={type} />
      <Td>
        <div className="flex flex-wrap justify-end gap-1">
          <Button taille="sm" variante="discret" onClick={onBasculerBalises}>
            {balisesOuvertes ? "Masquer les balises" : "Balises"}
          </Button>
          {/* Désactivation LOGIQUE : les documents déjà classés continuent de
              désigner leur type. Aucune suppression n'existe au contrat. */}
          <Button
            taille="sm"
            variante="discret"
            disabled={modification.isPending}
            onClick={() => modification.mutate({ id: type.id, corps: { actif: !type.actif } })}
          >
            {type.actif ? "Désactiver" : "Réactiver"}
          </Button>
        </div>
        {modification.error && (
          <div className="mt-2">
            <ErrorState erreur={modification.error} compact />
          </div>
        )}
      </Td>
    </Tr>
  );
}
