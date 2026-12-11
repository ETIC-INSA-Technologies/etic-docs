import { Fragment, useEffect, useState, type ReactNode } from "react";
import {
  Button,
  Checkbox,
  ErrorBanner,
  Field,
  FieldLabel,
  FieldLegend,
  FieldSet,
  FormField,
  Input,
  SelectField,
  SubSection,
  Textarea,
  TooltipButton,
  UnitInput,
  formaterMontant,
} from "@etic-insa/ui";
import { ArrowDownIcon, ArrowUpIcon, PlusIcon, Trash2Icon } from "lucide-react";
import { useNomContact } from "../../hooks/useEtudes";
import {
  LIBELLES_STATUT_PHASE,
  basculerPhase,
  corrections,
  deplacer,
  erreursLivrable,
  erreursPhase,
  nonRattache,
  nouveauLivrable,
  nouvelElementClient,
  nouvellePhase,
  phaseDuLivrable,
  renumeroter,
  resteARepartir,
  saisiesInitiales,
  type CibleCorrection,
  type ElementClientSaisi,
  type ElementClientServi,
  type LivrableSaisi,
  type LivrableServi,
  type PhaseSaisie,
  type PhaseServie,
  type PrixJehCorrigeable,
  type StatutPhase,
} from "../../lib/corrections";
import type { CorrectionsEcriture, OptionPhase } from "../../types/api";

/** Largeur d'un champ de quelques chiffres suivis de leur unité (« 30 JEH »). */
const CHIFFRE_COURT = "w-28";

const OPTIONS_STATUT = (Object.keys(LIBELLES_STATUT_PHASE) as StatutPhase[]).map((statut) => ({
  valeur: statut,
  libelle: LIBELLES_STATUT_PHASE[statut],
}));

/**
 * GEN-17 — éditeur des phases et des livrables, partagé par la page de génération et par le
 * résultat d'une analyse de phasage prête (PHA-06).
 *
 *   • **phases** (`phases` non nul) : titre, description, facturée / offerte / en option, JEH,
 *     semaines, et la répartition de leurs JEH quand plusieurs intervenants se les partagent ;
 *     une phase se corrige à sa place, sauf avec `phasesModulables` (le résultat d'une
 *     analyse) : ajouter, retirer — les rattachements suivent la renumérotation ;
 *   • **livrables** (`livrables` non nul) : nom, format, fonctionnalités, utilisation,
 *     ressources, limites et phase de rattachement ; ajouter, retirer, réordonner.
 *     L'identifiant d'un livrable n'est jamais affiché : il repart tel quel ;
 *   • **éléments à fournir par le client** (`elementsClient` non nul) : mêmes champs texte, sans
 *     les limites, et les phases où chacun est nécessaire, au moins une (GEN-16) ; ajouter,
 *     retirer, réordonner.
 *
 * `repartitionStricte` : une phase qui ne tombe pas juste empêche l'envoi (l'analyse, PHA-05) ;
 * sinon elle est seulement signalée — la correction s'enregistre, et la génération est refusée
 * tant que la répartition ne tombe pas juste (MET-10).
 */
export function EditeurCorrections({
  phases,
  livrables,
  elementsClient = null,
  optionsPhases,
  intervenants,
  repartitionStricte,
  phasesModulables = false,
  prixJeh = null,
  cible,
  phasesAReprendre = [],
  avertissement,
  libelleEnregistrer,
  occupe,
  erreur,
  onEnregistrer,
  onAnnuler,
  onModification,
}: {
  phases: readonly PhaseServie[] | null;
  livrables: readonly LivrableServi[] | null;
  elementsClient?: readonly ElementClientServi[] | null;
  /** Phases auxquelles rattacher un livrable ou un élément, quand l'éditeur ne corrige pas les
   *  phases. */
  optionsPhases: readonly OptionPhase[];
  intervenants: readonly string[];
  repartitionStricte: boolean;
  /** Les phases s'ajoutent et se retirent (le résultat d'une analyse) ; sinon, à leur place. */
  phasesModulables?: boolean;
  /** Le prix du JEH se corrige (le résultat d'une analyse, PHA-04) : prix par défaut et phases
   *  qui le reçoivent. Absent : pas de champ de prix. */
  prixJeh?: PrixJehCorrigeable | null;
  /** Ne montre que la liste visée — et, avec un rang, que cet élément (une ligne « À
   *  compléter », « Rattacher aux phases ») : le reste part tel quel avec sa liste, et ne retient
   *  pas l'envoi. Absente : tout l'éditeur. */
  cible?: CibleCorrection;
  /** Numéros des phases qu'une incohérence envoie reprendre : leur répartition est signalée à
   *  reprendre, même quand l'éditeur ne voit pas l'écart (un intervenant cité deux fois). */
  phasesAReprendre?: readonly number[];
  /** L'avertissement bref qui précède l'écriture. */
  avertissement: ReactNode;
  libelleEnregistrer: string;
  occupe: boolean;
  erreur: unknown;
  onEnregistrer: (corps: CorrectionsEcriture) => void;
  onAnnuler: () => void;
  /** La saisie s'écarte de celle de l'ouverture (`true`), ou y revient : pour une garde de
   *  navigation. */
  onModification?: (modifie: boolean) => void;
}) {
  const [depart] = useState(() =>
    saisiesInitiales(phases, livrables, elementsClient, intervenants, phasesModulables, prixJeh),
  );
  const [saisiePhases, setSaisiePhases] = useState<PhaseSaisie[] | null>(depart.phases);
  const [saisieLivrables, setSaisieLivrables] = useState<LivrableSaisi[] | null>(
    depart.livrables,
  );
  const [saisieElements, setSaisieElements] = useState<ElementClientSaisi[] | null>(
    depart.elements,
  );

  // Chaque geste remplace une liste : tant qu'aucune ne l'a été, rien n'est modifié.
  const modifie =
    saisiePhases !== depart.phases ||
    saisieLivrables !== depart.livrables ||
    saisieElements !== depart.elements;
  useEffect(() => {
    onModification?.(modifie);
  }, [modifie, onModification]);

  // Une phase renommée dans l'éditeur se propose aussitôt au rattachement des livrables.
  const phasesRattachables: OptionPhase[] = saisiePhases?.map((phase) => ({
    numero: phase.numero,
    titre: phase.titre,
  })) ?? [...optionsPhases];

  // Vrai pour une liste montrée : toutes sans cible, la seule visée avec.
  const ciblee = (type: CibleCorrection["type"]) => cible === undefined || cible.type === type;
  // Un élément seul : ni ajout, ni retrait de phase, ni ordre.
  const ouvert = cible === undefined || cible.rang === null;
  const dansLaCible = (rang: number) => ouvert || cible?.rang === rang;
  // La cible borne aussi le contrôle : un élément qu'on ne montre pas ne retient pas l'envoi.
  const montre = (type: CibleCorrection["type"], rang: number) =>
    ciblee(type) && dansLaCible(rang);
  const invalide =
    (saisiePhases ?? []).some(
      (phase, rang) =>
        montre("phase", rang) &&
        (erreursPhase(phase).length > 0 ||
          (repartitionStricte && resteARepartir(phase, intervenants) !== null)),
    ) ||
    (saisieLivrables ?? []).some(
      (livrable, rang) => montre("livrable", rang) && erreursLivrable(livrable).length > 0,
    ) ||
    (saisieElements ?? []).some(
      (element, rang) => montre("element_client", rang) && erreursLivrable(element).length > 0,
    );

  function modifierPhase(rang: number, champs: Partial<PhaseSaisie>) {
    setSaisiePhases((avant) =>
      avant === null
        ? avant
        : avant.map((phase, r) => (r === rang ? { ...phase, ...champs } : phase)),
    );
  }

  function retirerPhase(rang: number) {
    if (saisiePhases === null) return;
    const suite = renumeroter(
      saisiePhases.filter((_, r) => r !== rang),
      saisieLivrables,
      saisieElements,
    );
    setSaisiePhases(suite.phases);
    setSaisieLivrables(suite.livrables);
    setSaisieElements(suite.elements);
  }

  return (
    <div className="flex flex-col gap-6">
      {saisiePhases !== null && ciblee("phase") && (
        <SubSection titre="Phases" className="gap-3">
          {saisiePhases.map((phase, rang) =>
            !dansLaCible(rang) ? null : (
              <EditeurPhase
                key={phase.cle}
                phase={phase}
                intervenants={intervenants}
                prix={prixJeh}
                // Le numéro servi : celui de la phase telle que l'incohérence l'a lue.
                aReprendre={phase.origine !== null && phasesAReprendre.includes(phase.origine)}
                occupe={occupe}
                onModifier={(champs) => modifierPhase(rang, champs)}
                // La dernière phase ne se retire pas : un phasage sans phase n'en est pas un.
                onRetirer={
                  phasesModulables && ouvert && saisiePhases.length > 1
                    ? () => retirerPhase(rang)
                    : undefined
                }
              />
            ),
          )}
          {phasesModulables && ouvert && (
            <BoutonAjouter
              occupe={occupe}
              onClick={() =>
                setSaisiePhases((avant) =>
                  avant === null
                    ? avant
                    : [...avant, nouvellePhase(avant.length + 1, intervenants)],
                )
              }
            >
              Ajouter une phase
            </BoutonAjouter>
          )}
        </SubSection>
      )}

      {saisieLivrables !== null && ciblee("livrable") && (
        <SectionListe
          titre="Livrables"
          vide="Aucun livrable."
          libelleAjouter="Ajouter un livrable"
          elements={saisieLivrables}
          changer={(suite) => setSaisieLivrables((avant) => avant && suite(avant))}
          nouveau={nouveauLivrable}
          ouvert={ouvert}
          dansLaCible={dansLaCible}
          occupe={occupe}
          carte={(livrable, rang, commandes) => (
            <EditeurLivrable
              numero={rang + 1}
              livrable={livrable}
              phases={phasesRattachables}
              occupe={occupe}
              {...commandes}
            />
          )}
        />
      )}

      {saisieElements !== null && ciblee("element_client") && (
        <SectionListe
          titre="Éléments à fournir par le client"
          vide="Aucun élément."
          libelleAjouter="Ajouter un élément"
          elements={saisieElements}
          changer={(suite) => setSaisieElements((avant) => avant && suite(avant))}
          nouveau={nouvelElementClient}
          ouvert={ouvert}
          dansLaCible={dansLaCible}
          occupe={occupe}
          carte={(element, rang, commandes) => (
            <EditeurElementClient
              numero={rang + 1}
              element={element}
              phases={phasesRattachables}
              occupe={occupe}
              {...commandes}
            />
          )}
        />
      )}

      <div className="flex flex-col gap-3 border-t pt-4">
        <p className="text-sm text-muted-foreground">{avertissement}</p>
        {erreur ? <ErrorBanner erreur={erreur} /> : null}
        <div className="flex flex-wrap gap-2">
          <Button
            disabled={invalide}
            enCours={occupe}
            onClick={() =>
              onEnregistrer(
                corrections(
                  saisiePhases,
                  saisieLivrables,
                  intervenants,
                  saisieElements,
                  prixJeh !== null,
                ),
              )
            }
          >
            {libelleEnregistrer}
          </Button>
          <Button variant="ghost" disabled={occupe} onClick={onAnnuler}>
            Annuler
          </Button>
        </div>
      </div>
    </div>
  );
}

/** Ce qu'une carte de liste reçoit pour se corriger, se déplacer et se retirer. */
interface CommandesCarte<T> {
  premier: boolean;
  dernier: boolean;
  onModifier: (champs: Partial<T>) => void;
  onDeplacer: (sens: -1 | 1) => void;
  onRetirer: () => void;
}

/**
 * Une liste corrigée (livrables, éléments client) : une carte par élément, à modifier,
 * déplacer ou retirer, et l'ajout d'un élément. Un rang ciblé ne montre que son élément, sans
 * ordre ni ajout.
 */
function SectionListe<T extends { cle: string }>({
  titre,
  vide,
  libelleAjouter,
  elements,
  changer,
  nouveau,
  ouvert,
  dansLaCible,
  occupe,
  carte,
}: {
  titre: string;
  vide: string;
  libelleAjouter: string;
  elements: readonly T[];
  /** Remplace la liste par ce que `suite` en fait. */
  changer: (suite: (avant: T[]) => T[]) => void;
  nouveau: () => T;
  ouvert: boolean;
  dansLaCible: (rang: number) => boolean;
  occupe: boolean;
  carte: (element: T, rang: number, commandes: CommandesCarte<T>) => ReactNode;
}) {
  return (
    <SubSection titre={titre} className="gap-3">
      {elements.length === 0 && <p className="text-sm text-muted-foreground">{vide}</p>}
      {elements.map((element, rang) =>
        !dansLaCible(rang) ? null : (
          <Fragment key={element.cle}>
            {carte(element, rang, {
              premier: rang === 0 || !ouvert,
              dernier: rang === elements.length - 1 || !ouvert,
              onModifier: (champs) =>
                changer((avant) =>
                  avant.map((autre, r) => (r === rang ? { ...autre, ...champs } : autre)),
                ),
              onDeplacer: (sens) => changer((avant) => deplacer(avant, rang, sens)),
              onRetirer: () => changer((avant) => avant.filter((_, r) => r !== rang)),
            })}
          </Fragment>
        ),
      )}
      {ouvert && (
        <BoutonAjouter occupe={occupe} onClick={() => changer((avant) => [...avant, nouveau()])}>
          {libelleAjouter}
        </BoutonAjouter>
      )}
    </SubSection>
  );
}

function BoutonAjouter({
  occupe,
  onClick,
  children,
}: {
  occupe: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <Button size="sm" variant="outline" className="self-start" disabled={occupe} onClick={onClick}>
      <PlusIcon data-icon="inline-start" />
      {children}
    </Button>
  );
}

/** Le cadre d'un élément corrigé : son nom à gauche, ses commandes (icônes) à droite. */
function Carte({
  titre,
  commandes,
  erreurs,
  children,
}: {
  titre: ReactNode;
  commandes?: ReactNode;
  erreurs: readonly string[];
  children: ReactNode;
}) {
  return (
    <div className="rounded-lg border px-3 py-3">
      <div className="mb-2 flex min-h-8 flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-medium">{titre}</p>
        {commandes && <div className="flex gap-0.5">{commandes}</div>}
      </div>
      <div className="grid gap-3 sm:grid-cols-4">{children}</div>
      {erreurs.length > 0 && (
        <ul className="mt-2 flex flex-col gap-0.5 text-sm text-destructive">
          {erreurs.map((message) => (
            <li key={message}>{message}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Monter, descendre, retirer : des icônes nommées, la corbeille rouge au survol seulement. */
function CommandesOrdre({
  nom,
  premier,
  dernier,
  occupe,
  onDeplacer,
  onRetirer,
}: {
  nom: string;
  premier: boolean;
  dernier: boolean;
  occupe: boolean;
  onDeplacer: (sens: -1 | 1) => void;
  onRetirer: () => void;
}) {
  return (
    <>
      <TooltipButton
        variant="ghost"
        size="icon-sm"
        infobulle={`Monter ${nom}`}
        disabled={occupe || premier}
        onClick={() => onDeplacer(-1)}
      >
        <ArrowUpIcon />
      </TooltipButton>
      <TooltipButton
        variant="ghost"
        size="icon-sm"
        infobulle={`Descendre ${nom}`}
        disabled={occupe || dernier}
        onClick={() => onDeplacer(1)}
      >
        <ArrowDownIcon />
      </TooltipButton>
      <TooltipButton
        variant="ghost"
        size="icon-sm"
        destructif
        infobulle={`Retirer ${nom}`}
        disabled={occupe}
        onClick={onRetirer}
      >
        <Trash2Icon />
      </TooltipButton>
    </>
  );
}

function EditeurPhase({
  phase,
  intervenants,
  prix,
  aReprendre,
  occupe,
  onModifier,
  onRetirer,
}: {
  phase: PhaseSaisie;
  intervenants: readonly string[];
  /** Le prix du JEH se corrige ; son défaut est montré dans un champ de prix vide. `null` : pas
   *  de champ de prix. */
  prix: PrixJehCorrigeable | null;
  /** Une incohérence envoie reprendre sa répartition. */
  aReprendre: boolean;
  occupe: boolean;
  onModifier: (champs: Partial<PhaseSaisie>) => void;
  /** Absent : la phase ne se retire pas. */
  onRetirer?: () => void;
}) {
  const nomContact = useNomContact();
  const erreurs = erreursPhase(phase);
  // Une phase offerte est à 0 JEH (GEN-16) : ni JEH, ni prix, ni répartition à saisir.
  const offerte = phase.statut === "offerte";
  // Ce que l'éditeur voit de la répartition ; à défaut, ce que l'incohérence en dit.
  const reste =
    resteARepartir(phase, intervenants) ??
    (aReprendre ? "Répartition des JEH à reprendre." : null);

  return (
    <Carte
      titre={
        <>
          Phase {phase.numero}
          {phase.origine === null && (
            <span className="ml-2 text-xs font-normal text-muted-foreground">ajoutée</span>
          )}
        </>
      }
      commandes={
        onRetirer && (
          <TooltipButton
            variant="ghost"
            size="icon-sm"
            destructif
            infobulle={`Retirer la phase ${phase.numero}`}
            disabled={occupe}
            onClick={onRetirer}
          >
            <Trash2Icon />
          </TooltipButton>
        )
      }
      erreurs={erreurs}
    >
      <FormField libelle="Titre" className="sm:col-span-3">
        <Input
          value={phase.titre}
          disabled={occupe}
          onChange={(e) => onModifier({ titre: e.target.value })}
        />
      </FormField>
      <SelectField
        libelle="Statut"
        options={OPTIONS_STATUT}
        valeur={phase.statut}
        desactive={occupe}
        onValeurChange={(statut) => onModifier({ statut })}
      />
      {/* Les chiffres tiennent en quelques caractères : des champs à leur mesure, en ligne. */}
      <div className="flex flex-wrap items-start gap-3 sm:col-span-4">
        {!offerte && (
          <FormField libelle="JEH" className={CHIFFRE_COURT}>
            <UnitInput
              unite="JEH"
              type="number"
              inputMode="numeric"
              min={1}
              step={1}
              value={phase.nbJeh}
              disabled={occupe}
              onChange={(e) => onModifier({ nbJeh: e.target.value })}
            />
          </FormField>
        )}
        {prix !== null && !offerte && (
          <FormField libelle="Prix du JEH" className="w-52">
            <UnitInput
              unite="€"
              // Texte et non nombre : un nombre refusé par le navigateur (« 12,5 » selon la
              // langue) arriverait vide, pris pour le prix par défaut sans un mot.
              type="text"
              placeholder={
                prix.defaut === null
                  ? "Par défaut"
                  : `Par défaut\xa0: ${formaterMontant(prix.defaut)}`
              }
              value={phase.prixJeh}
              disabled={occupe}
              onChange={(e) => onModifier({ prixJeh: e.target.value })}
            />
          </FormField>
        )}
        <FormField libelle="Semaine de début" className="w-36">
          <Input
            type="number"
            inputMode="numeric"
            min={1}
            step={1}
            className="tabular-nums"
            value={phase.semaineDebut}
            disabled={occupe}
            onChange={(e) => onModifier({ semaineDebut: e.target.value })}
          />
        </FormField>
        <FormField libelle="Semaine de fin" className="w-36">
          <Input
            type="number"
            inputMode="numeric"
            min={1}
            step={1}
            className="tabular-nums"
            value={phase.semaineFin}
            disabled={occupe}
            onChange={(e) => onModifier({ semaineFin: e.target.value })}
          />
        </FormField>
      </div>
      <FormField libelle="Description" className="sm:col-span-4">
        <Textarea
          rows={2}
          value={phase.description}
          disabled={occupe}
          onChange={(e) => onModifier({ description: e.target.value })}
        />
      </FormField>

      {intervenants.length >= 2 && !offerte && (
        <FieldSet className="gap-2 sm:col-span-4">
          <FieldLegend variant="label">Répartition des JEH</FieldLegend>
          <div className="flex flex-wrap gap-3">
            {intervenants.map((contact) => (
              <FormField
                key={contact}
                libelle={nomContact(contact)}
                className="w-40"
              >
                <UnitInput
                  unite="JEH"
                  type="number"
                  inputMode="numeric"
                  min={0}
                  step={1}
                  placeholder="0"
                  className={CHIFFRE_COURT}
                  value={phase.repartition[contact] ?? ""}
                  disabled={occupe}
                  onChange={(e) =>
                    onModifier({
                      repartition: { ...phase.repartition, [contact]: e.target.value },
                    })
                  }
                />
              </FormField>
            ))}
          </div>
          {reste && <p className="text-sm text-warning">{reste}</p>}
        </FieldSet>
      )}
    </Carte>
  );
}

const TEXTES: { champ: "fonctionnalites" | "utilisation" | "ressources"; libelle: string }[] = [
  { champ: "fonctionnalites", libelle: "Fonctionnalités" },
  { champ: "utilisation", libelle: "Utilisation" },
  { champ: "ressources", libelle: "Ressources" },
];

function EditeurLivrable({
  numero,
  livrable,
  phases,
  premier,
  dernier,
  occupe,
  onModifier,
  onDeplacer,
  onRetirer,
}: {
  numero: number;
  livrable: LivrableSaisi;
  phases: readonly OptionPhase[];
  premier: boolean;
  dernier: boolean;
  occupe: boolean;
  onModifier: (champs: Partial<LivrableSaisi>) => void;
  onDeplacer: (sens: -1 | 1) => void;
  onRetirer: () => void;
}) {
  // Rattaché à aucune phase de l'étude (GEN-16) : signalé ; la génération attend qu'il le soit.
  const numeroPhase = phaseDuLivrable(livrable);
  const sansPhase = nonRattache(
    numeroPhase === null ? [] : [numeroPhase],
    phases.map((phase) => phase.numero),
  );
  // « Aucune » est un vrai choix : il détache le livrable de sa phase.
  const optionsPhase = [
    { valeur: "", libelle: "Aucune" },
    ...phases.map((phase) => ({
      valeur: String(phase.numero),
      libelle: `${phase.numero}. ${phase.titre}`,
    })),
  ];
  return (
    <Carte
      titre={`Livrable ${numero}`}
      commandes={
        <CommandesOrdre
          nom={`le livrable L${numero}`}
          premier={premier}
          dernier={dernier}
          occupe={occupe}
          onDeplacer={onDeplacer}
          onRetirer={onRetirer}
        />
      }
      erreurs={erreursLivrable(livrable)}
    >
      <FormField libelle="Nom" className="sm:col-span-2">
        <Input
          value={livrable.nom}
          disabled={occupe}
          onChange={(e) => onModifier({ nom: e.target.value })}
        />
      </FormField>
      <FormField libelle="Format">
        <Input
          value={livrable.format}
          disabled={occupe}
          onChange={(e) => onModifier({ format: e.target.value })}
        />
      </FormField>
      <SelectField
        libelle="Phase"
        options={optionsPhase}
        valeur={livrable.phase}
        placeholder="Aucune"
        description={
          sansPhase ? (
            <span className="text-warning">Rattachez-le à la phase qui le produit.</span>
          ) : undefined
        }
        desactive={occupe}
        onValeurChange={(phase) => onModifier({ phase })}
      />
      {TEXTES.map(({ champ, libelle }) => (
        <FormField key={champ} libelle={libelle} className="sm:col-span-4">
          <Textarea
            rows={2}
            value={livrable[champ]}
            disabled={occupe}
            onChange={(e) => onModifier({ [champ]: e.target.value })}
          />
        </FormField>
      ))}
      <FormField
        libelle="Limites"
        description="Ce qui n'est pas assuré pour ce livrable, une limite par ligne."
        className="sm:col-span-4"
      >
        <Textarea
          rows={2}
          value={livrable.limites}
          disabled={occupe}
          onChange={(e) => onModifier({ limites: e.target.value })}
        />
      </FormField>
    </Carte>
  );
}

function EditeurElementClient({
  numero,
  element,
  phases,
  premier,
  dernier,
  occupe,
  onModifier,
  onDeplacer,
  onRetirer,
}: {
  numero: number;
  element: ElementClientSaisi;
  phases: readonly OptionPhase[];
  premier: boolean;
  dernier: boolean;
  occupe: boolean;
  onModifier: (champs: Partial<ElementClientSaisi>) => void;
  onDeplacer: (sens: -1 | 1) => void;
  onRetirer: () => void;
}) {
  const nom = element.nom.trim() || `n° ${numero}`;
  const ordre = phases.map((phase) => phase.numero);

  return (
    <Carte
      titre={`Élément ${numero}`}
      commandes={
        <CommandesOrdre
          nom={`l'élément ${nom}`}
          premier={premier}
          dernier={dernier}
          occupe={occupe}
          onDeplacer={onDeplacer}
          onRetirer={onRetirer}
        />
      }
      erreurs={erreursLivrable(element)}
    >
      <FormField libelle="Nom" className="sm:col-span-3">
        <Input
          value={element.nom}
          disabled={occupe}
          onChange={(e) => onModifier({ nom: e.target.value })}
        />
      </FormField>
      <FormField libelle="Format">
        <Input
          value={element.format}
          disabled={occupe}
          onChange={(e) => onModifier({ format: e.target.value })}
        />
      </FormField>
      <FieldSet className="gap-2 sm:col-span-4">
        <FieldLegend variant="label">Phases</FieldLegend>
        <div className="flex flex-wrap gap-x-4 gap-y-2">
          {phases.map((phase) => {
            const id = `element-${element.cle}-phase-${phase.numero}`;
            return (
              <Field key={phase.numero} orientation="horizontal" className="w-auto">
                <Checkbox
                  id={id}
                  checked={element.phases.includes(phase.numero)}
                  disabled={occupe}
                  onCheckedChange={() =>
                    onModifier({ phases: basculerPhase(element.phases, phase.numero, ordre) })
                  }
                />
                <FieldLabel htmlFor={id} className="font-normal">
                  {phase.numero}. {phase.titre}
                </FieldLabel>
              </Field>
            );
          })}
        </div>
        {nonRattache(element.phases, ordre) && (
          <p className="text-sm text-warning">Rattachez-le à au moins une phase.</p>
        )}
      </FieldSet>
      {TEXTES.map(({ champ, libelle }) => (
        <FormField key={champ} libelle={libelle} className="sm:col-span-4">
          <Textarea
            rows={2}
            value={element[champ]}
            disabled={occupe}
            onChange={(e) => onModifier({ [champ]: e.target.value })}
          />
        </FormField>
      ))}
    </Carte>
  );
}
