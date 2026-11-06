import { SectionCard } from "@etic-insa/ui";
import type { SaisieType } from "../../lib/saisieType";
import { avenantsPossibles, parentsPossibles } from "../../lib/typesDocument";
import type { TypeDocument } from "../../types/api";
import { ChampTypesLies, ChoixRoleAvenants } from "./ChoixRoleAvenants";

/**
 * Place d'un type parmi les avenants, réglée des deux côtés du lien : une convention dit quels
 * avenants la complètent, un avenant dit ce qu'il complète. Seuls les types compatibles sont
 * proposés (même côté de la famille « intervenant » ; un parent reçoit des avenants, un avenant
 * n'en reçoit pas) ; le serveur tranche le reste, dont un lien qu'un document rattaché emploie
 * déjà, refusé sous la liste.
 */
export function SectionAvenants({
  type,
  types,
  saisie,
  onChanger,
  refusParents,
  refusAvenants,
}: {
  type: TypeDocument;
  types: readonly TypeDocument[];
  saisie: SaisieType;
  onChanger: (modification: Partial<SaisieType>) => void;
  refusParents: string | null;
  refusAvenants: string | null;
}) {
  return (
    <SectionCard titre="Avenants">
      <div className="flex flex-col gap-5">
        <ChoixRoleAvenants valeur={saisie.role} onChanger={(role) => onChanger({ role })} />

        {saisie.role === "recoit" && (
          <ChampTypesLies
            libelle="Avenants qui le complètent"
            erreur={refusAvenants}
            proposes={avenantsPossibles(type, types)}
            ids={saisie.avenants}
            onChanger={(avenants) => onChanger({ avenants })}
            vide="Aucun type ne peut le compléter."
          />
        )}
        {saisie.role === "avenant" && (
          <ChampTypesLies
            libelle="Avenant de"
            obligatoire
            erreur={refusParents}
            proposes={parentsPossibles(type, types)}
            ids={saisie.parents}
            onChanger={(parents) => onChanger({ parents })}
            vide="Aucun type compatible ne reçoit d'avenants : indiquez-le d'abord sur le type à compléter."
          />
        )}
      </div>
    </SectionCard>
  );
}
