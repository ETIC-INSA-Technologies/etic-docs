import { useState } from "react";
import {
  useCreerTypeDocument,
  useModifierTypeDocument,
  useRemplacerParents,
  useTemplatesDrive,
  useTypesDocument,
} from "../../hooks/useTypesDocument";
import { refusChamp } from "../../lib/erreurs";
import {
  FAMILLES_DOCUMENT,
  ROLES_DESTINATAIRE,
  libelleFamille,
  libelleRole,
} from "../../lib/libelles";
import { estTypeAvenant, grouperTemplates } from "../../lib/typesDocument";
import type { FamilleDocument, RoleDestinataire, TypeDocument } from "../../types/api";
import { Button } from "../Button";
import { ErrorState } from "../ErrorState";
import { Field, Input, Select } from "../Field";
import { Modal } from "../Modal";

/** `details.raison` des conflits (409) qui tiennent aux liens d'avenant : le type reçoit déjà
 *  des avenants, ou un lien retiré est employé par un document rattaché. */
const RAISONS_LIENS = ["lien_type_deja_parent", "lien_utilise"] as const;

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
  const liens = useRemplacerParents();
  const mutation = type === null ? creation : modification;

  const [saisie, setSaisie] = useState(() => saisieInitiale(type));
  const [parents, setParents] = useState<number[]>(() => type?.types_parents_ids ?? []);

  const complet = saisie.libelle.trim() !== "" && (type !== null || saisie.code.trim() !== "");
  const enCours = mutation.isPending || liens.isPending;
  const refusLiens = refusChamp(liens.error, "type_parent_ids", RAISONS_LIENS);

  /** Les liens ne partent que s'ils ont changé : renvoyer les mêmes ferait revérifier au
   *  serveur des documents déjà rattachés, pour rien. */
  function enregistrerLiens(id: number, initiaux: readonly number[]) {
    const inchanges =
      parents.length === initiaux.length && parents.every((parent) => initiaux.includes(parent));
    if (inchanges) onFermer();
    else liens.mutate({ id, typeParentIds: parents }, { onSuccess: onFermer });
  }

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
        { onSuccess: () => enregistrerLiens(type.id, type.types_parents_ids ?? []) },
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
          <Button variante="primaire" disabled={!complet || enCours} onClick={enregistrer}>
            {enCours ? "Enregistrement…" : "Enregistrer"}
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

        {/* Les liens se règlent sur un type existant : leur route désigne le type. */}
        {type !== null && (
          <div className="sm:col-span-2">
            <ChampParents
              type={type}
              valeur={parents}
              onChanger={setParents}
              refus={refusLiens}
            />
          </div>
        )}
      </div>

      {mutation.error && (
        <div className="mt-3">
          <ErrorState erreur={mutation.error} compact />
        </div>
      )}
      {liens.error && refusLiens === null && (
        <div className="mt-3">
          <ErrorState erreur={liens.error} compact />
        </div>
      )}
    </Modal>
  );
}

/**
 * Types que ce type complète : cochés, il devient un avenant, proposé sur leurs documents
 * signés (§5.3). Un type qui est lui-même un avenant n'est pas proposé — un avenant complète
 * le document d'origine —, sauf s'il est déjà coché, pour pouvoir le décocher. Les autres
 * incompatibilités (famille, liens employés) sont tranchées par le serveur, dont le refus
 * s'affiche sous le champ.
 */
function ChampParents({
  type,
  valeur,
  onChanger,
  refus,
}: {
  type: TypeDocument;
  valeur: number[];
  onChanger: (valeur: number[]) => void;
  refus: string | null;
}) {
  const types = useTypesDocument();
  const options = (types.data ?? []).filter(
    (autre) => autre.id !== type.id && (!estTypeAvenant(autre) || valeur.includes(autre.id)),
  );

  function basculer(id: number) {
    onChanger(valeur.includes(id) ? valeur.filter((parent) => parent !== id) : [...valeur, id]);
  }

  return (
    <fieldset aria-describedby={refus ? `refus-parents-${type.id}` : undefined}>
      <legend className="mb-1 block text-xs font-medium text-muted">Avenant de</legend>
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        {options.map((option) => (
          <label key={option.id} className="inline-flex items-center gap-1.5 text-sm text-ink">
            <input
              type="checkbox"
              checked={valeur.includes(option.id)}
              onChange={() => basculer(option.id)}
            />
            <span className="font-mono">{option.code}</span>
            <span className="text-muted">{option.libelle}</span>
          </label>
        ))}
      </div>
      {refus && (
        <p id={`refus-parents-${type.id}`} role="alert" className="mt-1 text-xs text-danger">
          {refus}
        </p>
      )}
    </fieldset>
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
