/**
 * État nominal de la carte d'étude : l'en-tête, le bandeau des incohérences et sa correction,
 * puis cinq onglets — Documents, Intervenants, Contenu, Phasage, Trésorerie (§7.1). Fournit
 * l'étude à tout ce qu'il rend (`FournisseurEtude`).
 *
 * L'onglet affiché est piloté ici (`Tabs` contrôlé) : une donnée manquante « taux » de la
 * génération y mène à l'onglet Intervenants. Les réglages en place — taux de rétribution, frais —
 * sont lus à l'affichage de leur onglet, pas à l'ouverture de la carte : chaque lecture
 * resynchronise l'étude côté serveur, sous un plafond de débit partagé par tout le trafic de la
 * carte. Une lecture n'est refaite que si l'étude a été resynchronisée depuis, ou si la précédente
 * a échoué — sur « Réessayer » ou au retour sur l'onglet —, et jamais par-dessus une saisie en
 * cours.
 *
 * Les échecs d'une action s'affichent dans son onglet ; seuls ceux de l'en-tête (synchronisation,
 * correction, relecture) restent au-dessus des onglets.
 */

import { Alert, Flex, Tab, Tabs, Text } from '@hubspot/ui-extensions';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import type { ReactNode } from 'react';

import type { ElementARattacher } from '../api/types.ts';
import type { ContexteAvecEtude } from '../components/AiguillageCarte.tsx';
import type { OuvrirRattachement } from '../components/BandeauIncoherences.tsx';
import { AlerteErreur } from '../components/erreurs.tsx';
import {
  FournisseurEtude,
  type Onglet,
  type ValeurEtude,
} from '../contexte/ContexteEtude.tsx';
import { useCanalSlack } from '../hooks/useCanalSlack.ts';
import { useContenu } from '../hooks/useContenu.ts';
import { useDossierDrive } from '../hooks/useDossierDrive.ts';
import type { EtatCarte } from '../hooks/useEcrituresCarte.ts';
import { useFrais } from '../hooks/useFrais.ts';
import type { EtatPhasageCarte } from '../hooks/usePhasage.ts';
import { useRetribution } from '../hooks/useRetribution.ts';
import { EnTeteEtude } from './EnTeteEtude.tsx';
import { FournisseurFenetreGeneration } from './generation/FenetreUnique.tsx';
import {
  demandeRattachement,
  OngletContenu,
  type DemandeRattachement,
} from './onglets/OngletContenu.tsx';
import { OngletDocuments } from './onglets/OngletDocuments.tsx';
import { OngletIntervenants } from './onglets/OngletIntervenants.tsx';
import { OngletPhasage } from './onglets/OngletPhasage.tsx';
import { OngletTresorerie } from './onglets/OngletTresorerie.tsx';

const ONGLETS: readonly Onglet[] = [
  'documents',
  'intervenants',
  'contenu',
  'phasage',
  'tresorerie',
];

/** Onglets d'une étude à phases : une convention cadre n'en a pas (§5.6). */
const ONGLETS_A_PHASES: readonly Onglet[] = ['contenu', 'phasage'];

function estOnglet(valeur: unknown): valeur is Onglet {
  return ONGLETS.includes(valeur as Onglet);
}

/** Ce qu'un réglage en place (`useRetribution`, `useFrais`) expose à sa lecture. */
interface ReglageEnPlace {
  ouvrir: () => void;
  actionEnCours: string | null;
  enregistrable: boolean;
  /** Une lecture a abouti : rien à réessayer. */
  lu: boolean;
}

/**
 * Lecture d'un réglage en place, à la `version` de l'étude : lancée d'elle-même une fois par
 * version, et sur demande (`reessayer`) tant qu'aucune n'a abouti à cette version ; jamais sans
 * `permise`, pendant une action ni par-dessus une saisie en cours.
 */
function useLectureEnPlace(
  version: string,
  permise: boolean,
  { ouvrir, actionEnCours, enregistrable, lu }: ReglageEnPlace,
): (reessayer: boolean) => void {
  /** Version de la dernière lecture lancée : un échec n'est pas relancé de lui-même. */
  const demandee = useRef<string | null>(null);
  /** Version de la dernière lecture **aboutie**. */
  const lue = useRef<string | null>(null);
  useEffect(() => {
    if (lu) {
      lue.current = demandee.current;
    }
  }, [lu]);
  return useCallback(
    (reessayer: boolean) => {
      const aLire = (reessayer ? lue.current : demandee.current) !== version;
      if (aLire && permise && actionEnCours === null && !enregistrable) {
        demandee.current = version;
        ouvrir();
      }
    },
    [version, permise, actionEnCours, enregistrable, ouvrir],
  );
}

interface ProprietesEtudeMilieu {
  contexte: ContexteAvecEtude;
  carte: EtatCarte;
  phasage: EtatPhasageCarte;
  /** L'onglet Phasage est affiché : l'état du phasage se lit, puis reste suivi (`usePhasage`). */
  onPhasageAffiche: () => void;
  /**
   * Bandeau des incohérences et sa correction, partagé avec l'état sans étude ; rendu avec ce
   * qui ouvre le rattachement aux phases, ou `null` quand il n'est pas offert.
   */
  bandeau: (onRattacher: OuvrirRattachement | null) => ReactNode;
  hubspotDealId: string;
  portalId: number;
}

export function EtudeMilieu({
  contexte,
  carte,
  phasage,
  onPhasageAffiche,
  bandeau,
  hubspotDealId,
  portalId,
}: ProprietesEtudeMilieu) {
  const {
    intervenants,
    documentsEtude,
    documentsTresorerie,
    documentsTronques,
    ecritureOuverte,
    generationOuverte,
    phasageOuvert,
    typesGenerables,
    nomsIntervenants,
    appliquerContexte,
    rafraichirContexte,
    lancerExportPdf,
    exportPdfEnCours,
    erreurExportPdf,
    lancerSignature,
    lancerSuppression,
  } = carte;

  const [onglet, setOnglet] = useState<Onglet>('documents');
  const retribution = useRetribution(hubspotDealId);
  const frais = useFrais(hubspotDealId);
  const canalSlack = useCanalSlack(
    hubspotDealId,
    contexte.canal_slack_disponible && onglet === 'intervenants',
  );
  const lienDossierDrive = useDossierDrive(
    hubspotDealId,
    contexte.documents.total,
  );

  // Version de ce que les réglages en place ont lu : une resynchronisation la change, comme la
  // liste des intervenants.
  const versionSynchro = contexte.fraicheur?.sync_at ?? '';
  const versionIntervenants = `${versionSynchro}|${intervenants
    .map((intervenant) => intervenant.hubspot_contact_id)
    .join(',')}`;
  // Même condition que la colonne Taux de l'onglet Intervenants.
  const reglageTaux = ecritureOuverte && intervenants.length > 0;
  const lireTaux = useLectureEnPlace(versionIntervenants, reglageTaux, {
    ouvrir: retribution.ouvrir,
    actionEnCours: retribution.actionEnCours,
    enregistrable: retribution.enregistrable,
    lu: retribution.fenetre !== null,
  });
  const lireFrais = useLectureEnPlace(versionSynchro, ecritureOuverte, {
    ouvrir: frais.ouvrir,
    actionEnCours: frais.actionEnCours,
    enregistrable: frais.enregistrable,
    lu: frais.frais !== null,
  });
  const lireReglage = useCallback(
    (cible: Onglet, reessayer: boolean) => {
      if (cible === 'intervenants') {
        lireTaux(reessayer);
      }
      if (cible === 'tresorerie') {
        lireFrais(reessayer);
      }
    },
    [lireTaux, lireFrais],
  );
  // « Réessayer » sous l'échec d'une lecture.
  const relireTaux = useCallback(() => {
    lireTaux(true);
  }, [lireTaux]);
  const relireFrais = useCallback(() => {
    lireFrais(true);
  }, [lireFrais]);

  // Afficher un onglet lit au passage ce qu'il règle en place (taux, frais) ; l'état du phasage
  // se lit au premier affichage du sien, dans le même rendu — sans « aucune analyse » fugace.
  const choisirOnglet = useCallback(
    (suivant: Onglet) => {
      setOnglet(suivant);
      lireReglage(suivant, true);
      if (suivant === 'phasage') {
        onPhasageAffiche();
      }
    },
    [lireReglage, onPhasageAffiche],
  );

  // L'étude resynchronisée sous l'onglet affiché (« Rafraîchir la synchro », écritures levées) :
  // ce qu'il règle en place se relit, un intervenant ajouté dans HubSpot reçoit son taux.
  useEffect(() => {
    lireReglage(onglet, false);
  }, [onglet, lireReglage]);

  // Un refus pour incohérence (MET-10) : le contexte relu affiche le bandeau, et retire les
  // écritures qu'elle ferme.
  const refusIncoherence =
    retribution.refusIncoherence ||
    frais.refusIncoherence ||
    canalSlack.refusIncoherence;
  useEffect(() => {
    if (refusIncoherence) {
      rafraichirContexte();
    }
  }, [refusIncoherence, rafraichirContexte]);

  // Une convention cadre n'a pas de phases (§5.6) : ni onglet Phasage, ni onglet Contenu.
  const ongletAffiche =
    ONGLETS_A_PHASES.includes(onglet) && !contexte.phasage_attendu
      ? 'documents'
      : onglet;
  // Lu à chaque affichage de son onglet, et relu sous lui après une resynchronisation ; une
  // correction fait relire le contexte (bandeau des incohérences, livrables).
  const contenu = useContenu(
    hubspotDealId,
    ongletAffiche === 'contenu',
    versionSynchro,
    rafraichirContexte,
  );

  // HUB-10 — l'export part de l'onglet affiché : son échec s'y affiche.
  const [ongletExport, setOngletExport] = useState<Onglet>('documents');
  const exporterPdf = useCallback(
    (documentId: number) => {
      setOngletExport(ongletAffiche);
      lancerExportPdf(documentId);
    },
    [lancerExportPdf, ongletAffiche],
  );

  const typesPour = useCallback(
    (cible: string) =>
      generationOuverte
        ? typesGenerables.filter((type) => type.cible === cible)
        : [],
    [generationOuverte, typesGenerables],
  );

  const valeur = useMemo<ValeurEtude>(
    () => ({
      hubspotDealId,
      portalId,
      ecritureOuverte,
      generationOuverte,
      phasageOuvert,
      typesPour,
      nomsIntervenants,
      appliquerContexte,
      rafraichirContexte,
      exporterPdf,
      exportPdfEnCours,
      erreurExport: erreurExportPdf
        ? { onglet: ongletExport, erreur: erreurExportPdf }
        : null,
      agirSignature: lancerSignature,
      supprimerDocument: lancerSuppression,
      // HUB-05 — servi aux seuls comptes `manage` (AUTH-08), `null` pour les autres.
      lienAdmin: contexte.lien_admin,
    }),
    [
      hubspotDealId,
      portalId,
      ecritureOuverte,
      generationOuverte,
      phasageOuvert,
      typesPour,
      nomsIntervenants,
      appliquerContexte,
      rafraichirContexte,
      exporterPdf,
      exportPdfEnCours,
      erreurExportPdf,
      ongletExport,
      lancerSignature,
      lancerSuppression,
      contexte.lien_admin,
    ],
  );

  const reglerTaux = useCallback(() => {
    choisirOnglet('intervenants');
  }, [choisirOnglet]);

  // « Rattacher aux phases » (bandeau, GEN-16) : l'onglet Contenu ouvre sa correction sur les
  // éléments en cause. Offert avec la correction du contenu : une étude à phases, le phasage
  // ouvert. Le contenu est relu, même sous l'onglet déjà affiché : l'éditeur s'ouvre sur cette
  // lecture, et la demande tombe quand il se referme.
  const [rattachement, setRattachement] = useState<DemandeRattachement | null>(
    null,
  );
  const { corrections: correctionsLues, relire: relireContenu } = contenu;
  const rattacher = useCallback(
    (elements: ElementARattacher[]) => {
      setRattachement(demandeRattachement(elements, correctionsLues));
      relireContenu();
      choisirOnglet('contenu');
    },
    [choisirOnglet, correctionsLues, relireContenu],
  );
  const oublierRattachement = useCallback(() => {
    setRattachement(null);
  }, []);
  const rattachementOffert = contexte.phasage_attendu && phasageOuvert;

  return (
    <FournisseurEtude valeur={valeur}>
      <FournisseurFenetreGeneration
        onReglerTaux={reglageTaux ? reglerTaux : null}
      >
        <Flex direction="column" gap="medium">
          <EnTeteEtude
            etude={contexte.etude}
            fraicheur={contexte.fraicheur}
            drapeaux={carte}
            resynchronisationEnCours={carte.resynchronisationEnCours}
            onResynchroniser={carte.lancerResynchronisation}
          />

          {bandeau(rattachementOffert ? rattacher : null)}

          {carte.erreurResynchronisation ? (
            <AlerteErreur erreur={carte.erreurResynchronisation} />
          ) : null}
          {carte.erreurRafraichissement ? (
            <AlerteErreur erreur={carte.erreurRafraichissement} />
          ) : null}

          {/* GEN-12 — le document est généré, une diapositive reste à reprendre à la main. */}
          {contexte.avertissements.length > 0 ? (
            <Alert title="Document généré, à reprendre" variant="warning">
              {contexte.avertissements.map((avertissement) => (
                <Text key={avertissement.message}>{avertissement.message}</Text>
              ))}
            </Alert>
          ) : null}

          <Tabs
            selected={ongletAffiche}
            onSelectedChange={(choisi: string | number) => {
              if (estOnglet(choisi)) {
                choisirOnglet(choisi);
              }
            }}
            testId="onglets"
          >
            <Tab tabId="documents" title="Documents">
              <OngletDocuments
                documents={documentsEtude}
                livrables={contexte.livrables}
                tronques={documentsTronques}
                lienDossierDrive={lienDossierDrive}
              />
            </Tab>
            <Tab tabId="intervenants" title="Intervenants">
              <OngletIntervenants
                intervenants={intervenants}
                retribution={retribution}
                onRelire={relireTaux}
                canalSlack={contexte.canal_slack_disponible ? canalSlack : null}
              />
            </Tab>
            {contexte.phasage_attendu ? (
              <Tab tabId="contenu" title="Contenu">
                <OngletContenu
                  contenu={contenu}
                  rattachement={rattachement}
                  onRattachementTraite={oublierRattachement}
                />
              </Tab>
            ) : null}
            {contexte.phasage_attendu ? (
              <Tab tabId="phasage" title="Analyse">
                <OngletPhasage phasage={phasage} />
              </Tab>
            ) : null}
            <Tab tabId="tresorerie" title="Trésorerie">
              <OngletTresorerie
                documents={documentsTresorerie}
                frais={frais}
                onRelire={relireFrais}
              />
            </Tab>
          </Tabs>
        </Flex>
      </FournisseurFenetreGeneration>
    </FournisseurEtude>
  );
}
