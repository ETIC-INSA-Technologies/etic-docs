import { useEffect, useState } from "react";
import { useModifierTypeDocument } from "../../hooks/useTypesDocument";
import { refusChamp } from "../../lib/erreurs";
import { familleGenerable } from "../../lib/typesDocument";
import type { FamilleDocument, RoleDestinataire, TypeDocument } from "../../types/api";
import { Field, Input } from "../Field";
import { BarreEnregistrement } from "./BarreEnregistrement";
import { ChampsFamilleDestinataire } from "./ChampsFamilleDestinataire";
import { ChampTemplate } from "./ChampTemplate";

/** `details.raison` des refus (409) qui tiennent à la famille : documents classés, liens
 *  d'avenant, balises d'intervenant. */
const RAISONS_FAMILLE = ["famille_type_utilise", "famille_type_lie", "balises_hors_famille"];

interface Saisie {
  libelle: string;
  famille: FamilleDocument;
  role_destinataire: RoleDestinataire;
  template: string;
}

function saisieDe(type: TypeDocument): Saisie {
  return {
    libelle: type.libelle,
    famille: type.famille,
    role_destinataire: type.role_destinataire,
    template: type.template_drive_file_id ?? "",
  };
}

/**
 * Informations d'un type : libellé, famille, destinataire par défaut, template. Le code est
 * figé après création — le changer romprait la lecture des documents déjà classés.
 *
 * Seuls les champs modifiés partent au serveur : un `PATCH` qui renverrait le template
 * inchangé le ferait revérifier dans le Drive, et échouerait si Google ne répond pas alors
 * qu'on ne voulait que renommer le type.
 */
export function OngletGeneral({
  type,
  onModification,
}: {
  type: TypeDocument;
  /** Saisie modifiée ou non : la page retient une navigation qui la perdrait. */
  onModification: (modifie: boolean) => void;
}) {
  const modification = useModifierTypeDocument();
  const [saisie, setSaisie] = useState<Saisie>(() => saisieDe(type));
  const initiale = saisieDe(type);

  const modifies = {
    ...(saisie.libelle.trim() !== initiale.libelle ? { libelle: saisie.libelle.trim() } : {}),
    ...(saisie.famille !== initiale.famille ? { famille: saisie.famille } : {}),
    ...(saisie.role_destinataire !== initiale.role_destinataire
      ? { role_destinataire: saisie.role_destinataire }
      : {}),
    ...(saisie.template !== initiale.template
      ? { template_drive_file_id: saisie.template || null }
      : {}),
  };
  const modifie = Object.keys(modifies).length > 0;
  const refusFamille = refusChamp(modification.error, "famille", RAISONS_FAMILLE);
  const refusTemplate = refusChamp(modification.error, "template_drive_file_id");

  useEffect(() => onModification(modifie), [modifie, onModification]);

  return (
    <div className="grid max-w-3xl gap-4">
      <div className="grid gap-3 sm:grid-cols-[8rem_minmax(0,1fr)]">
        <Field libelle="Code">
          {(id) => <Input id={id} value={type.code} disabled className="font-mono" />}
        </Field>
        <Field libelle="Libellé">
          {(id) => (
            <Input
              id={id}
              value={saisie.libelle}
              maxLength={200}
              onChange={(e) => setSaisie({ ...saisie, libelle: e.target.value })}
            />
          )}
        </Field>
      </div>

      <ChampsFamilleDestinataire
        famille={saisie.famille}
        role={saisie.role_destinataire}
        onFamille={(famille) => setSaisie({ ...saisie, famille })}
        onRole={(role_destinataire) => setSaisie({ ...saisie, role_destinataire })}
        erreurFamille={refusFamille}
      />

      {/* Une facture ne se génère pas : pas de template, sauf un reste à détacher. */}
      {(familleGenerable(saisie.famille) || saisie.template !== "") && (
        <ChampTemplate
          valeur={saisie.template}
          erreur={refusTemplate}
          onChanger={(template) => setSaisie({ ...saisie, template })}
        />
      )}

      <BarreEnregistrement
        modifie={modifie}
        incomplet={saisie.libelle.trim() === ""}
        mutation={modification}
        erreur={refusFamille === null && refusTemplate === null ? modification.error : null}
        onEnregistrer={() => modification.mutate({ id: type.id, corps: modifies })}
        onAnnuler={() => setSaisie(initiale)}
      />
    </div>
  );
}
