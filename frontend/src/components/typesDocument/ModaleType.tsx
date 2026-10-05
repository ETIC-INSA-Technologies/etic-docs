import { useState } from "react";
import {
  useCreerTypeDocument,
  useModifierTypeDocument,
  useTemplatesDrive,
} from "../../hooks/useTypesDocument";
import {
  FAMILLES_DOCUMENT,
  ROLES_DESTINATAIRE,
  libelleFamille,
  libelleRole,
} from "../../lib/libelles";
import { grouperTemplates } from "../../lib/typesDocument";
import type { FamilleDocument, RoleDestinataire, TypeDocument } from "../../types/api";
import { Button } from "../Button";
import { ErrorState } from "../ErrorState";
import { Field, Input, Select } from "../Field";
import { Modal } from "../Modal";

/** Formulaire de type, partagé par la création et la modification. */
interface SaisieType {
  code: string;
  libelle: string;
  famille: FamilleDocument;
  role_destinataire: RoleDestinataire;
  template_drive_file_id: string;
}

/** Saisie de départ : vide pour une création, les valeurs du type pour une modification. */
function saisieInitiale(type: TypeDocument | null): SaisieType {
  if (type === null) {
    return {
      code: "",
      libelle: "",
      famille: "contractuel",
      role_destinataire: "signataire",
      template_drive_file_id: "",
    };
  }
  return {
    code: type.code,
    libelle: type.libelle,
    famille: type.famille,
    role_destinataire: type.role_destinataire,
    template_drive_file_id: type.template_drive_file_id ?? "",
  };
}

/**
 * Création et modification partagent le même formulaire : les champs sont les
 * mêmes, seul `code` est figé après création (le changer romprait la lecture des
 * documents déjà classés — il est d'ailleurs absent du schéma de modification).
 */
export function ModaleType({
  type,
  onFermer,
}: {
  type: TypeDocument | null;
  onFermer: () => void;
}) {
  const creation = useCreerTypeDocument();
  const modification = useModifierTypeDocument();
  const mutation = type === null ? creation : modification;

  const [saisie, setSaisie] = useState(() => saisieInitiale(type));

  const complet = saisie.libelle.trim() !== "" && (type !== null || saisie.code.trim() !== "");

  function enregistrer() {
    // Le template est facultatif : une chaîne vide vaut « aucun template », donc
    // `null` au contrat — et non la chaîne vide, que le backend stockerait.
    const template = saisie.template_drive_file_id || null;
    if (type === null) {
      creation.mutate(
        {
          code: saisie.code.trim(),
          libelle: saisie.libelle.trim(),
          famille: saisie.famille,
          role_destinataire: saisie.role_destinataire,
          template_drive_file_id: template,
        },
        { onSuccess: onFermer },
      );
    } else {
      modification.mutate(
        {
          id: type.id,
          corps: {
            libelle: saisie.libelle.trim(),
            famille: saisie.famille,
            role_destinataire: saisie.role_destinataire,
            // Le template n'est envoyé que s'il CHANGE : un `PATCH` distingue « je ne parle
            // pas du template » de « je le détache » (`null`). C'est ce qui permet de
            // renommer un type quand le Drive ne répond pas — le serveur ne revérifie alors
            // rien — et ce qui garantit qu'un template disparu du Drive n'est jamais effacé
            // par une modification qui ne le visait pas.
            ...(template === type.template_drive_file_id
              ? {}
              : { template_drive_file_id: template }),
          },
        },
        { onSuccess: onFermer },
      );
    }
  }

  return (
    <Modal
      titre={type === null ? "Nouveau type de document" : `Modifier le type ${type.code}`}
      description="Le code identifie le type dans l'explorateur et la carte HubSpot ; il n'est plus modifiable après création."
      onFermer={onFermer}
      actions={
        <>
          <Button variante="secondaire" onClick={onFermer}>
            Annuler
          </Button>
          <Button
            variante="primaire"
            disabled={!complet || mutation.isPending}
            onClick={enregistrer}
          >
            {mutation.isPending ? "Enregistrement…" : "Enregistrer"}
          </Button>
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field libelle="Code" indice="Court, en majuscules : CE, CC, BC, FA…">
          {(id) => (
            <Input
              id={id}
              value={saisie.code}
              maxLength={20}
              disabled={type !== null}
              onChange={(e) => setSaisie({ ...saisie, code: e.target.value })}
            />
          )}
        </Field>

        <Field libelle="Libellé affiché">
          {(id) => (
            <Input
              id={id}
              value={saisie.libelle}
              maxLength={200}
              onChange={(e) => setSaisie({ ...saisie, libelle: e.target.value })}
            />
          )}
        </Field>

        <Field libelle="Famille" indice="Détermine la section de la carte HubSpot.">
          {(id) => (
            <Select
              id={id}
              value={saisie.famille}
              onChange={(e) =>
                setSaisie({ ...saisie, famille: e.target.value as FamilleDocument })
              }
            >
              {FAMILLES_DOCUMENT.map((famille) => (
                <option key={famille} value={famille}>
                  {libelleFamille(famille)}
                </option>
              ))}
            </Select>
          )}
        </Field>

        <Field libelle="Rôle destinataire par défaut">
          {(id) => (
            <Select
              id={id}
              value={saisie.role_destinataire}
              onChange={(e) =>
                setSaisie({ ...saisie, role_destinataire: e.target.value as RoleDestinataire })
              }
            >
              {ROLES_DESTINATAIRE.map((role) => (
                <option key={role} value={role}>
                  {libelleRole(role)}
                </option>
              ))}
            </Select>
          )}
        </Field>

        <div className="sm:col-span-2">
          <ChampTemplate
            valeur={saisie.template_drive_file_id}
            onChanger={(valeur) => setSaisie({ ...saisie, template_drive_file_id: valeur })}
          />
        </div>
      </div>

      {mutation.error && (
        <div className="mt-3">
          <ErrorState erreur={mutation.error} compact />
        </div>
      )}
    </Modal>
  );
}

/**
 * Template Drive d'un type : CHOISI dans la liste des Google Docs et Google Slides de
 * « ETIC Docs/Templates » (ADM-03, §8.3), jamais saisi.
 *
 * Aucun champ de saisie libre, même en secours : un identifiant tapé à la main est exactement
 * ce que l'exigence supprime. Il ne se vérifie qu'à l'enregistrement, quand il n'est pas
 * découvert invalide bien plus tard, au refus d'une génération. Quand le Drive ne répond pas,
 * l'écran ne propose donc PAS de le taper : il le dit, garde l'association en place et laisse
 * le reste du formulaire s'enregistrer — un libellé se corrige sans Google.
 *
 * Un template associé qui n'est plus dans la liste (fichier déplacé, mis à la corbeille ou
 * supprimé) reste sélectionné et signalé comme introuvable. Le faire disparaître du menu
 * l'effacerait au premier enregistrement, en silence.
 */
function ChampTemplate({
  valeur,
  onChanger,
}: {
  valeur: string;
  onChanger: (valeur: string) => void;
}) {
  const templates = useTemplatesDrive();
  const liste = templates.data;
  const disparu = valeur !== "" && liste !== undefined && !liste.some((t) => t.drive_file_id === valeur);

  // Drive injoignable : l'écran reste utilisable, sans choix de template et sans saisie.
  if (templates.error) {
    return (
      <div className="rounded-md border border-line px-3 py-3">
        <p className="text-xs font-medium text-muted">Template Drive</p>
        <p className="mt-1 text-sm text-ink">
          {valeur === ""
            ? "La liste des templates est indisponible : enregistrez le type sans template, puis associez-en un quand le Drive répondra."
            : "La liste des templates est indisponible : le template déjà associé est conservé, et le reste du formulaire s'enregistre normalement."}
        </p>
        <div className="mt-2">
          <ErrorState
            erreur={templates.error}
            compact
            onReessayer={() => void templates.refetch()}
          />
        </div>
      </div>
    );
  }

  const indice = disparu
    ? "Le template associé n'est plus dans le dossier Templates du Drive : choisissez-en un autre, sinon aucun document de ce type ne pourra être généré."
    : liste?.length === 0
      ? "Aucun template n'a encore été déposé dans le dossier Templates du Drive ETIC Docs."
      : "Google Docs ou Google Slides déposé dans le dossier Templates du Drive ETIC Docs. Sans template, aucun document de ce type ne se génère.";

  return (
    <Field libelle="Template Drive" indice={indice}>
      {(id) => (
        <Select
          id={id}
          value={valeur}
          disabled={templates.isPending}
          aria-invalid={disparu || undefined}
          onChange={(e) => onChanger(e.target.value)}
        >
          <option value="">Aucun template</option>
          {grouperTemplates(liste ?? []).map((groupe) => (
            <optgroup key={groupe.cle} label={groupe.libelle}>
              {groupe.elements.map((template) => (
                <option key={template.drive_file_id} value={template.drive_file_id}>
                  {template.nom}
                </option>
              ))}
            </optgroup>
          ))}
          {/* Le template associé garde son option tant que la liste n'est pas là : sans
              elle, afficher « Aucun template » serait un mensonge le temps d'un appel. */}
          {templates.isPending && valeur !== "" && (
            <option value={valeur}>Template associé…</option>
          )}
          {disparu && <option value={valeur}>{valeur} (template introuvable)</option>}
        </Select>
      )}
    </Field>
  );
}
