/**
 * Onglet « Contenu » de la carte d'étude : ce que l'étude porte **en vigueur** — phases,
 * livrables, éléments à fournir par le client, synthèse —, et sa correction (GEN-17).
 *
 * Même présentation que l'aperçu d'une analyse (`BlocsContenu.tsx`) : les totaux en tags, puis
 * un bloc dépliable fermé par liste, pour que l'onglet reste court. Les intervenants et leurs
 * JEH sont dans leur onglet, les PVFR des livrables dans l'onglet Documents. Une convention
 * cadre, qui n'a pas de phases (§5.6), n'y montre que sa synthèse, sans correction.
 *
 * « Corriger » ouvre, à la place des blocs, l'éditeur de la fenêtre de génération, pré-rempli
 * du JSON (`corrections`, servi tant que l'étude a des phases) : une étude au phasage appliqué
 * se corrige sans relancer d'analyse ni générer de document. Mêmes règles que la fenêtre —
 * phases à leur place, enregistrer puis bloquer —, et mêmes droits que le phasage
 * (`phasageOuvert`) : un phasage incohérent laisse la correction ouverte, c'est elle qui le
 * répare (MET-10).
 *
 * Le bouton d'une incohérence qui se répare ici — répartition des JEH, rattachement aux phases
 * (GEN-16) — mène à cet onglet (`reparation`) : l'éditeur s'ouvre, dès la correction lue, sur
 * les seuls éléments en cause.
 */

import { Button, Flex, LoadingSpinner } from '@hubspot/ui-extensions';
import { useState } from 'react';

import type {
  ContenuEtude,
  CorrectionsContenu,
  ReparationContenu,
} from '../../api/types.ts';
import { AlerteErreur } from '../../components/erreurs.tsx';
import { EtatVide } from '../../components/EtatVide.tsx';
import {
  BlocsContenu,
  SyntheseConventionCadre,
  TotauxContenu,
} from '../../components/BlocsContenu.tsx';
import type { CibleEditeur } from '../../components/corrections/EditeurCorrections.tsx';
import { EditeurCorrectionJson } from '../../components/generation/Correction.tsx';
import { AnnonceCorrection } from '../../components/generation/IncoherencesOuvertes.tsx';
import { CorrectionSynthese } from '../../components/phasage/CorrectionSynthese.tsx';
import { objectifsDe } from '../../components/ObjectifsCc.tsx';
import { useEtude } from '../../contexte/ContexteEtude.tsx';
import type { EtatContenu } from '../../hooks/useContenu.ts';

/** Ce que le bouton du bandeau ouvre ; un nouvel objet à chaque demande. */
export interface DemandeReparation {
  /** `undefined` : l'éditeur entier. */
  cible: CibleEditeur | undefined;
  /** Numéros des phases à ouvrir « à corriger ». */
  phasesAReprendre: readonly number[];
  /** Les corrections lues au moment de la demande : les rangs visent la lecture suivante. */
  avant: CorrectionsContenu | null;
}

/**
 * Un seul élément : lui seul ; plusieurs d'une même liste, ou la liste entière : cette liste,
 * où ceux à reprendre s'ouvrent d'emblée, à corriger ; des listes différentes : l'éditeur
 * entier.
 */
export function demandeReparation(
  { elements, phases }: ReparationContenu,
  avant: CorrectionsContenu | null,
): DemandeReparation {
  const [premier] = elements;
  const memeListe =
    premier !== undefined &&
    elements.every((element) => element.type === premier.type);
  return {
    cible: memeListe
      ? {
          type: premier.type,
          rang: elements.length === 1 ? premier.rang : null,
        }
      : undefined,
    phasesAReprendre: phases,
    avant,
  };
}

/** L'éditeur ouvert : les intervenants servis à l'ouverture, et ce qu'il montre. */
interface Ouverture {
  intervenants: readonly string[];
  cible: CibleEditeur | undefined;
  phasesAReprendre: readonly number[];
}

interface ProprietesOngletContenu {
  contenu: EtatContenu;
  /** Étude CC : la synthèse seule, sans totaux, listes ni correction. */
  conventionCadre: boolean;
  /** Demande du bandeau en cours ; `null` : aucune. */
  reparation: DemandeReparation | null;
  /** L'éditeur qu'elle a ouvert est refermé : la demande est traitée. */
  onReparationTraitee: () => void;
}

export function OngletContenu({
  contenu,
  conventionCadre,
  reparation,
  onReparationTraitee,
}: ProprietesOngletContenu) {
  const { nomsIntervenants, phasageOuvert } = useEtude();
  // `null` : l'éditeur est fermé.
  const [ouverture, setOuverture] = useState<Ouverture | null>(null);
  // L'éditeur de la synthèse, ouvert à la place des blocs.
  const [syntheseOuverte, setSyntheseOuverte] = useState(false);
  const lu = contenu.contenu;
  const corrections =
    phasageOuvert && !conventionCadre ? contenu.corrections : null;
  // La correction n'est plus permise (incohérence qui ferme le phasage, phases retirées dans
  // l'admin) : l'éditeur se referme, et ne se rouvre pas de lui-même quand elle le redevient.
  // Ajusté au rendu, pas dans un effet (react.dev, « You might not need an effect »).
  const corrigeable = corrections !== null;
  const [corrigeableAvant, setCorrigeableAvant] = useState(corrigeable);
  if (corrigeable !== corrigeableAvant) {
    setCorrigeableAvant(corrigeable);
    if (!corrigeable) {
      setOuverture(null);
      setSyntheseOuverte(false);
    }
  }
  // Chaque demande du bandeau — un nouvel objet — ouvre l'éditeur une fois, sur la correction
  // relue depuis : celle d'avant peut dater, et ses rangs viser un autre élément. Ajusté au
  // rendu, comme ci-dessus.
  const [reparationServie, setReparationServie] =
    useState<DemandeReparation | null>(null);
  if (
    reparation !== null &&
    reparation !== reparationServie &&
    corrections !== null &&
    corrections !== reparation.avant
  ) {
    setReparationServie(reparation);
    // La demande du bandeau passe devant l'éditeur de la synthèse.
    setSyntheseOuverte(false);
    setOuverture({
      intervenants: corrections.intervenants,
      cible: reparation.cible,
      phasesAReprendre: reparation.phasesAReprendre,
    });
  }
  const erreurCorrection = contenu.erreurCorrection ? (
    <AlerteErreur erreur={contenu.erreurCorrection} />
  ) : null;

  // La synthèse se corrige à part : description, objectifs, limites, sans toucher aux listes.
  if (corrections && syntheseOuverte && lu) {
    const fermer = () => {
      setSyntheseOuverte(false);
      contenu.oublierRefus();
    };
    return (
      <Flex direction="column" gap="extra-small">
        {erreurCorrection}
        <CorrectionSynthese
          // Relue entre-temps (synchronisation, autre correction), la synthèse repart du
          // contenu en vigueur : une saisie périmée ne remplacerait pas le bloc.
          key={JSON.stringify(lu.synthese)}
          synthese={lu.synthese}
          avertissement="La correction est enregistrée sur l’étude."
          enregistrement={contenu.enregistrement}
          occupe={contenu.enregistrement}
          onEnregistrer={(synthese) => {
            void contenu.corriger({ synthese }).then((enregistree) => {
              if (enregistree) {
                fermer();
              }
            });
          }}
          onAnnuler={fermer}
        />
      </Flex>
    );
  }

  if (corrections && ouverture !== null) {
    // Une cible n'envoie que sa liste : les autres, que l'éditeur ne montre pas, ne sont ni
    // réécrites ni contrôlées — des phases renvoyées seraient écrites dans HubSpot (MET-19), et
    // refusées pour une phase à 0 JEH.
    const { cible } = ouverture;
    const envoyee = (type: CibleEditeur['type']) =>
      cible === undefined || cible.type === type;
    return (
      <Flex direction="column" gap="extra-small">
        {erreurCorrection}
        <EditeurCorrectionJson
          phases={envoyee('phase') ? corrections.phases : null}
          livrables={envoyee('livrable') ? corrections.livrables : null}
          elementsClient={
            envoyee('element_client') ? corrections.elements_client : null
          }
          optionsPhases={corrections.phases.map(({ numero, titre }) => ({
            numero,
            titre,
          }))}
          intervenants={corrections.intervenants}
          intervenantsOuverture={ouverture.intervenants}
          nomsIntervenants={nomsIntervenants}
          enregistrement={contenu.enregistrement}
          occupe={contenu.enregistrement}
          cible={ouverture.cible}
          phasesAReprendre={ouverture.phasesAReprendre}
          // L'éditeur complet ajoute, retire les phases et corrige leur prix ; une liste visée
          // seule (bouton du bandeau) se corrige en place.
          phasesModulables={cible === undefined}
          prixJeh={
            cible === undefined
              ? { defaut: corrections.prix_jeh_defaut, phases: [] }
              : null
          }
          onFermer={() => {
            setOuverture(null);
            contenu.oublierRefus();
            onReparationTraitee();
          }}
          onCorriger={contenu.corriger}
        />
      </Flex>
    );
  }

  return (
    <Flex direction="column" gap="extra-small">
      {contenu.erreur ? <AlerteErreur erreur={contenu.erreur} /> : null}
      {/* Sans contenu lu, l'échec est celui de la première lecture : la relancer. */}
      {contenu.erreur && lu === undefined ? (
        <Flex direction="row">
          <Button
            variant="secondary"
            size="sm"
            testId="relire-contenu"
            onClick={contenu.relire}
          >
            Réessayer
          </Button>
        </Flex>
      ) : null}

      {contenu.chargement ? (
        <LoadingSpinner
          label="Lecture du contenu…"
          size="extra-small"
          showLabel
        />
      ) : null}

      {erreurCorrection}

      {conventionCadre ? (
        <ContenuConventionCadre lu={lu} />
      ) : (
        <ContenuAPhases lu={lu} />
      )}
      {corrections ? (
        <Flex direction="row" gap="small" wrap="wrap">
          <Button
            variant="secondary"
            size="sm"
            testId="corriger-contenu"
            onClick={() => {
              setOuverture({
                intervenants: corrections.intervenants,
                cible: undefined,
                phasesAReprendre: [],
              });
            }}
          >
            Corriger les phases, les livrables et les éléments client
          </Button>
          {lu ? (
            <Button
              variant="secondary"
              size="sm"
              testId="corriger-synthese"
              onClick={() => {
                setSyntheseOuverte(true);
              }}
            >
              Corriger la synthèse
            </Button>
          ) : null}
        </Flex>
      ) : null}
      <AnnonceCorrection incoherences={contenu.incoherencesCreees} />
    </Flex>
  );
}

/** `undefined` : rien de lu encore ; `null` : pas de JSON — vide, comme un JSON sans phasage. */
type Lu = ContenuEtude | null | undefined;

/** Le contenu d'une convention cadre : sa description et ses objectifs, ou leur absence. */
function ContenuConventionCadre({ lu }: { lu: Lu }) {
  if (lu === undefined) {
    return null;
  }
  if (
    !lu ||
    (!lu.synthese.description && objectifsDe(lu.synthese).length === 0)
  ) {
    return (
      <EtatVide image="task" message="Aucune description, aucun objectif." />
    );
  }
  return <SyntheseConventionCadre synthese={lu.synthese} />;
}

/** Le contenu d'une étude à phases : ses totaux et ses listes, ou leur absence. */
function ContenuAPhases({ lu }: { lu: Lu }) {
  const { nomsIntervenants } = useEtude();
  if (lu === undefined) {
    return null;
  }
  const affiche =
    lu &&
    (lu.phases.length > 0 ||
      lu.livrables.length > 0 ||
      lu.elements_client.length > 0 ||
      lu.synthese.description ||
      lu.synthese.objectifs ||
      lu.synthese.limites);
  if (!lu || !affiche) {
    return (
      <EtatVide
        image="task"
        message="Aucune phase, aucun livrable : aucune analyse n’a encore été appliquée."
      />
    );
  }
  return (
    <>
      <TotauxContenu contenu={lu} />
      <BlocsContenu contenu={lu} nomsIntervenants={nomsIntervenants} />
    </>
  );
}
