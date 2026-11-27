/**
 * État nominal de la carte d'étude : l'en-tête, le bandeau des incohérences et sa correction,
 * puis cinq onglets — Documents, Intervenants, Contenu, Analyse, Trésorerie (§7.1) —, une
 * convention cadre comprise. Fournit l'étude à tout ce qu'il rend (`FournisseurEtude`).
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

import { Alert, Button, Flex, Tab, Tabs, Text } from '@hubspot/ui-extensions';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import type { ReactNode } from 'react';

import { ETATS_ANALYSE_OUVERTS, type ReparationContenu } from '../api/types.ts';
import type { ContexteAvecEtude } from '../components/AiguillageCarte.tsx';
import type {
  OuvrirOnglet,
  OuvrirReparation,
} from '../components/BandeauIncoherences.tsx';
import { AlerteErreur } from '../components/erreurs.tsx';
import { BalisesNonRemplacees } from '../components/generation/BalisesNonRemplacees.tsx';
import {
  FournisseurEtude,
  type Onglet,
  type ValeurEtude,
} from '../contexte/ContexteEtude.tsx';
import { useCanalSlack } from '../hooks/useCanalSlack.ts';
import { useContenu } from '../hooks/useContenu.ts';
import { useDossierDrive } from '../hooks/useDossierDrive.ts';
import type { EtatCarte } from '../hooks/useEcrituresCarte.ts';
import { useAcompteClient } from '../hooks/useAcompteClient.ts';
import { useFrais } from '../hooks/useFrais.ts';
import type { EtatPhasageCarte } from '../hooks/usePhasage.ts';
import type { ParcoursAnalyse } from '../phasage.ts';
import { useRetribution } from '../hooks/useRetribution.ts';
import { EnTeteEtude } from './EnTeteEtude.tsx';
import { FournisseurFenetreGeneration } from './generation/FenetreUnique.tsx';
import {
  demandeReparation,
  OngletContenu,
  type DemandeReparation,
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
 * `permise`, pendant une action ni par-dessus une saisie en cours. `forcer` relit même ce qui
 * est lu à cette version. Rend vrai si la lecture vient de partir ou si une action du réglage
 * est en cours.
 */
function useLectureEnPlace(
  version: string,
  permise: boolean,
  { ouvrir, actionEnCours, enregistrable, lu }: ReglageEnPlace,
): (reessayer: boolean, forcer?: boolean) => boolean {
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
    (reessayer: boolean, forcer = false) => {
      const aLire =
        forcer || (reessayer ? lue.current : demandee.current) !== version;
      if (aLire && permise && actionEnCours === null && !enregistrable) {
        demandee.current = version;
        ouvrir();
        return true;
      }
      return actionEnCours !== null;
    },
    [version, permise, actionEnCours, enregistrable, ouvrir],
  );
}

type LectureEnPlace = (reessayer: boolean, forcer?: boolean) => boolean;

/**
 * Lecture de l'onglet Trésorerie : les frais, puis l'acompte. Les montants de l'acompte se
 * calculent sur le total du JSON d'étude, que la lecture des frais resynchronise et que leur
 * enregistrement réécrit : lu avec eux, il daterait d'avant. Il attend donc la fin de toute
 * action sur les frais pour se relire, forcé, dès qu'aucune action de l'acompte ne tourne ; sans
 * action des frais, il se lit comme tout réglage en place. La lecture forcée marque la version
 * lue : celle qui suit ne repart pas, quel que soit l'ordre des effets.
 */
function useLectureTresorerie(
  lireFrais: LectureEnPlace,
  lireAcompte: LectureEnPlace,
  actionFrais: string | null,
  actionAcompte: string | null,
): (reessayer: boolean) => void {
  /** Une action sur les frais est attendue : l'acompte se lira à sa fin, pas avant. */
  const attendreFrais = useRef(false);
  const aRelire = useRef(false);
  const precedente = useRef(actionFrais);
  useEffect(() => {
    if (precedente.current !== null && actionFrais === null) {
      attendreFrais.current = false;
      aRelire.current = true;
    }
    precedente.current = actionFrais;
    if (aRelire.current && actionAcompte === null) {
      aRelire.current = false;
      lireAcompte(true, true);
    }
  }, [actionFrais, actionAcompte, lireAcompte]);
  return useCallback(
    (reessayer: boolean) => {
      if (lireFrais(reessayer)) {
        attendreFrais.current = true;
      } else if (!attendreFrais.current) {
        lireAcompte(reessayer);
      }
    },
    [lireFrais, lireAcompte],
  );
}

interface ProprietesEtudeMilieu {
  contexte: ContexteAvecEtude;
  carte: EtatCarte;
  phasage: EtatPhasageCarte;
  /** Le parcours de l'analyse, choisi par la carte depuis le contexte : une convention cadre
   *  (§5.6) a ses onglets Contenu et Analyse réduits à sa synthèse et à l'analyse de sa CC. */
  parcours: ParcoursAnalyse;
  /** L'onglet Phasage est affiché : l'état du phasage se lit, puis reste suivi (`usePhasage`). */
  onPhasageAffiche: () => void;
  /**
   * Bandeau des incohérences et sa correction, partagé avec l'état sans étude ; rendu avec ce
   * qui ouvre la correction du contenu, ou `null` quand elle n'est pas offerte — grisée
   * (`reparationBloquee`) quand une autre incohérence la ferme ; `onAller` ouvre l'onglet où
   * une incohérence se corrige (`destination`).
   */
  bandeau: (
    onReparer: OuvrirReparation | null,
    reparationBloquee: boolean,
    onAller: OuvrirOnglet | null,
  ) => ReactNode;
  hubspotDealId: string;
  portalId: number;
}

export function EtudeMilieu({
  contexte,
  carte,
  phasage,
  parcours,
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
    synchroOuverte,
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
    lancerRattachement,
  } = carte;

  const [onglet, setOnglet] = useState<Onglet>('documents');
  const retribution = useRetribution(hubspotDealId);
  const frais = useFrais(hubspotDealId);
  const acompteClient = useAcompteClient(hubspotDealId);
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
  // Les saisies de l'acompte et du type de client vivent dans leurs composants : rien n'y est
  // « enregistrable » au sens d'une lecture qui les écraserait. Ouverts comme les fenêtres de
  // génération, qu'un phasage incohérent seul ne ferme pas (MET-10).
  const lireAcompteClient = useLectureEnPlace(
    versionSynchro,
    generationOuverte,
    {
      ouvrir: acompteClient.ouvrir,
      actionEnCours: acompteClient.actionEnCours,
      enregistrable: false,
      lu: acompteClient.lu !== null,
    },
  );
  const lireTresorerie = useLectureTresorerie(
    lireFrais,
    lireAcompteClient,
    frais.actionEnCours,
    acompteClient.actionEnCours,
  );
  const lireReglage = useCallback(
    (cible: Onglet, reessayer: boolean) => {
      if (cible === 'intervenants') {
        lireTaux(reessayer);
      }
      if (cible === 'tresorerie') {
        lireTresorerie(reessayer);
      }
    },
    [lireTaux, lireTresorerie],
  );
  // « Réessayer » sous l'échec d'une lecture.
  const relireTaux = useCallback(() => {
    lireTaux(true);
  }, [lireTaux]);
  const relireFrais = useCallback(() => {
    lireFrais(true);
  }, [lireFrais]);
  const relireAcompteClient = useCallback(() => {
    lireAcompteClient(true);
  }, [lireAcompteClient]);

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
    acompteClient.refusIncoherence ||
    canalSlack.refusIncoherence;
  useEffect(() => {
    if (refusIncoherence) {
      rafraichirContexte();
    }
  }, [refusIncoherence, rafraichirContexte]);

  // Lu à chaque affichage de son onglet, et relu sous lui après une resynchronisation ; une
  // correction fait relire le contexte (bandeau des incohérences, livrables).
  const contenu = useContenu(
    hubspotDealId,
    onglet === 'contenu',
    versionSynchro,
    rafraichirContexte,
  );

  // HUB-10 — l'export part de l'onglet affiché : son échec s'y affiche.
  const [ongletExport, setOngletExport] = useState<Onglet>('documents');
  const exporterPdf = useCallback(
    (documentId: number) => {
      setOngletExport(onglet);
      lancerExportPdf(documentId);
    },
    [lancerExportPdf, onglet],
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
      synchroOuverte,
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
      rattacherLivrable: lancerRattachement,
      // HUB-05 — servi aux seuls comptes `manage` (AUTH-08), `null` pour les autres.
      lienAdmin: contexte.lien_admin,
    }),
    [
      hubspotDealId,
      portalId,
      synchroOuverte,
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
      lancerRattachement,
      contexte.lien_admin,
    ],
  );

  // Le bouton d'une incohérence qui se répare dans le contenu (bandeau : répartition des JEH,
  // rattachement aux phases) : l'onglet Contenu ouvre sa correction sur les éléments en cause.
  // Offert avec la correction du contenu : une étude à phases, le phasage ouvert. Le contenu
  // est relu, même sous l'onglet déjà affiché : l'éditeur s'ouvre sur cette lecture, et la
  // demande tombe quand il se referme.
  const [reparation, setReparation] = useState<DemandeReparation | null>(null);
  const { corrections: correctionsLues, relire: relireContenu } = contenu;
  const reparer = useCallback(
    (demandee: ReparationContenu) => {
      setReparation(demandeReparation(demandee, correctionsLues));
      relireContenu();
      choisirOnglet('contenu');
    },
    [choisirOnglet, correctionsLues, relireContenu],
  );
  const oublierReparation = useCallback(() => {
    setReparation(null);
  }, []);
  const reparationOfferte = contexte.phasage_attendu && phasageOuvert;

  // Le bouton d'une donnée manquante de la fenêtre de génération (`destination`) : seulement
  // vers un onglet qui offre la correction — les taux réglables, la synthèse corrigeable,
  // l'analyse ouverte.
  const allerDepuisFenetre = useCallback(
    (cible: Onglet) => {
      const offert =
        (cible === 'intervenants' && reglageTaux) ||
        (cible === 'contenu' && reparationOfferte) ||
        (cible === 'phasage' && phasageOuvert) ||
        cible === 'documents' ||
        cible === 'tresorerie';
      return offert
        ? () => {
            choisirOnglet(cible);
          }
        : null;
    },
    [choisirOnglet, phasageOuvert, reglageTaux, reparationOfferte],
  );
  // Contexte jamais importé : signalé hors de l'onglet Analyse, qui l'importe, et tu dès qu'une
  // analyse est ouverte (état lu à la première visite de l'onglet) — elle dit où en est l'import.
  const analyseOuverte =
    phasage.analyse !== null &&
    ETATS_ANALYSE_OUVERTS.includes(phasage.analyse.etat);
  const sansContexte =
    contexte.contexte_manquant && onglet !== 'phasage' && !analyseOuverte;
  // Un compte qui écrit, mais une autre incohérence ferme le phasage : le bouton reste, grisé,
  // pour que la consigne qui le cite ne renvoie pas à rien.
  const reparationBloquee =
    contexte.phasage_attendu && carte.synchroOuverte && !phasageOuvert;

  return (
    <FournisseurEtude valeur={valeur}>
      <FournisseurFenetreGeneration onAller={allerDepuisFenetre}>
        <Flex direction="column" gap="medium">
          <EnTeteEtude
            etude={contexte.etude}
            fraicheur={contexte.fraicheur}
            drapeaux={carte}
            resynchronisationEnCours={carte.resynchronisationEnCours}
            onResynchroniser={carte.lancerResynchronisation}
          />

          {/* Une destination mène à une correction : un compte `read` ne l'a pas (AUTH-06). */}
          {bandeau(
            reparationOfferte ? reparer : null,
            reparationBloquee,
            carte.peutEcrire ? choisirOnglet : null,
          )}

          {carte.erreurResynchronisation ? (
            <AlerteErreur erreur={carte.erreurResynchronisation} />
          ) : null}
          {carte.erreurRafraichissement ? (
            <AlerteErreur erreur={carte.erreurRafraichissement} />
          ) : null}

          {/* GEN-12, GEN-19 — le document est généré, une diapositive ou une photo reste à
              reprendre à la main. */}
          {contexte.avertissements.length > 0 ? (
            <Alert title="Document généré, à reprendre" variant="warning">
              {contexte.avertissements.map((avertissement) => (
                <Text key={avertissement.message}>{avertissement.message}</Text>
              ))}
            </Alert>
          ) : null}

          {/* GEN-21 — génération forcée : ce qui n'a pas été rempli, et où le compléter. */}
          <BalisesNonRemplacees donnees={contexte.balises_non_remplacees} />

          {sansContexte ? (
            <Alert title="Contexte manquant" variant="warning">
              <Flex direction="column" gap="small">
                <Text>
                  Aucune analyse n&apos;a encore été appliquée à cette étude :
                  les documents générés auront de nombreuses données manquantes.
                </Text>
                {phasageOuvert ? (
                  <Flex direction="row" gap="small" wrap="wrap">
                    <Button
                      variant="primary"
                      size="sm"
                      testId="importer-contexte"
                      onClick={() => {
                        choisirOnglet('phasage');
                      }}
                    >
                      Importer le contexte
                    </Button>
                  </Flex>
                ) : null}
              </Flex>
            </Alert>
          ) : null}

          <Tabs
            selected={onglet}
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
            <Tab tabId="contenu" title="Contenu">
              <OngletContenu
                contenu={contenu}
                conventionCadre={parcours.conventionCadre}
                reparation={reparation}
                onReparationTraitee={oublierReparation}
              />
            </Tab>
            <Tab tabId="phasage" title="Analyse">
              <OngletPhasage phasage={phasage} parcours={parcours} />
            </Tab>
            <Tab tabId="tresorerie" title="Trésorerie">
              <OngletTresorerie
                documents={documentsTresorerie}
                frais={frais}
                onRelire={relireFrais}
                acompteClient={acompteClient}
                onRelireAcompteClient={relireAcompteClient}
                onOuvrirAnalyse={
                  phasageOuvert
                    ? () => {
                        choisirOnglet('phasage');
                      }
                    : null
                }
              />
            </Tab>
          </Tabs>
        </Flex>
      </FournisseurFenetreGeneration>
    </FournisseurEtude>
  );
}
