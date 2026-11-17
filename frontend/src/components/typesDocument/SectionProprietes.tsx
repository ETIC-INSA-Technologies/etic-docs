import { FormField, Input, NO_AUTOFILL, SectionCard } from "@etic-insa/ui";
import type { SaisieType } from "../../lib/saisieType";
import type { TypeDocument } from "../../types/api";
import { ChampsFamilleDestinataire } from "./ChampsFamilleDestinataire";

/**
 * Propriétés d'un type : son libellé, sa famille — figée pour un type de référence, fixée par sa
 * nature — et le destinataire par défaut de ses documents. Son code, figé à la création (le
 * changer romprait la lecture des documents déjà classés), est dans l'en-tête de la page.
 */
export function SectionProprietes({
  type,
  saisie,
  onChanger,
  refusFamille,
}: {
  type: TypeDocument;
  saisie: SaisieType;
  onChanger: (modification: Partial<SaisieType>) => void;
  refusFamille: string | null;
}) {
  return (
    <SectionCard titre="Propriétés">
      <div className="grid gap-5 sm:grid-cols-3">
        <FormField libelle="Libellé" obligatoire>
          <Input
            value={saisie.libelle}
            maxLength={200}
            {...NO_AUTOFILL}
            onChange={(e) => onChanger({ libelle: e.target.value })}
          />
        </FormField>
        <ChampsFamilleDestinataire
          famille={saisie.famille}
          role={saisie.role_destinataire}
          onFamille={(famille) => onChanger({ famille })}
          onRole={(role_destinataire) => onChanger({ role_destinataire })}
          erreurFamille={refusFamille}
          familleFigee={type.reference}
        />
      </div>
    </SectionCard>
  );
}
