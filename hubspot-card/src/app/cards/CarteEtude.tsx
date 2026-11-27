/**
 * Carte d'étude ETIC Docs — colonne du milieu de la fiche Transaction HubSpot (cahier des charges
 * §7.1, §15.31). Point d'entrée déclaré dans `etic-docs-etude-hsmeta.json`.
 *
 * Elle porte **toutes** les actions de l'étude : l'en-tête (HUB-04, HUB-05), le bandeau des
 * incohérences et sa correction (§5.1.1), puis cinq onglets — Documents (HUB-01, HUB-08,
 * HUB-10, MET-20), Intervenants (HUB-03, HUB-09, HUB-12), Contenu (lecture seule), Analyse
 * (HUB-07) et Trésorerie (HUB-02, HUB-11). Une action interdite est masquée, l'en-tête dit
 * pourquoi.
 *
 * Mêmes contraintes que la carte de droite (`CarteResume.tsx`) : composants du SDK
 * seuls (CHA-02), appels par `hubspot.fetch()` seuls (`api/client.ts`, AUTH-03), un rendu explicite
 * par état (`AiguillageCarte`, NFR-06).
 *
 * ## Composition
 * La lecture du contexte (`useContexteCarte`), ses écritures (`useEcrituresCarte`) et le phasage
 * (`usePhasage`) sont montés ici, une fois, au-dessus de l'aiguillage. La mise en page vit dans
 * `milieu/`, qui fournit l'étude aux onglets (`FournisseurEtude`).
 */

import { hubspot } from '@hubspot/ui-extensions';
import { useCallback, useMemo, useState } from 'react';

import { AiguillageCarte } from './components/AiguillageCarte.tsx';
import {
  BandeauIncoherences,
  type OuvrirOnglet,
  type OuvrirReparation,
} from './components/BandeauIncoherences.tsx';
import { AlerteErreur } from './components/erreurs.tsx';
import type { EmplacementOnglet, ProprietesExtension } from './extension.ts';
import { useContexteCarte } from './hooks/useContexteCarte.ts';
import {
  useEcrituresCarte,
  type EtatCarte,
} from './hooks/useEcrituresCarte.ts';
import { usePhasage } from './hooks/usePhasage.ts';
import { EtudeMilieu } from './milieu/EtudeMilieu.tsx';
import { SansEtude } from './milieu/SansEtude.tsx';
import { parcoursAnalyse } from './phasage.ts';

/**
 * `actions` ouvre la page de dépôt du phasage dans une fenêtre HubSpot (`openIframeModal`,
 * AUTH-09) et referme les fenêtres de la carte (`closeOverlay`).
 */
hubspot.extend<EmplacementOnglet>(({ context, actions }) => (
  <CarteEtude context={context} actions={actions} />
));

/** Exportée pour les tests (`CarteEtude.test.tsx`) ; HubSpot ne monte que `hubspot.extend`. */
export function CarteEtude({
  context,
  actions,
}: ProprietesExtension<EmplacementOnglet>) {
  // `objectTypes` du fichier de configuration garantit une fiche Transaction.
  const hubspotDealId = String(context.crm.objectId);
  const portalId = context.portal.id;

  const lecture = useContexteCarte(hubspotDealId);
  // Les écritures rendent le contexte complet, appliqué par la lecture ; leur `recharger`
  // enveloppe celui de la lecture, qu'il remplace donc ici. Les deux états sont mémoïsés :
  // leur réunion ne change qu'avec l'un d'eux.
  const ecritures = useEcrituresCarte(hubspotDealId, lecture);
  const carte = useMemo<EtatCarte>(
    () => ({ ...lecture, ...ecritures }),
    [lecture, ecritures],
  );

  /*
   * AUTH-09 — la page de dépôt n'a pas de session, son jeton à usage unique lui suffit. Il n'y a
   * rien à refermer avant : le phasage se déroule dans son onglet. La fermeture de la fenêtre rend
   * la main à la carte, qui relit l'état de l'analyse. Une étude CC n'y dépose que sa CC (§5.6).
   */
  const avecEtude = Boolean(carte.contexte?.etude);
  // Le parcours de l'analyse, choisi une fois ici et passé à l'onglet qui le montre.
  const parcours = parcoursAnalyse(carte.contexte ?? null);
  const { titreDepot } = parcours;
  const ouvrirPageDepot = useCallback(
    (url: string, auRetour: () => void) => {
      actions.openIframeModal(
        { uri: url, title: titreDepot, width: 720, height: 640 },
        auRetour,
      );
    },
    [actions, titreDepot],
  );

  // HUB-07 — l'analyse a son propre appel (NFR-10), lancé au premier affichage de l'onglet
  // Analyse — une convention cadre comprise, analysée à partir de sa CC (§5.6). Monté ici,
  // au-dessus de l'aiguillage : le suivi d'une analyse survit à un changement d'onglet.
  const [phasageAffiche, setPhasageAffiche] = useState(false);
  const signalerPhasageAffiche = useCallback(() => {
    setPhasageAffiche(true);
  }, []);
  const phasage = usePhasage(hubspotDealId, {
    // Sans étude, la route répondrait `404` (HUB-06).
    actif: carte.statut === 'pret' && avecEtude && phasageAffiche,
    rafraichirContexte: carte.rafraichirContexte,
    ouvrirPageDepot,
  });

  // §5.1.1, MET-15 — incohérences ouvertes et correction proposée, au-dessus de tout : la
  // correction est offerte même écritures suspendues, c'est elle qui les débloque. La
  // correction du contenu s'ouvre dans l'onglet Contenu : seule une étude en offre une.
  const bandeau = (
    onReparer: OuvrirReparation | null,
    reparationBloquee = false,
    onAller: OuvrirOnglet | null = null,
  ) => (
    <BandeauIncoherences
      incoherences={carte.incoherences}
      verificationMontants={carte.contexte?.verification_montants ?? null}
      corrections={carte.corrections}
      correctionEnCours={carte.correctionEnCours}
      erreurCorrection={carte.erreurCorrection}
      onCorriger={carte.lancerCorrection}
      onReparer={onReparer}
      reparationBloquee={reparationBloquee}
      onAller={onAller}
      onResynchroniser={
        carte.synchroOuverte && carte.contexte?.etude
          ? carte.lancerResynchronisation
          : null
      }
      resynchronisationEnCours={carte.resynchronisationEnCours}
    />
  );

  return (
    <AiguillageCarte
      etat={carte}
      sansEtude={
        <SansEtude
          peutEcrire={carte.peutEcrire}
          verificationEnCours={carte.verificationEnCours}
          ecritureOuverte={carte.ecritureOuverte}
          creationEnCours={carte.creationEnCours}
          erreurCreation={carte.erreurCreation}
          onCreer={carte.lancerCreation}
        >
          {bandeau(null)}
          {carte.erreurRafraichissement ? (
            <AlerteErreur erreur={carte.erreurRafraichissement} />
          ) : null}
        </SansEtude>
      }
    >
      {(contexte) => (
        <EtudeMilieu
          contexte={contexte}
          carte={carte}
          phasage={phasage}
          parcours={parcours}
          onPhasageAffiche={signalerPhasageAffiche}
          bandeau={bandeau}
          hubspotDealId={hubspotDealId}
          portalId={portalId}
        />
      )}
    </AiguillageCarte>
  );
}
