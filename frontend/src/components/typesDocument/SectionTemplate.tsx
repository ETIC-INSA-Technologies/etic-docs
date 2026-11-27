import { useId } from "react";
import {
  ExternalLink,
  Field,
  FieldContent,
  FieldLabel,
  FieldTitle,
  FormField,
  RadioGroup,
  RadioGroupItem,
  SectionCard,
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "@etic-insa/ui";
import { useTemplatesDrive } from "../../hooks/useTypesDocument";
import { TYPES_CONTRAT, libelleTypeContrat } from "../../lib/libelles";
import type { SaisieType } from "../../lib/saisieType";
import { grouperTemplates } from "../../lib/typesDocument";
import type { TypeContrat } from "../../types/api";

/** Identifiant de la section, que l'état du type rejoint pour faire choisir un template. */
export const ID_SECTION_TEMPLATE = "template";

/** Largeur commune au choix du mode et au champ du template unique, pour qu'ils s'alignent. */
const LARGEUR_CHOIX = "max-w-xl";

/**
 * Template Drive d'un type, CHOISI dans la liste des Google Docs et Google Slides du dossier
 * Templates, jamais saisi : un identifiant tapé à la main ne se vérifierait qu'à
 * l'enregistrement, ou pire, à la première génération.
 *
 * Un template associé qui n'est plus dans la liste reste sélectionné et signalé : le faire
 * disparaître du menu l'effacerait au premier enregistrement, en silence.
 */
function ChampTemplate({
  valeur,
  onChanger,
  erreur,
  libelle,
  libelleVide,
}: {
  valeur: string;
  onChanger: (valeur: string) => void;
  erreur?: string | null;
  /** « Template pour tous les contrats », ou un contrat : « Bon de commande (BC) ». */
  libelle: string;
  /** Option « pas de template » : dit ce que ce choix donne. */
  libelleVide: string;
}) {
  const liste = useTemplatesDrive().data;
  const choisi = valeur === "" ? undefined : liste?.find((t) => t.drive_file_id === valeur);
  const disparu = valeur !== "" && liste !== undefined && choisi === undefined;
  const indice = disparu
    ? "Ce template n'est plus dans le dossier Templates du Drive : choisissez-en un autre."
    : liste?.length === 0
      ? "Aucun template n'a été déposé dans le dossier Templates du Drive."
      : undefined;
  const groupes = grouperTemplates(liste ?? []);
  // Les libellés que `SelectValue` affiche pour la valeur choisie.
  const options = [
    { value: "", label: libelleVide },
    ...groupes.flatMap((groupe) =>
      groupe.elements.map((template) => ({ value: template.drive_file_id, label: template.nom })),
    ),
    ...(liste === undefined && valeur !== "" ? [{ value: valeur, label: "Template associé…" }] : []),
    ...(disparu ? [{ value: valeur, label: "Template introuvable" }] : []),
  ];

  return (
    <div className="flex flex-col gap-1.5">
      <Select
        items={options}
        value={valeur}
        // Sans la liste (en lecture, ou injoignable : l'état du type le dit), le choix attend.
        disabled={liste === undefined}
        onValueChange={(choisi) => onChanger(choisi ?? "")}
      >
        <FormField libelle={libelle} erreur={erreur ?? (disparu ? indice : undefined)}>
          <SelectTrigger className="w-full">
            <SelectValue placeholder={libelleVide} />
          </SelectTrigger>
        </FormField>
        <SelectContent>
          <SelectItem value="">{libelleVide}</SelectItem>
          {groupes.map((groupe) => (
            <SelectGroup key={groupe.cle}>
              <SelectLabel>{groupe.libelle}</SelectLabel>
              {groupe.elements.map((template) => (
                <SelectItem key={template.drive_file_id} value={template.drive_file_id}>
                  {template.nom}
                </SelectItem>
              ))}
            </SelectGroup>
          ))}
          {/* Le template associé garde son option tant que la liste n'est pas là. */}
          {liste === undefined && valeur !== "" && (
            <SelectItem value={valeur}>Template associé…</SelectItem>
          )}
          {disparu && <SelectItem value={valeur}>Template introuvable</SelectItem>}
        </SelectContent>
      </Select>
      {!disparu && indice && <p className="text-sm text-muted-foreground">{indice}</p>}
      {/* Le template choisi, à relire ou retoucher dans le Drive avant d'enregistrer. */}
      {choisi && (
        <ExternalLink href={choisi.lien_drive} className="self-start">
          Ouvrir le template
          {/* Plusieurs liens par contrat : chacun dit lequel il ouvre. */}
          <span className="sr-only">, {libelle}</span>
        </ExternalLink>
      )}
    </div>
  );
}

/**
 * Template d'un type : un seul pour tous les contrats, ou un par type de contrat de la
 * transaction (CE, CC, BC). L'écran ne montre que les sélecteurs du choix retenu, et chacun dit
 * ce que donne son choix : un contrat sans template est un contrat où le type n'est pas proposé
 * à la génération. Sans la liste du Drive, le choix reste figé : basculer changerait des
 * templates que l'écran ne montre pas.
 */
export function SectionTemplate({
  saisie,
  onParContrat,
  onTemplate,
  onTemplateContrat,
  refusTemplate,
  refusContrat,
}: {
  saisie: SaisieType;
  onParContrat: (parContrat: boolean) => void;
  onTemplate: (template: string) => void;
  onTemplateContrat: (contrat: TypeContrat, template: string) => void;
  refusTemplate: string | null;
  refusContrat: Record<TypeContrat, string | null>;
}) {
  const liste = useTemplatesDrive();
  // Une liste déjà lue reste proposée quand sa relecture échoue.
  const indisponible = liste.error !== null && liste.data === undefined;
  const prefixe = useId();
  const modes = [
    { valeur: "tous", libelle: "Un template pour tous les contrats" },
    { valeur: "contrat", libelle: "Un template par type de contrat" },
  ];

  return (
    // L'ancre englobe le titre : la page qui y mène le laisse visible.
    <div id={ID_SECTION_TEMPLATE} className="scroll-mt-4">
    <SectionCard titre="Template">
      <div className="flex flex-col gap-5">
        <RadioGroup
          aria-label="Choix du template"
          value={saisie.parContrat ? "contrat" : "tous"}
          disabled={indisponible}
          onValueChange={(valeur) => onParContrat(valeur === "contrat")}
          className={`grid gap-2 sm:grid-cols-2 ${LARGEUR_CHOIX}`}
        >
          {modes.map((mode) => (
            <FieldLabel key={mode.valeur} htmlFor={`${prefixe}-${mode.valeur}`}>
              <Field orientation="horizontal">
                <RadioGroupItem value={mode.valeur} id={`${prefixe}-${mode.valeur}`} />
                <FieldContent>
                  <FieldTitle>{mode.libelle}</FieldTitle>
                </FieldContent>
              </Field>
            </FieldLabel>
          ))}
        </RadioGroup>

        {/* Liste injoignable : les choix restent à l'écran, figés, sans redire l'échec — l'état
            du type le dit, avec « Réessayer » (R16). */}
        {saisie.parContrat ? (
          <div className="grid gap-5 sm:grid-cols-3">
            {TYPES_CONTRAT.map((contrat) => (
              <ChampTemplate
                key={contrat}
                libelle={`${libelleTypeContrat(contrat)} (${contrat})`}
                libelleVide="Aucun - type non proposé pour ce contrat"
                valeur={saisie.templates[contrat]}
                erreur={refusContrat[contrat]}
                onChanger={(valeur) => onTemplateContrat(contrat, valeur)}
              />
            ))}
          </div>
        ) : (
          <div className={LARGEUR_CHOIX}>
            <ChampTemplate
              libelle="Template pour tous les contrats"
              libelleVide="Aucun - type non proposé à la génération"
              valeur={saisie.template}
              erreur={refusTemplate}
              onChanger={onTemplate}
            />
          </div>
        )}
      </div>
    </SectionCard>
    </div>
  );
}
