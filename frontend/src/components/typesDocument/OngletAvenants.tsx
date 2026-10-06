import { useEffect, useState } from "react";
import { useConfigurerAvenants } from "../../hooks/useTypesDocument";
import { refusChamp } from "../../lib/erreurs";
import {
  avenantsPossibles,
  parentsPossibles,
  roleAvenants,
  type RoleAvenants,
} from "../../lib/typesDocument";
import type { TypeDocument } from "../../types/api";
import { BarreEnregistrement } from "./BarreEnregistrement";
import { ChoixRoleAvenants } from "./ChoixRoleAvenants";
import { GrilleTypes } from "./GrilleTypes";

function memes(a: readonly number[], b: readonly number[]): boolean {
  return a.length === b.length && a.every((id) => b.includes(id));
}

/**
 * Place d'un type parmi les avenants, réglée d'un seul endroit et des deux côtés : une
 * convention dit quels avenants la complètent, un avenant dit ce qu'il complète. Seuls les
 * types compatibles sont proposés (même côté de la famille « intervenant » ; un parent reçoit
 * des avenants, un avenant n'en reçoit pas) ; le serveur tranche le reste, dont un lien qu'un
 * document rattaché emploie déjà.
 */
export function OngletAvenants({
  type,
  types,
  onModification,
}: {
  type: TypeDocument;
  types: readonly TypeDocument[];
  /** Saisie modifiée ou non : la page retient une navigation qui la perdrait. */
  onModification: (modifie: boolean) => void;
}) {
  const configuration = useConfigurerAvenants();
  const [role, setRole] = useState<RoleAvenants>(() => roleAvenants(type));
  const [parents, setParents] = useState<number[]>(() => type.types_parents_ids);
  const [avenants, setAvenants] = useState<number[]>(() => type.types_avenant_ids);

  const proposesParents = parentsPossibles(type, types);
  const proposesAvenants = avenantsPossibles(type, types);
  // Ce qui part au serveur : la liste du rôle choisi, l'autre vide.
  const parentsEnvoyes = role === "avenant" ? parents : [];
  const avenantsEnvoyes = role === "recoit" ? avenants : [];
  const modifie =
    role !== roleAvenants(type) ||
    !memes(parentsEnvoyes, type.types_parents_ids) ||
    !memes(avenantsEnvoyes, type.types_avenant_ids);
  const incomplet = role === "avenant" && parents.length === 0;

  const erreur = configuration.error;
  const refusParents = refusChamp(erreur, "types_parents_ids");
  const refusAvenants = refusChamp(erreur, "types_avenant_ids");

  useEffect(() => onModification(modifie), [modifie, onModification]);

  function annuler() {
    setRole(roleAvenants(type));
    setParents(type.types_parents_ids);
    setAvenants(type.types_avenant_ids);
  }

  return (
    <div className="grid max-w-3xl gap-5">
      <ChoixRoleAvenants valeur={role} onChanger={setRole} />

      {role === "recoit" && (
        <GrilleTypes
          legende="Avenants qui le complètent"
          types={proposesAvenants}
          valeur={avenants}
          onChanger={setAvenants}
          vide="Aucun type ne peut le compléter."
          erreur={refusAvenants}
        />
      )}
      {role === "avenant" && (
        <GrilleTypes
          legende="Avenant de"
          types={proposesParents}
          valeur={parents}
          onChanger={setParents}
          vide="Aucun type compatible ne reçoit d'avenants : indiquez-le d'abord sur le type à compléter."
          erreur={refusParents}
        />
      )}

      <BarreEnregistrement
        modifie={modifie}
        incomplet={incomplet}
        mutation={configuration}
        erreur={refusParents === null && refusAvenants === null ? erreur : null}
        onEnregistrer={() =>
          configuration.mutate({
            id: type.id,
            corps: {
              accepte_avenants: role === "recoit",
              types_parents_ids: parentsEnvoyes,
              types_avenant_ids: avenantsEnvoyes,
            },
          })
        }
        onAnnuler={annuler}
      />
    </div>
  );
}
