/**
 * Génération d'un document depuis la carte (HUB-08, HUB-09, §5.5).
 *
 * **La simulation d'abord, toujours.** C'est elle qui dit si la génération est possible, ce que la
 * fenêtre doit demander (`demandes`, §5.7 : intervenant ou livrable à désigner, confirmation d'une
 * régénération), ce qui manque et où le corriger (GEN-04) — un taux de rétribution manquant
 * compris, qui se règle dans la fenêtre « Rétribution » (GEN-08, `useRetribution`) —, et si un
 * document de ce type sera remplacé ou doublé (GEN-06). Aucun écran de ce parcours n'affiche
 * « Générer » avant d'avoir reçu un aperçu : un utilisateur ne doit pas découvrir un refus après
 * avoir cliqué.
 *
 * **Le serveur décide de ce que la fenêtre demande** ; ce hook ne fait que tenir les réponses. Une
 * désignation répondue relance aussitôt la simulation : l'aperçu précédent portait sur une autre
 * cible. La confirmation, elle, ne part qu'avec la génération. L'acompte d'une PC, CE ou BC
 * (GEN-18) s'enregistre à part, avant la génération : sa route rend l'aperçu recalculé.
 *
 * Un aperçu par **cible** : changer de type ou de réponse relance la simulation, et rien de
 * l'aperçu précédent ne survit. **Seule la dernière demande est reçue** : une simulation ou un
 * enregistrement de fenêtre dépassé par une demande plus récente (une autre désignation, un
 * autre type, la fenêtre refermée) voit sa réponse ignorée, refus compris — sans quoi une
 * réponse arrivée en retard remplacerait l'aperçu, et la cible avec lui : un PVFR serait généré
 * pour le livrable choisi avant. Le type envoyé à la génération est celui que l'aperçu porte
 * (`type_document_id`), et les désignations celles de ses demandes, jamais l'état de l'écran —
 * sans quoi un aperçu et une génération pourraient porter sur deux documents différents.
 *
 * Une instance par fenêtre : la section « Documents d'étude » en ouvre une (HUB-08), chaque
 * intervenant la sienne (HUB-09, `hubspotContactId` renseigné), chaque livrable la sienne (MET-20,
 * `livrableId` renseigné), et chaque document signé qui peut recevoir un avenant la sienne
 * (§15.14, `documentParentId` renseigné).
 */

import { logger } from '@hubspot/ui-extensions';
import { useCallback, useRef, useState } from 'react';

import {
  corrigerAvantGeneration,
  donneesManquantesDuRefus,
  enregistrerAcompte as enregistrerAcompteApi,
  enregistrerRecettes as enregistrerRecettesApi,
  enregistrerSyntheseCc as enregistrerSyntheseCcApi,
  enregistrerTypeClient as enregistrerTypeClientApi,
  ErreurApi,
  genererDocument,
  normaliserErreur,
  refusARevoir,
  refusPourIncoherence,
  refusRepartitionASaisir,
  simulerGeneration,
  type CorrectionsEnvoyees,
  type SyntheseCcSaisie,
} from '../api/client.ts';
import type {
  ApercuGeneration,
  CibleGeneration,
  ContexteCarte,
  DemandeGeneration,
  DonneeManquante,
  IncoherencePrevue,
  TypeClient,
} from '../api/types.ts';

/** Écriture en cours, pour n'animer que le bouton qui l'a déclenchée. */
export type ActionGenerationEnCours =
  | 'simulation'
  | 'type_client'
  | 'recettes'
  | 'synthese_cc'
  | 'acompte'
  | 'correction'
  | 'generation';

export interface EtatGeneration {
  /** Type choisi dans la liste ; `null` tant que l'utilisateur n'a rien choisi. */
  typeChoisiId: number | null;
  /** Ce que la génération produirait (GEN-04, GEN-06) ; `null` avant le premier choix. */
  apercu: ApercuGeneration | null;
  actionEnCours: ActionGenerationEnCours | null;
  /** Refus de la dernière action, affiché dans la fenêtre sans rien effacer (NFR-06). */
  erreur: ErreurApi | null;
  /**
   * Le dernier refus tient à une incohérence de l'étude avec sa transaction (MET-10) : à la
   * fermeture de la fenêtre, la carte relit son contexte pour afficher le bandeau.
   */
  refusIncoherence: boolean;
  /**
   * Vrai pour une désignation que le déclencheur de la fenêtre a déjà faite — la ligne de
   * l'intervenant (HUB-09) ou du livrable (MET-20) : la fenêtre ne la redemande pas.
   */
  designationFixee: (sorte: DemandeGeneration['sorte']) => boolean;
  /**
   * GEN-06 — l'utilisateur a accepté de régénérer un document envoyé ou signé malgré la
   * suggestion d'avenant. La confirmation ne part qu'avec cet accord explicite.
   */
  outrepasserConfirmation: boolean;
  /**
   * GEN-19 — l'utilisateur a accepté de générer sans la photo ETIC Members d'un contact ETIC :
   * l'image du template reste à sa place. `sans_photo` ne part qu'avec cet accord explicite.
   */
  sansPhotoAccepte: boolean;
  /** Vrai quand « Générer » peut aboutir : aperçu obtenu, rien qui manque, accords donnés. */
  generable: boolean;
  /**
   * GEN-21 — le serveur dit que seules des données manquantes retiennent la génération et que le
   * compte (`manage`) peut la forcer : « Générer quand même » est proposé.
   */
  forcable: boolean;
  /** Vrai quand « Générer quand même » peut partir : forçable, accords donnés, rien en vol. */
  forcageDisponible: boolean;
  /** Remet la fenêtre dans son état initial : à l'ouverture comme à la fermeture. */
  reinitialiser: () => void;
  /**
   * Choisit le type et **simule aussitôt** : l'aperçu précède toujours la génération. Le document
   * d'origine est celui de l'instance, sauf s'il est donné : la fenêtre bascule alors sur un
   * avenant de ce document (GEN-06).
   */
  choisirType: (typeDocumentId: number, documentParentId?: number) => void;
  /** Répond à la demande d'intervenant (MET-16), et resimule. */
  choisirIntervenant: (hubspotContactId: string) => void;
  /** Répond à la demande de livrable (MET-20), et resimule. */
  choisirLivrable: (livrableId: string) => void;
  /** Répond à la demande de signataire, quand plusieurs contacts portent le libellé, et resimule. */
  choisirSignataire: (hubspotContactId: string) => void;
  /** Relance la simulation sur la cible déjà choisie (après une correction dans HubSpot). */
  resimuler: () => void;
  /**
   * Enregistre la fenêtre d'acompte (GEN-18) : le serveur l'écrit et rend l'aperçu recalculé, qui
   * remplace le précédent — aucune seconde simulation.
   */
  enregistrerAcompte: (actif: boolean, pourcentage: number) => void;
  /**
   * Enregistre le type de client (GEN-14) : le serveur l'écrit et rend l'aperçu recalculé, qui
   * remplace le précédent — blocs gardés ou retirés, données manquantes comprises.
   */
  enregistrerTypeClient: (typeClient: TypeClient) => void;
  /**
   * Enregistre les lignes de recette de l'échéancier (GEN-13), choix de l'étude : le serveur
   * l'écrit et rend l'aperçu recalculé, qui remplace le précédent.
   */
  enregistrerRecettes: (recettes: boolean) => void;
  /**
   * Enregistre la synthèse d'une convention cadre (GEN-20) : le serveur l'écrit et rend l'aperçu
   * recalculé, qui remplace le précédent.
   */
  enregistrerSyntheseCc: (synthese: SyntheseCcSaisie) => void;
  /**
   * Enregistre la correction des phases et des livrables (GEN-17) : le serveur l'écrit dans le
   * JSON d'étude et rend l'aperçu recalculé, qui remplace le précédent. Rend `true` si elle est
   * enregistrée — l'éditeur se referme alors.
   */
  corriger: (corps: CorrectionsEnvoyees) => Promise<boolean>;
  /**
   * Incohérences créées par la dernière correction, annoncées (MET-17) ; `null` tant qu'aucune
   * correction n'est enregistrée. Un contenu incohérent rend l'aperçu non générable : c'est lui
   * qui le dit, parmi ses incohérences ouvertes (MET-10).
   */
  incoherencesCreees: IncoherencePrevue[] | null;
  /**
   * Données manquantes d'une génération refusée après l'aperçu (`409 donnees_manquantes`) : elles
   * font foi sur celles de l'aperçu, plus ancien, jusqu'à la prochaine simulation.
   */
  manquantesDuRefus: DonneeManquante[];
  accepterRegeneration: (accepte: boolean) => void;
  accepterSansPhoto: (accepte: boolean) => void;
  /**
   * Génère (GEN-03). Rend `true` si le document a été créé — c'est ce qui referme la fenêtre ; un
   * refus la laisse ouverte, avec son message et un aperçu rafraîchi. `forcer` (GEN-21) : malgré
   * les données manquantes, leurs balises laissées dans le document.
   */
  generer: (forcer?: boolean) => Promise<boolean>;
}

interface OptionsGeneration {
  /**
   * Intervenant du document (HUB-09, MET-16), fixé par la ligne d'où part l'action ; `null` pour
   * un document d'étude (HUB-08) ou un avenant, qui reprend celui de son document d'origine.
   */
  hubspotContactId: string | null;
  /**
   * Livrable du document (MET-20, le PVFR), fixé par la ligne de la section « Livrables » d'où
   * part l'action ; absent ou `null` pour tout autre document.
   */
  livrableId?: string | null;
  /**
   * Document signé que l'avenant complète (§15.14) ; `null` hors avenant. Fixé par la ligne d'où
   * part l'action, comme l'intervenant : il n'est pas redemandé.
   */
  documentParentId: number | null;
  /**
   * Appelée avec le **contexte complet** rendu par la génération : la carte l'applique tel quel,
   * la nouvelle entrée apparaît dans sa section ou sous son intervenant.
   */
  onContexte: (contexte: ContexteCarte) => void;
}

export function useGeneration(
  hubspotDealId: string,
  options: OptionsGeneration,
): EtatGeneration {
  const { onContexte } = options;
  const parentDeLInstance = options.documentParentId;
  const intervenantDeLInstance = options.hubspotContactId;
  const livrableDeLInstance = options.livrableId ?? null;

  /**
   * Cible en cours : le type choisi, les réponses aux désignations, et le document d'origine de
   * l'avenant en préparation — celui de l'instance, sauf après « Générer plutôt un … » sur un
   * document signé (GEN-06). `null` tant qu'aucun type n'est choisi.
   */
  const [cible, setCible] = useState<CibleGeneration | null>(null);
  const [apercu, setApercu] = useState<ApercuGeneration | null>(null);
  const [actionEnCours, setActionEnCours] =
    useState<ActionGenerationEnCours | null>(null);
  const [erreur, setErreur] = useState<ErreurApi | null>(null);
  const [outrepasserConfirmation, setOutrepasserConfirmation] = useState(false);
  const [sansPhotoAccepte, setSansPhotoAccepte] = useState(false);

  const [incoherencesCreees, setIncoherencesCreees] = useState<
    IncoherencePrevue[] | null
  >(null);
  const [manquantesDuRefus, setManquantesDuRefus] = useState<DonneeManquante[]>(
    [],
  );

  /** Un aperçu servi par le serveur fait foi : il remplace l'affiché, et le refus qui l'a suivi. */
  const recevoirApercu = useCallback((servi: ApercuGeneration) => {
    setApercu(servi);
    setManquantesDuRefus([]);
    setOutrepasserConfirmation(false);
    setSansPhotoAccepte(false);
  }, []);

  /**
   * Jeton de la dernière demande qui rend un aperçu (`demanderApercu`) : une réponse dont le
   * jeton n'est plus celui-ci est périmée, et ignorée.
   */
  const derniereDemande = useRef(0);
  /** Vrai entre le clic sur « Générer » et la réponse : un second clic n'envoie rien. */
  const generationEnVol = useRef(false);

  const reinitialiser = useCallback(() => {
    // Une demande encore en vol porte sur la fenêtre d'avant : sa réponse sera ignorée.
    derniereDemande.current += 1;
    setCible(null);
    setApercu(null);
    setActionEnCours(null);
    setErreur(null);
    setOutrepasserConfirmation(false);
    setSansPhotoAccepte(false);
    setIncoherencesCreees(null);
    setManquantesDuRefus([]);
  }, []);

  /**
   * Exécute une écriture en n'animant que son bouton, et journalise un refus avec l'étude et le
   * type concernés : le backend journalise les mêmes identifiants, c'est ce qui permet de recoudre
   * les deux côtés côté support. L'utilisateur, lui, lit le message rédigé par le serveur.
   *
   * `perimee` : vrai quand une demande plus récente a pris la place de celle-ci — son refus
   * n'est pas affiché, et elle ne met pas fin à l'animation de la demande qui l'a remplacée.
   */
  const executer = useCallback(
    async (
      action: ActionGenerationEnCours,
      travail: () => Promise<void>,
      perimee: () => boolean = () => false,
    ): Promise<ErreurApi | null> => {
      setActionEnCours(action);
      setErreur(null);
      try {
        await travail();
        return null;
      } catch (cause) {
        const refus = normaliserErreur(cause);
        const parent = cible?.document_parent_id ?? null;
        logger.warn(
          `[ETIC Docs] génération : action « ${action} » refusée (${refus.code}) sur l'étude ${
            apercu?.etude_id ?? 'inconnue'
          }, type ${apercu?.type_code ?? 'non choisi'}${
            parent === null ? '' : `, document d'origine ${parent}`
          }`,
        );
        if (!perimee()) {
          setErreur(refus);
        }
        return refus;
      } finally {
        if (!perimee()) {
          setActionEnCours(null);
        }
      }
    },
    [apercu, cible],
  );

  /**
   * Envoie une demande qui rend un aperçu — simulation ou enregistrement d'une fenêtre — et ne
   * reçoit sa réponse que si aucune demande n'est partie depuis (`derniereDemande`).
   */
  const demanderApercu = useCallback(
    async <T>(
      action: ActionGenerationEnCours,
      appel: () => Promise<T>,
      recevoir: (servi: T) => void,
    ): Promise<ErreurApi | null> => {
      derniereDemande.current += 1;
      const jeton = derniereDemande.current;
      const perimee = () => jeton !== derniereDemande.current;
      return executer(
        action,
        async () => {
          const servi = await appel();
          if (!perimee()) {
            recevoir(servi);
          }
        },
        perimee,
      );
    },
    [executer],
  );

  /** Simule une cible : son aperçu remplace le précédent, et l'accord d'une régénération avec lui. */
  const simuler = useCallback(
    async (aSimuler: CibleGeneration): Promise<void> => {
      setCible(aSimuler);
      await demanderApercu(
        'simulation',
        () => simulerGeneration(hubspotDealId, aSimuler),
        (servi) => {
          recevoirApercu(servi);
          const indisponibles = servi.sources_indisponibles;
          if (indisponibles.length > 0) {
            // Codes machine : ils vont au journal, l'écran n'affiche qu'une phrase (NFR-06).
            logger.warn(
              `[ETIC Docs] génération : sources indisponibles ${indisponibles.join(', ')}`,
            );
          }
        },
      );
    },
    [demanderApercu, hubspotDealId, recevoirApercu],
  );

  const choisirType = useCallback(
    (typeDocumentId: number, parentId?: number) => {
      setApercu(null);
      void simuler({
        type_document_id: typeDocumentId,
        // La ligne d'un intervenant fixe sa personne, celle d'un livrable son livrable ; un
        // avenant reprend la personne de son origine.
        hubspot_contact_id:
          parentId === undefined ? intervenantDeLInstance : null,
        livrable_id: parentId === undefined ? livrableDeLInstance : null,
        signataire_contact_id: null,
        document_parent_id: parentId ?? parentDeLInstance,
      });
    },
    [intervenantDeLInstance, livrableDeLInstance, parentDeLInstance, simuler],
  );

  /**
   * Cible à renvoyer : celle que le dernier aperçu sert, telle quelle (désignations répondues
   * comprises), ou celle de la simulation en cours tant qu'aucun aperçu n'est arrivé.
   */
  const cibleCourante = apercu?.cible ?? cible;

  const choisirIntervenant = useCallback(
    (hubspotContactId: string) => {
      if (cibleCourante !== null) {
        void simuler({
          ...cibleCourante,
          hubspot_contact_id: hubspotContactId,
        });
      }
    },
    [cibleCourante, simuler],
  );

  const choisirLivrable = useCallback(
    (livrableId: string) => {
      if (cibleCourante !== null) {
        void simuler({ ...cibleCourante, livrable_id: livrableId });
      }
    },
    [cibleCourante, simuler],
  );

  const choisirSignataire = useCallback(
    (hubspotContactId: string) => {
      if (cibleCourante !== null) {
        void simuler({
          ...cibleCourante,
          signataire_contact_id: hubspotContactId,
        });
      }
    },
    [cibleCourante, simuler],
  );

  const resimuler = useCallback(() => {
    if (cibleCourante !== null) {
      void simuler(cibleCourante);
    }
  }, [cibleCourante, simuler]);

  /**
   * Enregistre une fenêtre (acompte, type de client) sur la cible de l'aperçu affiché, comme la
   * génération : l'aperçu rendu porte sur elle et remplace l'affiché.
   */
  const enregistrerFenetre = useCallback(
    (
      etat: ActionGenerationEnCours,
      enregistrer: (cible: CibleGeneration) => Promise<ApercuGeneration>,
    ) => {
      if (apercu === null) {
        return;
      }
      void demanderApercu(
        etat,
        () => enregistrer(apercu.cible),
        recevoirApercu,
      );
    },
    [apercu, demanderApercu, recevoirApercu],
  );

  const enregistrerAcompte = useCallback(
    (actif: boolean, pourcentage: number) =>
      enregistrerFenetre('acompte', (cible) =>
        enregistrerAcompteApi(hubspotDealId, cible, { actif, pourcentage }),
      ),
    [enregistrerFenetre, hubspotDealId],
  );

  const enregistrerTypeClient = useCallback(
    (typeClient: TypeClient) =>
      enregistrerFenetre('type_client', (cible) =>
        enregistrerTypeClientApi(hubspotDealId, cible, typeClient),
      ),
    [enregistrerFenetre, hubspotDealId],
  );

  const enregistrerRecettes = useCallback(
    (recettes: boolean) =>
      enregistrerFenetre('recettes', (cible) =>
        enregistrerRecettesApi(hubspotDealId, cible, recettes),
      ),
    [enregistrerFenetre, hubspotDealId],
  );

  const enregistrerSyntheseCc = useCallback(
    (synthese: SyntheseCcSaisie) =>
      enregistrerFenetre('synthese_cc', (cible) =>
        enregistrerSyntheseCcApi(hubspotDealId, cible, synthese),
      ),
    [enregistrerFenetre, hubspotDealId],
  );

  const corriger = useCallback(
    async (corps: CorrectionsEnvoyees): Promise<boolean> => {
      if (apercu === null) {
        return false;
      }
      const refus = await demanderApercu(
        'correction',
        () => corrigerAvantGeneration(hubspotDealId, apercu.cible, corps),
        (enregistree) => {
          recevoirApercu(enregistree.apercu);
          setIncoherencesCreees(enregistree.incoherences_creees);
        },
      );
      if (refus !== null && refusRepartitionASaisir(refus)) {
        // Un intervenant ajouté dans HubSpot que la répartition omet (GEN-17) : l'aperçu relancé
        // le sert à l'éditeur, puis le refus revient au premier plan, comme pour `generer`. Tout
        // autre refus — étude devenue incohérente comprise — garde l'aperçu, refus affiché.
        await simuler(apercu.cible);
        setErreur(refus);
      }
      return refus === null;
    },
    [apercu, demanderApercu, hubspotDealId, recevoirApercu, simuler],
  );

  const accepterRegeneration = useCallback((accepte: boolean) => {
    setOutrepasserConfirmation(accepte);
  }, []);

  const accepterSansPhoto = useCallback((accepte: boolean) => {
    setSansPhotoAccepte(accepte);
  }, []);

  const designationFixee = useCallback(
    (sorte: DemandeGeneration['sorte']) =>
      (sorte === 'intervenant' && intervenantDeLInstance !== null) ||
      (sorte === 'livrable' && livrableDeLInstance !== null),
    [intervenantDeLInstance, livrableDeLInstance],
  );

  const confirmationDue =
    apercu?.demandes.some((demande) => demande.sorte === 'confirmation') ===
    true;
  const sansPhotoDue =
    apercu?.demandes.some((demande) => demande.sorte === 'sans_photo') === true;

  /**
   * GEN-03 — génère, et rend `true` si le document a été créé.
   *
   * Le corps envoyé est **la cible de l'aperçu**, servie par le serveur : la génération porte sur
   * ce qui a été montré. `confirmation` (GEN-06) et `sans_photo` (GEN-19) ne partent que si
   * l'aperçu les demande et que l'utilisateur les a explicitement acceptés.
   *
   * Un refus qui dit que l'étude a bougé depuis l'aperçu (`refusARevoir` : brouillon modifié,
   * avenant concurrent, étude devenue incohérente, document passé à `signé`, photo de contact
   * disparue) resimule : la
   * fenêtre montre l'aperçu à jour plutôt que de garder un aperçu périmé. Des données manquantes
   * se lisent dans le refus lui-même, qui les porte comme l'aperçu.
   *
   * Un second clic arrivé avant que le bouton désactivé ne parvienne à l'hôte HubSpot est
   * ignoré (`generationEnVol`, posé de façon synchrone) : deux requêtes signées distinctes
   * seraient toutes deux acceptées, et le document doublé.
   */
  const generer = useCallback(
    async (forcer = false): Promise<boolean> => {
      if (apercu === null || generationEnVol.current) {
        return false;
      }
      generationEnVol.current = true;
      const aGenerer = apercu.cible;
      // `executer` ne lève jamais : un refus est rendu, et le verrou toujours relâché.
      const refus = await executer('generation', async () => {
        onContexte(
          await genererDocument(hubspotDealId, aGenerer, {
            confirmation: confirmationDue && outrepasserConfirmation,
            sansPhoto: sansPhotoDue && sansPhotoAccepte,
            forcer,
          }),
        );
      });
      generationEnVol.current = false;
      if (refus === null) {
        return true;
      }
      if (refusARevoir(refus)) {
        // L'aperçu est rafraîchi, puis le refus est remis au premier plan : la simulation, qui
        // efface l'erreur courante, ne doit pas emporter le message que l'utilisateur doit lire.
        await simuler(aGenerer);
        setErreur(refus);
      } else {
        setManquantesDuRefus(donneesManquantesDuRefus(refus));
      }
      return false;
    },
    [
      apercu,
      confirmationDue,
      executer,
      hubspotDealId,
      onContexte,
      outrepasserConfirmation,
      sansPhotoAccepte,
      sansPhotoDue,
      simuler,
    ],
  );

  const accordsDonnes =
    (!confirmationDue || outrepasserConfirmation) &&
    (!sansPhotoDue || sansPhotoAccepte);
  const forcable =
    apercu !== null &&
    apercu.generation_forcable &&
    manquantesDuRefus.length === 0;

  return {
    typeChoisiId: cible?.type_document_id ?? null,
    apercu,
    actionEnCours,
    erreur,
    refusIncoherence: erreur !== null && refusPourIncoherence(erreur),
    designationFixee,
    outrepasserConfirmation,
    sansPhotoAccepte,
    generable:
      apercu !== null &&
      apercu.generation_possible &&
      manquantesDuRefus.length === 0 &&
      accordsDonnes &&
      actionEnCours === null,
    forcable,
    forcageDisponible: forcable && accordsDonnes && actionEnCours === null,
    reinitialiser,
    choisirType,
    choisirIntervenant,
    choisirLivrable,
    choisirSignataire,
    resimuler,
    enregistrerAcompte,
    enregistrerTypeClient,
    enregistrerRecettes,
    enregistrerSyntheseCc,
    corriger,
    incoherencesCreees,
    manquantesDuRefus,
    accepterRegeneration,
    accepterSansPhoto,
    generer,
  };
}
