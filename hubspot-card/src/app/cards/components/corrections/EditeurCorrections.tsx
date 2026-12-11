/**
 * Éditeur des phases et des livrables (GEN-17), partagé par la fenêtre de génération
 * (`generation/Correction.tsx`) et par l'aperçu d'une analyse de phasage prête
 * (`phasage/CorrectionApercu.tsx`, PHA-06). La saisie et ses règles vivent dans `corrections.ts`.
 *
 * - **Phases** : titre, description, facturée / offerte / en option (un `Select` : les deux
 *   dernières sont exclusives), JEH et semaines ; à plusieurs intervenants, un `StepperInput` par
 *   intervenant porte la répartition de ses JEH — celle de `RepartitionJeh`, intégrée à la phase,
 *   avec la même ligne « Reste N JEH à répartir. ». Avec `phasesModulables` (l'aperçu d'une
 *   analyse, 2026-10-27) : « Retirer la phase », « Ajouter une phase » — les rattachements suivent
 *   la renumérotation. Avec `prixJeh` (l'aperçu d'une analyse, PHA-04) : le prix du JEH de la
 *   phase, vide pour le prix par défaut.
 * - **Livrables** : nom, format, fonctionnalités, utilisation, ressources, limites, phase de
 *   rattachement ; « Monter », « Descendre », « Retirer », « Ajouter un livrable » (le SDK n'a
 *   pas de glisser-déposer). L'identifiant d'un livrable n'est jamais affiché : il repart tel quel.
 * - **Éléments à fournir par le client** : mêmes champs texte, sans les limites, et les phases où chacun est
 *   nécessaire (un menu à choix multiple, au moins une, GEN-16) ; mêmes boutons que les livrables.
 *
 * - **Synthèse** (onglet Contenu, `synthese`) : description, objectifs et limites, après les
 *   listes, enregistrés avec elles.
 *
 * Chaque phase, livrable ou élément est un bloc encadré et replié (2026-10-27) : son titre en
 * résume la saisie (nom, phase, JEH…) et signale « à corriger » ; un clic l'ouvre sur ses champs.
 * Un bloc ajouté, ou un livrable ou élément à corriger dès l'ouverture de l'éditeur, s'ouvre de
 * lui-même ; une phase servie reste repliée.
 *
 * Les champs texte remontent à chaque frappe (`onInput`) ; les nombres, comme dans la fenêtre de
 * rétribution, par leurs boutons ou à la sortie du champ (comportement du SDK). L'éditeur s'affiche
 * dans la fenêtre ou l'onglet qui l'appelle : il n'ouvre aucune fenêtre à lui.
 */

import {
  Accordion,
  Button,
  Divider,
  Flex,
  Input,
  LoadingButton,
  MultiSelect,
  NumberInput,
  Select,
  StepperInput,
  Text,
  TextArea,
  Tile,
} from '@hubspot/ui-extensions';
import { useState, type ReactNode } from 'react';

import type { OptionPhase } from '../../api/types.ts';
import {
  OPTIONS_STATUT_PHASE,
  corrections,
  deplacer,
  entierOuNul,
  erreursLivrable,
  nonRattache,
  erreursPhase,
  montantOuNul,
  nouveauLivrable,
  nouvelElementClient,
  nouvellePhase,
  phasesCochees,
  PRIX_JEH_MAXIMUM,
  renumeroter,
  resteARepartir,
  saisiesInitiales,
  type ElementClientSaisi,
  type ElementClientServi,
  type LivrableSaisi,
  type LivrableServi,
  type PhaseSaisie,
  type PhaseServie,
  type PrixJehCorrigeable,
  type StatutPhase,
} from '../../corrections.ts';
import type {
  CorrectionsContenuEnvoyees,
  SyntheseCorrigee,
} from '../../api/client.ts';
import { formaterMontant, nomIntervenant } from '../../format.ts';
import {
  ChampsSynthese,
  saisieSynthese,
  syntheseSaisie,
} from '../phasage/CorrectionSynthese.tsx';
import { ESPACE_ENTRE_SECTIONS } from '../Section.tsx';

interface ProprietesEditeur {
  /** `null` : la liste n'est pas corrigée par cet écran. */
  phases: readonly PhaseServie[] | null;
  livrables: readonly LivrableServi[] | null;
  elementsClient?: readonly ElementClientServi[] | null;
  /** Phases auxquelles rattacher un livrable ou un élément, quand l'éditeur ne corrige pas les
   *  phases. */
  optionsPhases: readonly OptionPhase[];
  /** Intervenants entre qui répartir les JEH ; un seul : il les réalise tous, sans saisie. */
  intervenants: readonly string[];
  nomsIntervenants: ReadonlyMap<string, string>;
  /** Vrai sur une analyse : une phase qui ne tombe pas juste n'est pas envoyée (PHA-05). */
  repartitionStricte: boolean;
  /** Les phases s'ajoutent et se retirent (l'aperçu d'une analyse) ; sinon, à leur place. */
  phasesModulables?: boolean;
  /** Le prix du JEH se corrige (l'aperçu d'une analyse, PHA-04) : prix par défaut et phases qui
   *  le reçoivent. Absent : pas de champ de prix. */
  prixJeh?: PrixJehCorrigeable | null;
  /** La synthèse se corrige avec les listes (onglet Contenu, éditeur complet) ; envoyée
   *  seulement si elle a changé. Absente : pas de champ de synthèse. */
  synthese?: SyntheseCorrigee | null;
  /** L'avertissement bref qui précède l'écriture. */
  avertissement: string;
  libelleEnregistrer: string;
  enregistrement: boolean;
  occupe: boolean;
  onEnregistrer: (corps: CorrectionsContenuEnvoyees) => void;
  onAnnuler: () => void;
  /** Un seul élément à compléter (PHA-10) : son type et son rang, à partir de 0 ; `rang` nul :
   *  la liste entière de ce type. Les autres éléments partent inchangés. */
  cible?: CibleEditeur | undefined;
  /** Numéros des phases qu'une incohérence envoie reprendre : ouvertes « à corriger », même
   *  quand l'éditeur ne voit pas l'écart (un intervenant cité deux fois, qu'il ne lit qu'une). */
  phasesAReprendre?: readonly number[];
}

/** L'élément qu'une ligne « Compléter » ouvre : le type de liste et le rang dans cette liste. */
export interface CibleEditeur {
  type: 'phase' | 'livrable' | 'element_client';
  rang: number | null;
}

export function EditeurCorrections({
  phases,
  livrables,
  elementsClient = null,
  optionsPhases,
  intervenants,
  nomsIntervenants,
  repartitionStricte,
  phasesModulables = false,
  prixJeh = null,
  synthese = null,
  avertissement,
  libelleEnregistrer,
  enregistrement,
  occupe,
  onEnregistrer,
  onAnnuler,
  cible,
  phasesAReprendre = [],
}: ProprietesEditeur) {
  const [saisieSyntheseDepart] = useState(() =>
    synthese === null ? null : saisieSynthese(synthese),
  );
  const [saisieDeSynthese, setSaisieDeSynthese] =
    useState(saisieSyntheseDepart);
  // Vrai pour la liste qui se montre : toutes sans cible, celle visée avec.
  const ciblee = (type: CibleEditeur['type']) =>
    cible === undefined || cible.type === type;
  // Dans une liste visée, vrai pour l'élément qui se montre : tous, ou le seul de ce rang.
  const rangVise = (rang: number) =>
    cible === undefined || cible.rang === null || cible.rang === rang;
  // Ce qui se valide : les éléments montrés, d'une liste montrée.
  const montre = (type: CibleEditeur['type'], rang: number) =>
    ciblee(type) && rangVise(rang);
  const seul = cible !== undefined && cible.rang !== null;
  const [depart] = useState(() =>
    saisiesInitiales(
      phases,
      livrables,
      elementsClient,
      intervenants,
      phasesModulables,
      prixJeh,
    ),
  );
  const [saisiePhases, setSaisiePhases] = useState<PhaseSaisie[] | null>(
    depart.phases,
  );
  const [saisieLivrables, setSaisieLivrables] = useState<
    LivrableSaisi[] | null
  >(depart.livrables);
  const [saisieElements, setSaisieElements] = useState<
    ElementClientSaisi[] | null
  >(depart.elements);

  // Une phase renommée dans l'éditeur se propose aussitôt au rattachement des livrables.
  const rattachables: readonly OptionPhase[] =
    saisiePhases?.map((phase) => ({
      numero: phase.numero,
      titre: phase.titre,
    })) ?? optionsPhases;

  const invalide =
    (saisiePhases ?? []).some(
      (phase, rang) =>
        montre('phase', rang) &&
        (erreursPhase(phase).length > 0 ||
          (repartitionStricte && resteARepartir(phase, intervenants) !== null)),
    ) ||
    (saisieLivrables ?? []).some(
      (livrable, rang) =>
        montre('livrable', rang) && erreursLivrable(livrable).length > 0,
    ) ||
    (saisieElements ?? []).some(
      (element, rang) =>
        montre('element_client', rang) && erreursLivrable(element).length > 0,
    );

  const modifierPhase = (rang: number, champs: Partial<PhaseSaisie>) => {
    setSaisiePhases((avant) =>
      avant === null
        ? avant
        : avant.map((phase, r) =>
            r === rang ? { ...phase, ...champs } : phase,
          ),
    );
  };
  const retirerPhase = (rang: number) => {
    if (saisiePhases === null) {
      return;
    }
    const suite = renumeroter(
      saisiePhases.filter((_, r) => r !== rang),
      saisieLivrables,
      saisieElements,
    );
    setSaisiePhases(suite.phases);
    setSaisieLivrables(suite.livrables);
    setSaisieElements(suite.elements);
  };
  const modifierLivrable = (rang: number, champs: Partial<LivrableSaisi>) => {
    setSaisieLivrables((avant) =>
      avant === null
        ? avant
        : avant.map((livrable, r) =>
            r === rang ? { ...livrable, ...champs } : livrable,
          ),
    );
  };
  const modifierElement = (
    rang: number,
    champs: Partial<ElementClientSaisi>,
  ) => {
    setSaisieElements((avant) =>
      avant === null
        ? avant
        : avant.map((element, r) =>
            r === rang ? { ...element, ...champs } : element,
          ),
    );
  };

  // Les listes sont espacées entre elles plus que leurs blocs : l'espace les sépare, sans trait
  // collé au titre suivant ; un seul séparateur annonce l'enregistrement. Les sous-titres en
  // gras restent au deuxième niveau, sous le titre de section de l'écran qui ouvre l'éditeur.
  return (
    <Flex direction="column" gap={ESPACE_ENTRE_SECTIONS}>
      {saisiePhases !== null && ciblee('phase') ? (
        <Flex direction="column" gap="small">
          <Text format={{ fontWeight: 'demibold' }}>
            {`Phases (${saisiePhases.length})`}
          </Text>
          {saisiePhases.map((phase, rang) =>
            rangVise(rang) ? (
              <PhaseEditee
                key={phase.cle}
                ouvert={seul}
                // Le numéro servi : celui de la phase telle que l'incohérence l'a lue.
                aReprendre={
                  phase.origine !== null &&
                  phasesAReprendre.includes(phase.origine)
                }
                phase={phase}
                intervenants={intervenants}
                nomsIntervenants={nomsIntervenants}
                prix={prixJeh}
                occupe={occupe}
                onModifier={(champs) => {
                  modifierPhase(rang, champs);
                }}
                // La dernière phase ne se retire pas : un phasage sans phase n'en est pas un.
                onRetirer={
                  phasesModulables && saisiePhases.length > 1 && !seul
                    ? () => {
                        retirerPhase(rang);
                      }
                    : undefined
                }
              />
            ) : null,
          )}
          {phasesModulables && !seul ? (
            // En ligne : seul dans la colonne, le bouton en prendrait toute la largeur.
            <Flex direction="row">
              <Button
                variant="secondary"
                size="sm"
                disabled={occupe}
                onClick={() => {
                  setSaisiePhases((avant) =>
                    avant === null
                      ? avant
                      : [
                          ...avant,
                          nouvellePhase(avant.length + 1, intervenants),
                        ],
                  );
                }}
              >
                Ajouter une phase
              </Button>
            </Flex>
          ) : null}
        </Flex>
      ) : null}

      {saisieLivrables !== null && ciblee('livrable') ? (
        <Flex direction="column" gap="small">
          <Text format={{ fontWeight: 'demibold' }}>
            {`Livrables (${saisieLivrables.length})`}
          </Text>
          {saisieLivrables.length === 0 ? (
            <Text variant="microcopy">Aucun livrable.</Text>
          ) : null}
          {saisieLivrables.map((livrable, rang) =>
            rangVise(rang) ? (
              <LivrableEdite
                key={livrable.cle}
                ouvert={seul}
                numero={rang + 1}
                livrable={livrable}
                phases={rattachables}
                premier={rang === 0}
                dernier={rang === saisieLivrables.length - 1}
                occupe={occupe}
                onModifier={(champs) => {
                  modifierLivrable(rang, champs);
                }}
                onDeplacer={(sens) => {
                  setSaisieLivrables((avant) =>
                    avant === null ? avant : deplacer(avant, rang, sens),
                  );
                }}
                onRetirer={() => {
                  setSaisieLivrables((avant) =>
                    avant === null ? avant : avant.filter((_, r) => r !== rang),
                  );
                }}
              />
            ) : null,
          )}
          {seul ? null : (
            <Flex direction="row">
              <Button
                variant="secondary"
                size="sm"
                disabled={occupe}
                onClick={() => {
                  setSaisieLivrables((avant) =>
                    avant === null ? avant : [...avant, nouveauLivrable()],
                  );
                }}
              >
                Ajouter un livrable
              </Button>
            </Flex>
          )}
        </Flex>
      ) : null}

      {saisieElements !== null && ciblee('element_client') ? (
        <Flex direction="column" gap="small">
          <Text format={{ fontWeight: 'demibold' }}>
            {`Éléments à fournir par le client (${saisieElements.length})`}
          </Text>
          {saisieElements.length === 0 ? (
            <Text variant="microcopy">Aucun élément.</Text>
          ) : null}
          {saisieElements.map((element, rang) =>
            rangVise(rang) ? (
              <ElementClientEdite
                key={element.cle}
                ouvert={seul}
                numero={rang + 1}
                element={element}
                phases={rattachables}
                premier={rang === 0}
                dernier={rang === saisieElements.length - 1}
                occupe={occupe}
                onModifier={(champs) => {
                  modifierElement(rang, champs);
                }}
                onDeplacer={(sens) => {
                  setSaisieElements((avant) =>
                    avant === null ? avant : deplacer(avant, rang, sens),
                  );
                }}
                onRetirer={() => {
                  setSaisieElements((avant) =>
                    avant === null ? avant : avant.filter((_, r) => r !== rang),
                  );
                }}
              />
            ) : null,
          )}
          {seul ? null : (
            <Flex direction="row">
              <Button
                variant="secondary"
                size="sm"
                disabled={occupe}
                onClick={() => {
                  setSaisieElements((avant) =>
                    avant === null ? avant : [...avant, nouvelElementClient()],
                  );
                }}
              >
                Ajouter un élément
              </Button>
            </Flex>
          )}
        </Flex>
      ) : null}

      {saisieDeSynthese !== null ? (
        <Flex direction="column" gap="small">
          <Text format={{ fontWeight: 'demibold' }}>Synthèse</Text>
          <ChampsSynthese
            saisie={saisieDeSynthese}
            occupe={occupe}
            onModifier={(maj) => {
              setSaisieDeSynthese((avant) => avant && maj(avant));
            }}
          />
        </Flex>
      ) : null}

      <Divider distance="flush" />
      <Flex direction="column" gap="small">
        <Text variant="microcopy">{avertissement}</Text>
        <Flex direction="row" gap="small" wrap="wrap">
          <LoadingButton
            variant="primary"
            size="sm"
            disabled={occupe || invalide}
            loading={enregistrement}
            onClick={() => {
              const listes = corrections(
                saisiePhases,
                saisieLivrables,
                intervenants,
                saisieElements,
                prixJeh !== null,
              );
              // Inchangée, la synthèse ne part pas : elle ne remplace pas une version plus
              // récente lue ailleurs.
              const avant =
                saisieSyntheseDepart && syntheseSaisie(saisieSyntheseDepart);
              const apres =
                saisieDeSynthese && syntheseSaisie(saisieDeSynthese);
              onEnregistrer(
                apres && JSON.stringify(apres) !== JSON.stringify(avant)
                  ? { ...listes, synthese: apres }
                  : listes,
              );
            }}
          >
            {libelleEnregistrer}
          </LoadingButton>
          <Button
            variant="secondary"
            size="sm"
            disabled={occupe}
            onClick={onAnnuler}
          >
            Annuler
          </Button>
        </Flex>
      </Flex>
    </Flex>
  );
}

/**
 * Un bloc encadré et replié : `resume` en titre, les champs à l'ouverture. Ouvert d'emblée s'il est
 * à corriger quand il apparaît (une saisie servie fautive, un ajout encore vide), sauf
 * `ouvrirSiACorriger` faux : le titre seul le signale.
 */
function BlocRepliable({
  resume,
  aCorriger,
  ouvert = false,
  ouvrirSiACorriger = true,
  children,
}: {
  resume: string;
  aCorriger: boolean;
  /** Ouvert d'emblée : l'éditeur ne montre que ce bloc. */
  ouvert?: boolean;
  ouvrirSiACorriger?: boolean;
  children: ReactNode;
}) {
  return (
    <Tile compact>
      <Accordion
        title={aCorriger ? `${resume} · à corriger` : resume}
        size="small"
        defaultOpen={(aCorriger && ouvrirSiACorriger) || ouvert}
      >
        <Flex direction="column" gap="extra-small">
          {children}
        </Flex>
      </Accordion>
    </Tile>
  );
}

/** Le titre d'un bloc : ses morceaux renseignés, séparés par « · ». */
function resumer(...morceaux: (string | null)[]): string {
  return morceaux.filter((morceau) => morceau).join(' · ');
}

function PhaseEditee({
  phase,
  intervenants,
  nomsIntervenants,
  prix,
  occupe,
  onModifier,
  onRetirer,
  ouvert,
  aReprendre,
}: {
  ouvert?: boolean;
  /** Une incohérence envoie reprendre sa répartition. */
  aReprendre: boolean;
  phase: PhaseSaisie;
  intervenants: readonly string[];
  nomsIntervenants: ReadonlyMap<string, string>;
  /** Le prix du JEH, quand il se corrige ; `null` : pas de champ de prix. */
  prix: PrixJehCorrigeable | null;
  occupe: boolean;
  onModifier: (champs: Partial<PhaseSaisie>) => void;
  /** Absent : la phase ne se retire pas. */
  onRetirer?: () => void;
}) {
  const erreurs = erreursPhase(phase);
  const reste = resteARepartir(phase, intervenants);
  const nom = `phase-${phase.numero}`;
  // Une phase offerte est à 0 JEH (GEN-16) : ni JEH, ni prix, ni répartition à saisir.
  const offerte = phase.statut === 'offerte';
  const statut = OPTIONS_STATUT_PHASE.find(
    (option) => option.value === phase.statut,
  );
  const resume = resumer(
    `Phase ${phase.numero}${phase.origine === null ? ' (ajoutée)' : ''}`,
    phase.titre.trim() || 'sans titre',
    offerte ? null : `${phase.nbJeh ?? '?'} JEH`,
    phase.semaineDebut !== null && phase.semaineFin !== null
      ? `sem. ${phase.semaineDebut} à ${phase.semaineFin}`
      : null,
    // « Facturée », le cas courant, ne s'écrit pas.
    phase.statut !== 'facturee' && statut ? statut.label : null,
  );
  // Une répartition qui ne tombe pas juste est « à corriger » même là où elle n'empêche pas
  // d'enregistrer (la correction du contenu) : c'est elle que le bandeau envoie reprendre. Les
  // phases servies restent repliées, à corriger ou non : on déplie celle qui intéresse.
  return (
    <BlocRepliable
      resume={resume}
      aCorriger={erreurs.length > 0 || reste !== null || aReprendre}
      ouvert={ouvert}
      ouvrirSiACorriger={phase.origine === null}
    >
      <Input
        label="Titre"
        name={`${nom}-titre`}
        value={phase.titre}
        readOnly={occupe}
        error={phase.titre.trim() === ''}
        onInput={(valeur) => {
          onModifier({ titre: valeur });
        }}
      />
      <TextArea
        label="Description"
        name={`${nom}-description`}
        value={phase.description}
        // Le gros de la phase tient dans sa description : la place de le lire sans défiler.
        rows={6}
        readOnly={occupe}
        onInput={(valeur) => {
          onModifier({ description: valeur });
        }}
      />
      <Flex direction="row" gap="small" wrap="wrap">
        <Select
          label="Statut"
          name={`${nom}-statut`}
          value={phase.statut}
          readOnly={occupe}
          options={OPTIONS_STATUT_PHASE}
          onChange={(valeur) => {
            onModifier({ statut: valeur as StatutPhase });
          }}
        />
        {offerte ? null : (
          <StepperInput
            label="JEH"
            name={`${nom}-jeh`}
            value={phase.nbJeh ?? undefined}
            min={1}
            precision={0}
            stepSize={1}
            readOnly={occupe}
            error={phase.nbJeh === null || phase.nbJeh < 1}
            onChange={(valeur) => {
              onModifier({ nbJeh: entierOuNul(valeur) });
            }}
          />
        )}
        {prix !== null && !offerte ? (
          <NumberInput
            label="Prix du JEH (€)"
            name={`${nom}-prix`}
            value={phase.prixJeh ?? undefined}
            placeholder={
              prix.defaut === null
                ? 'Prix par défaut'
                : `Par défaut : ${formaterMontant(prix.defaut)}`
            }
            min={0}
            max={PRIX_JEH_MAXIMUM}
            precision={2}
            readOnly={occupe}
            onChange={(valeur) => {
              onModifier({ prixJeh: montantOuNul(valeur) });
            }}
          />
        ) : null}
        <NumberInput
          label="Semaine de début"
          name={`${nom}-debut`}
          value={phase.semaineDebut ?? undefined}
          min={1}
          precision={0}
          readOnly={occupe}
          onChange={(valeur) => {
            onModifier({ semaineDebut: entierOuNul(valeur) });
          }}
        />
        <NumberInput
          label="Semaine de fin"
          name={`${nom}-fin`}
          value={phase.semaineFin ?? undefined}
          min={1}
          precision={0}
          readOnly={occupe}
          onChange={(valeur) => {
            onModifier({ semaineFin: entierOuNul(valeur) });
          }}
        />
      </Flex>
      {intervenants.length >= 2 && !offerte ? (
        <Flex direction="row" gap="small" wrap="wrap">
          {intervenants.map((contact) => (
            <StepperInput
              key={contact}
              label={nomIntervenant(nomsIntervenants.get(contact), contact)}
              name={`${nom}-jeh-${contact}`}
              value={phase.repartition[contact] ?? 0}
              min={0}
              max={phase.nbJeh ?? undefined}
              precision={0}
              stepSize={1}
              readOnly={occupe}
              error={reste !== null}
              onChange={(valeur) => {
                onModifier({
                  repartition: {
                    ...phase.repartition,
                    [contact]: entierOuNul(valeur) ?? 0,
                  },
                });
              }}
            />
          ))}
        </Flex>
      ) : null}
      {reste ? <Text variant="microcopy">{reste}</Text> : null}
      {erreurs.map((message) => (
        <Text key={message} variant="microcopy">
          {message}
        </Text>
      ))}
      {onRetirer ? (
        <Flex direction="row" gap="extra-small">
          <Button
            variant="transparent"
            size="xs"
            disabled={occupe}
            onClick={onRetirer}
          >
            Retirer la phase
          </Button>
        </Flex>
      ) : null}
    </BlocRepliable>
  );
}

function LivrableEdite({
  numero,
  livrable,
  phases,
  premier,
  dernier,
  occupe,
  onModifier,
  onDeplacer,
  onRetirer,
  ouvert,
}: {
  ouvert?: boolean;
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
  const nom = `livrable-${livrable.cle}`;
  const erreurs = erreursLivrable(livrable);
  // Rattaché à aucune phase de l'étude (GEN-16) : signalé, et ouvert d'emblée.
  const sansPhase = nonRattache(
    livrable.phase === null ? [] : [livrable.phase],
    phases.map((phase) => phase.numero),
  );
  const resume = resumer(
    `L${numero}`,
    livrable.nom.trim() || 'sans nom',
    livrable.format.trim() || null,
    livrable.phase !== null ? `phase ${livrable.phase}` : null,
  );
  return (
    <BlocRepliable
      resume={resume}
      aCorriger={erreurs.length > 0 || sansPhase}
      ouvert={ouvert}
    >
      <Input
        label="Nom"
        name={`${nom}-nom`}
        value={livrable.nom}
        readOnly={occupe}
        error={erreurs.length > 0}
        validationMessage={erreurs.join(' ') || undefined}
        onInput={(valeur) => {
          onModifier({ nom: valeur });
        }}
      />
      <Flex direction="row" gap="small" wrap="wrap">
        <Input
          label="Format"
          name={`${nom}-format`}
          value={livrable.format}
          readOnly={occupe}
          onInput={(valeur) => {
            onModifier({ format: valeur });
          }}
        />
        <Select
          label="Phase"
          name={`${nom}-phase`}
          value={livrable.phase ?? 0}
          readOnly={occupe}
          error={sansPhase}
          validationMessage={
            sansPhase ? 'Rattachez-le à la phase qui le produit.' : undefined
          }
          options={[
            { label: 'Aucune', value: 0 },
            ...phases.map((phase) => ({
              label: `${phase.numero}. ${phase.titre}`,
              value: phase.numero,
            })),
          ]}
          onChange={(valeur) => {
            const numeroPhase = Number(valeur);
            onModifier({ phase: numeroPhase > 0 ? numeroPhase : null });
          }}
        />
      </Flex>
      <TextArea
        label="Fonctionnalités"
        name={`${nom}-fonctionnalites`}
        value={livrable.fonctionnalites}
        // Le gros du livrable tient dans ses fonctionnalités, comme celui d'une phase dans sa
        // description.
        rows={6}
        readOnly={occupe}
        onInput={(valeur) => {
          onModifier({ fonctionnalites: valeur });
        }}
      />
      <TextArea
        label="Utilisation"
        name={`${nom}-utilisation`}
        value={livrable.utilisation}
        rows={2}
        readOnly={occupe}
        onInput={(valeur) => {
          onModifier({ utilisation: valeur });
        }}
      />
      <TextArea
        label="Ressources"
        name={`${nom}-ressources`}
        value={livrable.ressources}
        rows={2}
        readOnly={occupe}
        onInput={(valeur) => {
          onModifier({ ressources: valeur });
        }}
      />
      <TextArea
        label="Limites"
        name={`${nom}-limites`}
        description="Ce qui n'est pas assuré pour ce livrable, une limite par ligne."
        value={livrable.limites}
        rows={2}
        readOnly={occupe}
        onInput={(valeur) => {
          onModifier({ limites: valeur });
        }}
      />
      <Flex direction="row" gap="extra-small" wrap="wrap">
        <Button
          variant="transparent"
          size="xs"
          disabled={occupe || premier}
          onClick={() => {
            onDeplacer(-1);
          }}
        >
          Monter
        </Button>
        <Button
          variant="transparent"
          size="xs"
          disabled={occupe || dernier}
          onClick={() => {
            onDeplacer(1);
          }}
        >
          Descendre
        </Button>
        <Button
          variant="transparent"
          size="xs"
          disabled={occupe}
          onClick={onRetirer}
        >
          Retirer
        </Button>
      </Flex>
    </BlocRepliable>
  );
}

function ElementClientEdite({
  numero,
  element,
  phases,
  premier,
  dernier,
  occupe,
  onModifier,
  onDeplacer,
  onRetirer,
  ouvert,
}: {
  ouvert?: boolean;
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
  const nom = `element-${element.cle}`;
  const erreurs = erreursLivrable(element);
  const ordre = phases.map((phase) => phase.numero);
  // Rattaché à aucune phase de l'étude (GEN-16) : signalé, et ouvert d'emblée.
  const sansPhase = nonRattache(element.phases, ordre);
  const resume = resumer(
    `Élément ${numero}`,
    element.nom.trim() || 'sans nom',
    element.format.trim() || null,
    element.phases.length > 0
      ? `phase${element.phases.length > 1 ? 's' : ''} ${element.phases.join(', ')}`
      : null,
  );
  return (
    <BlocRepliable
      resume={resume}
      aCorriger={erreurs.length > 0 || sansPhase}
      ouvert={ouvert}
    >
      <Input
        label="Nom"
        name={`${nom}-nom`}
        value={element.nom}
        readOnly={occupe}
        error={erreurs.length > 0}
        validationMessage={erreurs.join(' ') || undefined}
        onInput={(valeur) => {
          onModifier({ nom: valeur });
        }}
      />
      <Input
        label="Format"
        name={`${nom}-format`}
        value={element.format}
        readOnly={occupe}
        onInput={(valeur) => {
          onModifier({ format: valeur });
        }}
      />
      <MultiSelect
        name={`${nom}-phases`}
        label="Phases"
        placeholder="Choisir les phases"
        readOnly={occupe}
        options={phases.map((phase) => ({
          label: `${phase.numero}. ${phase.titre}`,
          value: String(phase.numero),
        }))}
        value={element.phases.map(String)}
        error={sansPhase}
        validationMessage={
          sansPhase ? 'Rattachez-le à au moins une phase.' : undefined
        }
        onChange={(valeurs) => {
          onModifier({ phases: phasesCochees(valeurs.map(String), ordre) });
        }}
      />
      {/* Un prérequis client vaut souvent pour toute l'étude : un clic plutôt qu'un par phase. */}
      <Flex direction="row">
        <Button
          variant="transparent"
          size="xs"
          testId={`${nom}-toutes-phases`}
          disabled={
            occupe ||
            ordre.length === 0 ||
            ordre.every((numero) => element.phases.includes(numero))
          }
          onClick={() => {
            onModifier({ phases: [...ordre] });
          }}
        >
          Toutes les phases
        </Button>
      </Flex>
      <TextArea
        label="Fonctionnalités"
        name={`${nom}-fonctionnalites`}
        value={element.fonctionnalites}
        rows={2}
        readOnly={occupe}
        onInput={(valeur) => {
          onModifier({ fonctionnalites: valeur });
        }}
      />
      <TextArea
        label="Utilisation"
        name={`${nom}-utilisation`}
        value={element.utilisation}
        rows={2}
        readOnly={occupe}
        onInput={(valeur) => {
          onModifier({ utilisation: valeur });
        }}
      />
      <TextArea
        label="Ressources"
        name={`${nom}-ressources`}
        value={element.ressources}
        rows={2}
        readOnly={occupe}
        onInput={(valeur) => {
          onModifier({ ressources: valeur });
        }}
      />
      <Flex direction="row" gap="extra-small" wrap="wrap">
        <Button
          variant="transparent"
          size="xs"
          disabled={occupe || premier}
          onClick={() => {
            onDeplacer(-1);
          }}
        >
          Monter
        </Button>
        <Button
          variant="transparent"
          size="xs"
          disabled={occupe || dernier}
          onClick={() => {
            onDeplacer(1);
          }}
        >
          Descendre
        </Button>
        <Button
          variant="transparent"
          size="xs"
          disabled={occupe}
          onClick={onRetirer}
        >
          Retirer
        </Button>
      </Flex>
    </BlocRepliable>
  );
}
