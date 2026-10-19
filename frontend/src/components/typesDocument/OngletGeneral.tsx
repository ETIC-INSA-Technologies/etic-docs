import { useEffect, useState } from "react";
import { useModifierTypeDocument } from "../../hooks/useTypesDocument";
import { refusChamp } from "../../lib/erreurs";
import { TYPES_CONTRAT } from "../../lib/libelles";
import { familleGenerable } from "../../lib/typesDocument";
import type {
  FamilleDocument,
  RoleDestinataire,
  TypeContrat,
  TypeDocument,
  TypeDocumentMaj,
} from "../../types/api";
import { Field, Input } from "../Field";
import { BarreEnregistrement } from "./BarreEnregistrement";
import { ChampsFamilleDestinataire } from "./ChampsFamilleDestinataire";
import { ChampTemplate } from "./ChampTemplate";

/** `details.raison` des refus (409) qui tiennent à la famille : documents classés, liens
 *  d'avenant, balises d'intervenant, type de référence. */
const RAISONS_FAMILLE = [
  "famille_type_utilise",
  "famille_type_lie",
  "balises_hors_famille",
  "famille_type_reference",
];

interface Saisie {
  libelle: string;
  famille: FamilleDocument;
  role_destinataire: RoleDestinataire;
  template: string;
  /** Template propre à chaque type de contrat ; chaîne vide : aucun. */
  templates: Record<TypeContrat, string>;
}

function saisieDe(type: TypeDocument): Saisie {
  return {
    libelle: type.libelle,
    famille: type.famille,
    role_destinataire: type.role_destinataire,
    template: type.template_drive_file_id ?? "",
    templates: Object.fromEntries(
      TYPES_CONTRAT.map((contrat) => [contrat, type.templates_contrat[contrat] ?? ""]),
    ) as Record<TypeContrat, string>,
  };
}

/** Templates par contrat modifiés : `null` retire celui d'un contrat. */
function templatesModifies(saisie: Saisie, initiale: Saisie): TypeDocumentMaj["templates_contrat"] {
  const modifies = TYPES_CONTRAT.filter(
    (contrat) => saisie.templates[contrat] !== initiale.templates[contrat],
  );
  if (modifies.length === 0) return undefined;
  return Object.fromEntries(
    modifies.map((contrat) => [contrat, saisie.templates[contrat] || null]),
  );
}

/**
 * Informations d'un type : libellé, famille, destinataire par défaut, template — et, en plus, un
 * template par type de contrat d'étude, retenu pour une étude sous ce contrat. Le code est figé
 * après création — le changer romprait la lecture des documents déjà classés ; la famille d'un
 * type de référence l'est aussi, fixée par sa nature.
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

  const templatesContrat = templatesModifies(saisie, initiale);
  const modifies: TypeDocumentMaj = {
    ...(saisie.libelle.trim() !== initiale.libelle ? { libelle: saisie.libelle.trim() } : {}),
    ...(saisie.famille !== initiale.famille ? { famille: saisie.famille } : {}),
    ...(saisie.role_destinataire !== initiale.role_destinataire
      ? { role_destinataire: saisie.role_destinataire }
      : {}),
    ...(saisie.template !== initiale.template
      ? { template_drive_file_id: saisie.template || null }
      : {}),
    ...(templatesContrat ? { templates_contrat: templatesContrat } : {}),
  };
  const modifie = Object.keys(modifies).length > 0;
  const refusFamille = refusChamp(modification.error, "famille", RAISONS_FAMILLE);
  const refusTemplate = refusChamp(modification.error, "template_drive_file_id");
  const refusContrat = Object.fromEntries(
    TYPES_CONTRAT.map((contrat) => [
      contrat,
      refusChamp(modification.error, `templates_contrat.${contrat}`),
    ]),
  ) as Record<TypeContrat, string | null>;
  const refusAffiche = [
    refusFamille,
    refusTemplate,
    ...TYPES_CONTRAT.map((contrat) => refusContrat[contrat]),
  ].some((refus) => refus !== null);
  const generable = familleGenerable(saisie.famille);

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
        familleFigee={type.reference}
      />

      {/* Une facture ne se génère pas : pas de template, sauf un reste à détacher. */}
      {(generable || saisie.template !== "") && (
        <ChampTemplate
          valeur={saisie.template}
          erreur={refusTemplate}
          onChanger={(template) => setSaisie({ ...saisie, template })}
        />
      )}
      {TYPES_CONTRAT.filter((contrat) => generable || saisie.templates[contrat] !== "").map(
        (contrat) => (
          <ChampTemplate
            key={contrat}
            libelle={`Template pour une étude sous ${contrat}`}
            valeur={saisie.templates[contrat]}
            erreur={refusContrat[contrat]}
            onChanger={(valeur) =>
              setSaisie({ ...saisie, templates: { ...saisie.templates, [contrat]: valeur } })
            }
          />
        ),
      )}

      <BarreEnregistrement
        modifie={modifie}
        incomplet={saisie.libelle.trim() === ""}
        mutation={modification}
        erreur={refusAffiche ? null : modification.error}
        onEnregistrer={() => modification.mutate({ id: type.id, corps: modifies })}
        onAnnuler={() => setSaisie(initiale)}
      />
    </div>
  );
}
