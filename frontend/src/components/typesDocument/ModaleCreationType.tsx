import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useCreerTypeDocument, useTypesDocument } from "../../hooks/useTypesDocument";
import { refusChamp } from "../../lib/erreurs";
import { parentsPossibles, type RoleAvenants } from "../../lib/typesDocument";
import type { FamilleDocument, RoleDestinataire } from "../../types/api";
import { Button } from "../Button";
import { ErrorState } from "../ErrorState";
import { Field, Input } from "../Field";
import { Modal } from "../Modal";
import { ChampsFamilleDestinataire } from "./ChampsFamilleDestinataire";
import { ChoixRoleAvenants } from "./ChoixRoleAvenants";
import { GrilleTypes } from "./GrilleTypes";

/**
 * Création d'un type : l'essentiel, et sa place parmi les avenants — dire dès la création si
 * le type en reçoit raccourcit d'autant la liste proposée aux avenants, et un avenant naît lié
 * aux types qu'il complète, en une seule écriture. Le template et les balises se règlent
 * ensuite sur la page du type, où la création mène.
 */
export function ModaleCreationType({ onFermer }: { onFermer: () => void }) {
  const naviguer = useNavigate();
  const types = useTypesDocument();
  const creation = useCreerTypeDocument();

  const [code, setCode] = useState("");
  const [libelle, setLibelle] = useState("");
  const [famille, setFamille] = useState<FamilleDocument>("contractuel");
  const [role, setRole] = useState<RoleDestinataire>("signataire");
  const [avenants, setAvenants] = useState<RoleAvenants>("aucun");
  const [parents, setParents] = useState<number[]>([]);

  const proposables = parentsPossibles({ id: null, famille }, types.data ?? []);
  const parentsRetenus =
    avenants === "avenant" ? parents.filter((id) => proposables.some((t) => t.id === id)) : [];
  // Le code d'un type de référence est refusé à un type libre, comme un code hors format
  // (2 à 6 lettres ou chiffres) : dit sous le champ, avec le message du serveur.
  const refusCode = refusChamp(creation.error, "code", ["code_reserve"]);
  const complet =
    code.trim() !== "" &&
    libelle.trim() !== "" &&
    (avenants !== "avenant" || parentsRetenus.length > 0);

  function creer() {
    creation.mutate(
      {
        code: code.trim(),
        libelle: libelle.trim(),
        famille,
        role_destinataire: role,
        accepte_avenants: avenants === "recoit",
        types_parents_ids: parentsRetenus,
      },
      {
        onSuccess: (type) => {
          onFermer();
          naviguer(`/types-document/${type.id}`);
        },
      },
    );
  }

  return (
    <Modal
      titre="Nouveau type de document"
      onFermer={onFermer}
      actions={
        <>
          <Button variante="secondaire" onClick={onFermer}>
            Annuler
          </Button>
          <Button
            variante="primaire"
            disabled={!complet}
            occupe={creation.isPending}
            onClick={creer}
          >
            Créer
          </Button>
        </>
      }
    >
      <div className="grid gap-4">
        <div className="grid gap-3 sm:grid-cols-[8rem_minmax(0,1fr)]">
          <Field libelle="Code" erreur={refusCode}>
            {(id) => (
              <Input
                id={id}
                value={code}
                maxLength={6}
                autoFocus
                className="font-mono uppercase"
                onChange={(e) => setCode(e.target.value)}
              />
            )}
          </Field>
          <Field libelle="Libellé">
            {(id) => (
              <Input
                id={id}
                value={libelle}
                maxLength={200}
                onChange={(e) => setLibelle(e.target.value)}
              />
            )}
          </Field>
        </div>

        <ChampsFamilleDestinataire
          famille={famille}
          role={role}
          onFamille={setFamille}
          onRole={setRole}
        />

        <ChoixRoleAvenants valeur={avenants} onChanger={setAvenants} />
        {avenants === "avenant" && (
          <GrilleTypes
            legende="Avenant de"
            types={proposables}
            valeur={parentsRetenus}
            onChanger={setParents}
            vide="Aucun type de cette famille ne reçoit d'avenants pour l'instant."
          />
        )}

        {creation.error && refusCode === null && (
          <ErrorState erreur={creation.error} compact />
        )}
      </div>
    </Modal>
  );
}
