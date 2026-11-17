import { FormDialog, FormField, Input, NO_AUTOFILL } from "@etic-insa/ui";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useCreerTypeDocument, useTypesDocument } from "../../hooks/useTypesDocument";
import { refusChamp } from "../../lib/erreurs";
import {
  adresseTypeDocument,
  parentsPossibles,
  type RoleAvenants,
} from "../../lib/typesDocument";
import type { FamilleDocument, RoleDestinataire } from "../../types/api";
import { ChampsFamilleDestinataire } from "./ChampsFamilleDestinataire";
import { ChampTypesLies, ChoixRoleAvenants } from "./ChoixRoleAvenants";

/**
 * Création d'un type : l'essentiel, et sa place parmi les avenants — dire dès la création si
 * le type en reçoit raccourcit d'autant la liste proposée aux avenants, et un avenant naît lié
 * aux types qu'il complète, en une seule écriture. Le template et les balises se règlent
 * ensuite sur la page du type, où la création mène.
 */
export function DialogueCreationType({
  ouvert,
  onOuvertChange,
}: {
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
}) {
  const naviguer = useNavigate();
  const types = useTypesDocument();
  const creation = useCreerTypeDocument();

  const [code, setCode] = useState("");
  const [libelle, setLibelle] = useState("");
  const [famille, setFamille] = useState<FamilleDocument>("contractuel");
  const [role, setRole] = useState<RoleDestinataire>("signataire");
  const [avenants, setAvenants] = useState<RoleAvenants>("aucun");
  const [parents, setParents] = useState<number[]>([]);
  // Toute saisie retient la fermeture (R9), pas seulement le code et le libellé.
  const modifie =
    code.trim() !== "" ||
    libelle.trim() !== "" ||
    famille !== "contractuel" ||
    role !== "signataire" ||
    avenants !== "aucun" ||
    parents.length > 0;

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

  async function creer() {
    try {
      const type = await creation.mutateAsync({
        code: code.trim(),
        libelle: libelle.trim(),
        famille,
        role_destinataire: role,
        accepte_avenants: avenants === "recoit",
        types_parents_ids: parentsRetenus,
      });
      void naviguer(adresseTypeDocument(type.id));
    } catch (erreur) {
      // Un refus du code s'affiche sous le champ : le dialogue reste ouvert sans bandeau.
      if (refusChamp(erreur, "code", ["code_reserve"]) !== null) return false;
      throw erreur;
    }
  }

  return (
    <FormDialog
      titre="Nouveau type de document"
      taille="lg"
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      modifie={modifie}
      libelleEnvoyer="Créer"
      envoiDesactive={!complet}
      onEnvoyer={creer}
    >
      <div className="grid gap-4 sm:grid-cols-[8rem_minmax(0,1fr)]">
        <FormField libelle="Code" obligatoire erreur={refusCode ?? undefined}>
          <Input
            value={code}
            maxLength={6}
            spellCheck={false}
            {...NO_AUTOFILL}
            className="font-mono uppercase"
            onChange={(e) => setCode(e.target.value)}
          />
        </FormField>
        <FormField libelle="Libellé" obligatoire>
          <Input value={libelle} maxLength={200} onChange={(e) => setLibelle(e.target.value)} />
        </FormField>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <ChampsFamilleDestinataire
          famille={famille}
          role={role}
          onFamille={setFamille}
          onRole={setRole}
        />
      </div>
      <ChoixRoleAvenants valeur={avenants} onChanger={setAvenants} />
      {avenants === "avenant" && (
        <ChampTypesLies
          libelle="Avenant de"
          obligatoire
          proposes={proposables}
          ids={parentsRetenus}
          onChanger={setParents}
          vide="Aucun type de cette famille ne reçoit d'avenants pour l'instant."
        />
      )}
    </FormDialog>
  );
}
