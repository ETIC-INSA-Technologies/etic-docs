import { useEffect, useState } from "react";
import { useModifierTypeDocument } from "../../hooks/useTypesDocument";
import { refusChamp } from "../../lib/erreurs";
import { TYPES_CONTRAT, parTypeContrat } from "../../lib/libelles";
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
import { ChampsTemplates } from "./ChampsTemplates";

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
  /** Un template par type de contrat, plutôt qu'un seul pour tous. */
  parContrat: boolean;
  /** Le template pour tous les contrats ; chaîne vide : aucun. Gardé quand on coche
   *  `parContrat`, pour le retrouver en décochant. */
  template: string;
  /** Le template de chaque type de contrat ; chaîne vide : aucun. */
  templates: Record<TypeContrat, string>;
}

function saisieDe(type: TypeDocument): Saisie {
  const template = type.template_drive_file_id ?? "";
  const parContrat = TYPES_CONTRAT.some((contrat) => type.templates_contrat[contrat]);
  return {
    libelle: type.libelle,
    famille: type.famille,
    role_destinataire: type.role_destinataire,
    parContrat,
    template,
    // Un type qui a les deux — un template, et celui d'un contrat qui le remplace — s'affiche
    // par contrat, chaque contrat avec le template qu'il retient : celui du type à défaut.
    templates: parTypeContrat(
      (contrat) => type.templates_contrat[contrat] || (parContrat ? template : ""),
    ),
  };
}

/** Le template que retiendra chaque contrat (`services/types_document.py::template_pour`). */
function retenus(saisie: Saisie): Record<TypeContrat, string> {
  return saisie.parContrat ? saisie.templates : parTypeContrat(() => saisie.template);
}

/**
 * Champs de template à envoyer : rien si chaque contrat retient le même template qu'avant —
 * cocher puis décocher la case n'est pas une modification, et un type qui a les deux sortes de
 * template ne les réécrit pas quand on ne fait que le renommer. Sinon, l'écart entre ce que
 * porte le type et la cible de la saisie : par contrat, pas de template pour tous, et
 * inversement.
 */
function templatesModifies(
  saisie: Saisie,
  type: TypeDocument,
): Pick<TypeDocumentMaj, "template_drive_file_id" | "templates_contrat"> {
  const avant = retenus(saisieDe(type));
  const apres = retenus(saisie);
  if (TYPES_CONTRAT.every((contrat) => avant[contrat] === apres[contrat])) return {};

  const template = saisie.parContrat ? null : saisie.template || null;
  const cible = parTypeContrat((contrat) =>
    saisie.parContrat ? saisie.templates[contrat] || null : null,
  );
  const contrats = TYPES_CONTRAT.filter(
    (contrat) => cible[contrat] !== (type.templates_contrat[contrat] || null),
  );
  return {
    ...(template !== (type.template_drive_file_id || null)
      ? { template_drive_file_id: template }
      : {}),
    ...(contrats.length > 0
      ? { templates_contrat: Object.fromEntries(contrats.map((c) => [c, cible[c]])) }
      : {}),
  };
}

/** Cocher reprend le template de tous dans chaque contrat, sauf à retrouver les templates par
 *  contrat d'avant le décochage (choisir un template pour tous les remplace) ; décocher reprend,
 *  à défaut de template pour tous, le premier template d'un contrat. */
function basculer(saisie: Saisie, parContrat: boolean): Saisie {
  if (parContrat) {
    const vides = TYPES_CONTRAT.every((contrat) => saisie.templates[contrat] === "");
    return {
      ...saisie,
      parContrat,
      templates: vides ? parTypeContrat(() => saisie.template) : saisie.templates,
    };
  }
  const premier = TYPES_CONTRAT.map((contrat) => saisie.templates[contrat]).find(Boolean) ?? "";
  return { ...saisie, parContrat, template: saisie.template || premier };
}

/**
 * Informations d'un type : libellé, famille, destinataire par défaut, template — un seul pour
 * tous les contrats, ou un par type de contrat de la transaction (`ChampsTemplates`). Le code
 * est figé après création — le changer romprait la lecture des documents déjà classés ; la
 * famille d'un type de référence l'est aussi, fixée par sa nature.
 *
 * Seuls les champs modifiés partent au serveur : un `PATCH` qui renverrait le template
 * inchangé le ferait revérifier dans le Drive, et échouerait si Google ne répond pas alors
 * qu'on ne voulait que renommer le type. Enregistrer « par contrat » un type qui avait aussi un
 * template pour tous écrit ce dernier dans chaque contrat qui le retenait, et le retire.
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

  const modifies: TypeDocumentMaj = {
    ...(saisie.libelle.trim() !== initiale.libelle ? { libelle: saisie.libelle.trim() } : {}),
    ...(saisie.famille !== initiale.famille ? { famille: saisie.famille } : {}),
    ...(saisie.role_destinataire !== initiale.role_destinataire
      ? { role_destinataire: saisie.role_destinataire }
      : {}),
    ...templatesModifies(saisie, type),
  };
  const modifie = Object.keys(modifies).length > 0;
  const refusFamille = refusChamp(modification.error, "famille", RAISONS_FAMILLE);
  const refusTemplate = refusChamp(modification.error, "template_drive_file_id");
  const refusContrat = parTypeContrat((contrat) =>
    refusChamp(modification.error, `templates_contrat.${contrat}`),
  );
  // Seuls les refus d'un champ affiché : celui de l'autre mode tombe dans la barre.
  const refusAffiche = [
    refusFamille,
    ...(saisie.parContrat ? Object.values(refusContrat) : [refusTemplate]),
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
      {(generable || Object.values(retenus(saisie)).some(Boolean)) && (
        <ChampsTemplates
          parContrat={saisie.parContrat}
          template={saisie.template}
          templates={saisie.templates}
          erreur={refusTemplate}
          erreursContrat={refusContrat}
          remplaceParContrat={initiale.parContrat && !saisie.parContrat}
          onParContrat={(parContrat) => setSaisie(basculer(saisie, parContrat))}
          onTemplate={(template) =>
            setSaisie({ ...saisie, template, templates: parTypeContrat(() => template) })
          }
          onTemplateContrat={(contrat, valeur) =>
            setSaisie({ ...saisie, templates: { ...saisie.templates, [contrat]: valeur } })
          }
        />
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
