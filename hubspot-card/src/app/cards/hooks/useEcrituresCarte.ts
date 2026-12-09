/**
 * Écritures de la carte portées par le contexte : création d'étude (§5.1.1), resynchronisation
 * (HUB-04), correction d'incohérence (§5.1.1), export PDF (HUB-10), actions de signature
 * électronique (SIG-04, SIG-08), suppression d'un document (HUB-13) et rattachement d'un
 * document orphelin à son livrable (MET-20).
 *
 * Chacune rend le contexte complet, que ce hook remet à la lecture (`appliquerContexte` de
 * `useContexteCarte`) : il ne tient lui-même que l'état de ses boutons et leurs échecs.
 */

import { useCallback, useMemo, useState } from 'react';

import {
  ErreurApi,
  agirSignature,
  corriger,
  creerEtude,
  exporterPdf,
  normaliserErreur,
  rattacherLivrable,
  resynchroniser,
  supprimerDocument,
} from '../api/client.ts';
import {
  CODE_CONFLICT,
  type ActionSignature,
  type ContexteCarte,
  type CorrectionCarte,
} from '../api/types.ts';
import type { EtatContexteCarte } from './useContexteCarte.ts';

/** Ce que les écritures demandent à la lecture du contexte (`useContexteCarte`). */
export interface LectureContexte {
  appliquerContexte: (contexte: ContexteCarte) => void;
  rafraichirContexte: () => void;
  recharger: () => void;
}

/** État complet de la carte d'étude : la lecture du contexte et ses écritures, réunies. */
export type EtatCarte = EtatContexteCarte & EtatEcrituresCarte;

/**
 * Suite d'une écriture confirmée dans une fenêtre : `appliquer` pose le contexte rendu, ce qui
 * démonte le déclencheur de la fenêtre. La fenêtre se referme donc d'abord et n'appelle
 * `appliquer` qu'une fois fermée (`useFermetureFenetre`).
 */
export type AuSucces = (appliquer: () => void) => void;

export interface EtatEcrituresCarte {
  /** Vrai pendant l'exécution de « Rafraîchir la synchro » (HUB-04). */
  resynchronisationEnCours: boolean;
  /** Échec de la dernière resynchronisation, signalé sans masquer le reste de la carte. */
  erreurResynchronisation: ErreurApi | null;
  /** Vrai pendant la création de l'étude depuis l'état vide (§5.1.1). */
  creationEnCours: boolean;
  /** Échec de la dernière création, affiché dans l'état vide avec la conduite à tenir. */
  erreurCreation: ErreurApi | null;
  /** L'action de la correction en cours d'application ; `null` : aucune. */
  correctionEnCours: CorrectionCarte['action'] | null;
  /** Échec de la dernière correction, affiché sous le bandeau d'incohérence. */
  erreurCorrection: ErreurApi | null;
  /**
   * HUB-10 — identifiant du document dont l'export PDF est en cours, pour n'animer que **son**
   * bouton : plusieurs documents sont affichés côte à côte. `null` quand aucun export ne tourne.
   */
  exportPdfEnCours: number | null;
  /** Échec du dernier export PDF, signalé sans effacer les listes déjà affichées (NFR-06). */
  erreurExportPdf: ErreurApi | null;
  lancerResynchronisation: () => void;
  /** HUB-10 — exporte un document généré en PDF (GEN-05) ; le contexte rendu porte le lien. */
  lancerExportPdf: (documentId: number) => void;
  /**
   * SIG-04, SIG-08 — envoie, annule ou relance la signature d'un document. Résout `null` au
   * succès (le contexte rendu, suivi compris, est appliqué), l'erreur sur un refus : la fenêtre
   * de confirmation, qui tient son propre état, l'affiche et ne se referme qu'au succès.
   * Au succès, `auSucces` reçoit l'application de ce contexte (cf. `AuSucces`).
   */
  lancerSignature: (
    action: ActionSignature,
    documentId: number,
    auSucces: AuSucces,
  ) => Promise<ErreurApi | null>;
  /** HUB-13 — supprime un document non signé, depuis sa fenêtre ; comme `lancerSignature`. */
  lancerSuppression: (
    documentId: number,
    auSucces: AuSucces,
  ) => Promise<ErreurApi | null>;
  /** MET-20 — rattache les documents d'un orphelin à un livrable ; résout `null` au succès. */
  lancerRattachement: (
    documentIds: readonly number[],
    livrableId: string,
  ) => Promise<ErreurApi | null>;
  lancerCreation: () => void;
  lancerCorrection: (action: CorrectionCarte['action']) => void;
  /**
   * Le `recharger` de la lecture, qui efface aussi les échecs de resynchronisation et de
   * correction affichés au-dessus des onglets : ils ne survivent pas au rechargement.
   */
  recharger: () => void;
}

export function useEcrituresCarte(
  hubspotDealId: string,
  { appliquerContexte, rafraichirContexte, recharger: relire }: LectureContexte,
): EtatEcrituresCarte {
  const [resynchronisationEnCours, setResynchronisationEnCours] =
    useState(false);
  const [erreurResynchronisation, setErreurResynchronisation] =
    useState<ErreurApi | null>(null);
  const [creationEnCours, setCreationEnCours] = useState(false);
  const [erreurCreation, setErreurCreation] = useState<ErreurApi | null>(null);
  const [correctionEnCours, setCorrectionEnCours] = useState<
    CorrectionCarte['action'] | null
  >(null);
  const [erreurCorrection, setErreurCorrection] = useState<ErreurApi | null>(
    null,
  );
  const [exportPdfEnCours, setExportPdfEnCours] = useState<number | null>(null);
  const [erreurExportPdf, setErreurExportPdf] = useState<ErreurApi | null>(
    null,
  );

  const recharger = useCallback(() => {
    setErreurResynchronisation(null);
    setErreurCorrection(null);
    relire();
  }, [relire]);

  const lancerResynchronisation = useCallback(() => {
    void (async () => {
      setResynchronisationEnCours(true);
      setErreurResynchronisation(null);
      try {
        // La réponse est le contexte relu après écriture, fraîcheur réelle comprise — date ET
        // provenance (HUB-04, MET-08) : rien d'optimiste à l'appliquer tel quel.
        appliquerContexte(await resynchroniser(hubspotDealId));
      } catch (cause) {
        // L'échec d'une resynchronisation n'efface pas ce qui est déjà affiché : la carte reste
        // lisible et signale l'incident au-dessus des onglets (NFR-06, MET-14, MET-15).
        setErreurResynchronisation(normaliserErreur(cause));
      } finally {
        setResynchronisationEnCours(false);
      }
    })();
  }, [hubspotDealId, appliquerContexte]);

  /**
   * §5.1.1 — crée l'étude de la transaction depuis l'état vide ; la réponse est le contexte de
   * l'étude créée.
   *
   * Un refus (nom ou type de contrat à corriger, identifiant déjà attribué) est affiché dans
   * l'état vide avec la conduite à tenir ; il n'efface rien. Un identifiant en double consigne
   * une incohérence côté serveur : seul un refus fait donc relire le contexte, pour qu'elle
   * apparaisse dans le bandeau.
   */
  const lancerCreation = useCallback(() => {
    void (async () => {
      setCreationEnCours(true);
      setErreurCreation(null);
      try {
        appliquerContexte(await creerEtude(hubspotDealId));
      } catch (cause) {
        setErreurCreation(normaliserErreur(cause));
        rafraichirContexte();
      } finally {
        setCreationEnCours(false);
      }
    })();
  }, [hubspotDealId, appliquerContexte, rafraichirContexte]);

  /**
   * §5.1.1 — applique la correction choisie (l'étude suit HubSpot, ou l'inverse) ; la réponse est le contexte
   * corrigé : l'incohérence levée, le bandeau disparaît et les écritures se débloquent.
   *
   * Un refus (identifiant pris entre-temps, convention cadre introuvable…) est affiché sous le
   * bandeau avec la conduite à tenir, sans rien effacer.
   */
  const lancerCorrection = useCallback(
    (action: CorrectionCarte['action']) => {
      void (async () => {
        setCorrectionEnCours(action);
        setErreurCorrection(null);
        try {
          appliquerContexte(await corriger(hubspotDealId, action));
        } catch (cause) {
          setErreurCorrection(normaliserErreur(cause));
        } finally {
          setCorrectionEnCours(null);
        }
      })();
    },
    [hubspotDealId, appliquerContexte],
  );

  /**
   * HUB-10 — export PDF d'un document généré (GEN-05). La réponse est le contexte relu après
   * écriture : le lien du PDF y est, à côté du document.
   *
   * Un refus n'efface rien (NFR-06) : il est signalé au-dessus des onglets, comme celui d'une
   * resynchronisation. Le serveur refuse l'export d'un document qu'ETIC Docs n'a pas produit —
   * la carte ne propose l'action que sur un document `genere`, mais c'est lui qui fait autorité.
   */
  const lancerExportPdf = useCallback(
    (documentId: number) => {
      void (async () => {
        setExportPdfEnCours(documentId);
        setErreurExportPdf(null);
        try {
          appliquerContexte(await exporterPdf(hubspotDealId, documentId));
        } catch (cause) {
          setErreurExportPdf(normaliserErreur(cause));
        } finally {
          setExportPdfEnCours(null);
        }
      })();
    },
    [hubspotDealId, appliquerContexte],
  );

  /**
   * SIG-04, SIG-08 — envoi en signature, annulation ou relance, chacun confirmé par sa fenêtre.
   * La réponse est le contexte relu après écriture : statut du document et suivi des signataires.
   *
   * Un refus (`409` : signataire manquant, emplacement de signature absent, crédits épuisés,
   * envoi déjà clos…) porte un message rédigé par le serveur ; il reste dans la fenêtre, qui ne
   * se referme pas. Un refus `409` dit un état qui a changé (envoi clos par le prestataire, dont
   * l'issue vient d'être appliquée) : le contexte est relu sans masquer la carte.
   */
  const confirmer = useCallback(
    async (
      ecrire: () => Promise<ContexteCarte>,
      auSucces?: AuSucces,
    ): Promise<ErreurApi | null> => {
      try {
        const contexte = await ecrire();
        const appliquer = () => {
          appliquerContexte(contexte);
        };
        if (auSucces) {
          auSucces(appliquer);
        } else {
          appliquer();
        }
        return null;
      } catch (cause) {
        const erreur = normaliserErreur(cause);
        if (erreur.code === CODE_CONFLICT) {
          rafraichirContexte();
        }
        return erreur;
      }
    },
    [appliquerContexte, rafraichirContexte],
  );

  const lancerSignature = useCallback(
    (action: ActionSignature, documentId: number, auSucces: AuSucces) =>
      confirmer(
        () => agirSignature(action, hubspotDealId, documentId),
        auSucces,
      ),
    [hubspotDealId, confirmer],
  );

  /**
   * HUB-13 — suppression d'un document non signé, confirmée par sa fenêtre : le contexte rendu
   * ne le porte plus. Un refus `409` (signé ou envoyé en signature entre-temps) reste dans la
   * fenêtre, et le contexte est relu, comme pour la signature.
   */
  const lancerSuppression = useCallback(
    (documentId: number, auSucces: AuSucces) =>
      confirmer(() => supprimerDocument(hubspotDealId, documentId), auSucces),
    [hubspotDealId, confirmer],
  );

  /**
   * MET-20 — rattache les documents d'un livrable orphelin à un livrable de l'étude, tout ou
   * rien : le contexte rendu les range sous ce livrable. Un refus (livrable déjà pourvu, `409`)
   * reste à côté du choix ; pas de fenêtre à refermer.
   */
  const lancerRattachement = useCallback(
    (documentIds: readonly number[], livrableId: string) =>
      confirmer(() =>
        rattacherLivrable(hubspotDealId, documentIds, livrableId),
      ),
    [hubspotDealId, confirmer],
  );

  return useMemo(
    () => ({
      resynchronisationEnCours,
      erreurResynchronisation,
      creationEnCours,
      erreurCreation,
      correctionEnCours,
      erreurCorrection,
      exportPdfEnCours,
      erreurExportPdf,
      lancerResynchronisation,
      lancerExportPdf,
      lancerSignature,
      lancerSuppression,
      lancerRattachement,
      lancerCreation,
      lancerCorrection,
      recharger,
    }),
    [
      resynchronisationEnCours,
      erreurResynchronisation,
      creationEnCours,
      erreurCreation,
      correctionEnCours,
      erreurCorrection,
      exportPdfEnCours,
      erreurExportPdf,
      lancerResynchronisation,
      lancerExportPdf,
      lancerSignature,
      lancerSuppression,
      lancerRattachement,
      lancerCreation,
      lancerCorrection,
      recharger,
    ],
  );
}
