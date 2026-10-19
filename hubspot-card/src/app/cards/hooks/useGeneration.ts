/**
 * Génération d'un document depuis la carte (HUB-08, HUB-09, §5.5).
 *
 * **La simulation d'abord, toujours.** C'est elle qui dit si la génération est possible, ce qui
 * manque et où le corriger (GEN-04) — un taux de rétribution manquant compris, qui se règle dans
 * la fenêtre « Rétribution » (GEN-08, `useRetribution`) —, et si un document de ce type sera
 * remplacé ou doublé (GEN-06). Aucun écran de ce parcours n'affiche
 * « Générer » avant d'avoir reçu un aperçu : un utilisateur ne doit pas découvrir un refus après
 * avoir cliqué.
 *
 * Un aperçu par **type choisi** : changer de type relance la simulation, et rien de l'aperçu
 * précédent ne survit. Le type envoyé à la génération est celui que l'aperçu porte
 * (`type_document_id`), jamais l'état de la liste déroulante — sans quoi un aperçu et une
 * génération pourraient porter sur deux types différents.
 *
 * Une instance par fenêtre : la section « Documents d'étude » en ouvre une (HUB-08), et chaque
 * intervenant la sienne (HUB-09, `hubspotContactId` renseigné), et chaque document signé qui
 * peut recevoir un avenant la sienne (§15.14, `documentParentId` renseigné).
 */

import { logger } from '@hubspot/ui-extensions';
import { useCallback, useState } from 'react';

import {
  ErreurApi,
  genererDocument,
  normaliserErreur,
  refusPourIncoherence,
  simulerGeneration,
} from '../api/client.ts';
import type { ApercuGeneration, ContexteCarte } from '../api/types.ts';

/** Écriture en cours, pour n'animer que le bouton qui l'a déclenchée. */
export type ActionGenerationEnCours = 'simulation' | 'generation';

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
   * GEN-06 — l'utilisateur a accepté de régénérer un document envoyé ou signé malgré la
   * suggestion d'avenant. La confirmation ne part qu'avec cet accord explicite.
   */
  outrepasserConfirmation: boolean;
  /** Vrai quand « Générer » peut aboutir : aperçu obtenu, rien qui manque, accord donné. */
  generable: boolean;
  /** Remet la fenêtre dans son état initial : à l'ouverture comme à la fermeture. */
  reinitialiser: () => void;
  /**
   * Choisit le type et **simule aussitôt** : l'aperçu précède toujours la génération. Le document
   * d'origine est celui de l'instance, sauf s'il est donné : la fenêtre bascule alors sur un
   * avenant de ce document (GEN-06).
   */
  choisirType: (typeDocumentId: number, documentParentId?: number) => void;
  /** Relance la simulation sur le type déjà choisi (après une correction dans HubSpot). */
  resimuler: () => void;
  accepterRegeneration: (accepte: boolean) => void;
  /**
   * Génère (GEN-03). Rend `true` si le document a été créé — c'est ce qui referme la fenêtre ; un
   * refus la laisse ouverte, avec son message et un aperçu rafraîchi.
   */
  generer: () => Promise<boolean>;
}

interface OptionsGeneration {
  /** Intervenant du document (HUB-09, MET-16) ; `null` pour un document d'étude (HUB-08). */
  hubspotContactId: string | null;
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
  const { hubspotContactId, onContexte } = options;
  const parentDeLInstance = options.documentParentId;

  const [typeChoisiId, setTypeChoisiId] = useState<number | null>(null);
  /**
   * Document d'origine de l'avenant en préparation (§15.14) ; `null` hors avenant. Celui de
   * l'instance, sauf après « Créer plutôt un avenant » sur un document signé (GEN-06).
   */
  const [documentParentId, setDocumentParentId] = useState<number | null>(
    parentDeLInstance,
  );
  const [apercu, setApercu] = useState<ApercuGeneration | null>(null);
  const [actionEnCours, setActionEnCours] =
    useState<ActionGenerationEnCours | null>(null);
  const [erreur, setErreur] = useState<ErreurApi | null>(null);
  const [outrepasserConfirmation, setOutrepasserConfirmation] = useState(false);

  const reinitialiser = useCallback(() => {
    setTypeChoisiId(null);
    setDocumentParentId(parentDeLInstance);
    setApercu(null);
    setErreur(null);
    setOutrepasserConfirmation(false);
  }, [parentDeLInstance]);

  /**
   * Exécute une écriture en n'animant que son bouton, et journalise un refus avec l'étude et le
   * type concernés : le backend journalise les mêmes identifiants, c'est ce qui permet de recoudre
   * les deux côtés côté support. L'utilisateur, lui, lit le message rédigé par le serveur.
   */
  const executer = useCallback(
    async (
      action: ActionGenerationEnCours,
      travail: () => Promise<void>,
    ): Promise<ErreurApi | null> => {
      setActionEnCours(action);
      setErreur(null);
      try {
        await travail();
        return null;
      } catch (cause) {
        const refus = normaliserErreur(cause);
        logger.warn(
          `[ETIC Docs] génération : action « ${action} » refusée (${refus.code}) sur l'étude ${
            apercu?.etude_id ?? 'inconnue'
          }, type ${apercu?.type_code ?? 'non choisi'}${
            documentParentId === null
              ? ''
              : `, document d'origine ${documentParentId}`
          }`,
        );
        setErreur(refus);
        return refus;
      } finally {
        setActionEnCours(null);
      }
    },
    [apercu, documentParentId],
  );

  /** Simule : un aperçu remplace le précédent, et l'accord d'une régénération avec lui. */
  const simuler = useCallback(
    async (typeDocumentId: number, parentId: number | null): Promise<void> => {
      await executer('simulation', async () => {
        const servi = await simulerGeneration(
          hubspotDealId,
          typeDocumentId,
          hubspotContactId,
          parentId,
        );
        setApercu(servi);
        setOutrepasserConfirmation(false);
        const indisponibles = servi.sources_indisponibles;
        if (indisponibles.length > 0) {
          // Codes machine : ils vont au journal, l'écran n'affiche qu'une phrase (NFR-06).
          logger.warn(
            `[ETIC Docs] génération : sources indisponibles ${indisponibles.join(', ')}`,
          );
        }
      });
    },
    [executer, hubspotDealId, hubspotContactId],
  );

  const choisirType = useCallback(
    (typeDocumentId: number, parentId?: number) => {
      const parent = parentId ?? parentDeLInstance;
      setTypeChoisiId(typeDocumentId);
      setDocumentParentId(parent);
      setApercu(null);
      void simuler(typeDocumentId, parent);
    },
    [parentDeLInstance, simuler],
  );

  const resimuler = useCallback(() => {
    if (typeChoisiId !== null) {
      void simuler(typeChoisiId, documentParentId);
    }
  }, [documentParentId, simuler, typeChoisiId]);

  const accepterRegeneration = useCallback((accepte: boolean) => {
    setOutrepasserConfirmation(accepte);
  }, []);

  const confirmationDue = apercu?.regeneration?.confirmation_requise === true;

  /**
   * GEN-03 — génère, et rend `true` si le document a été créé.
   *
   * Le corps envoyé est **celui de l'aperçu** — son type, son intervenant, son document d'origine
   * (`documentParentId` ne change qu'avec le type, qui efface l'aperçu) : la génération porte
   * sur ce qui a été montré. `confirmation` ne part que si la régénération l'exige et que
   * l'utilisateur l'a explicitement acceptée (GEN-06).
   *
   * Un refus resimule : il signale souvent que l'étude a bougé depuis l'aperçu (un document passé
   * à `signé`, une donnée vidée dans HubSpot), et la fenêtre doit le montrer plutôt que de garder
   * un aperçu périmé.
   */
  const generer = useCallback(async (): Promise<boolean> => {
    const aGenerer = apercu;
    if (aGenerer === null) {
      return false;
    }
    const refus = await executer('generation', async () => {
      onContexte(
        await genererDocument(
          hubspotDealId,
          aGenerer.type_document_id,
          aGenerer.hubspot_contact_id,
          documentParentId,
          confirmationDue && outrepasserConfirmation,
        ),
      );
    });
    if (refus !== null) {
      // L'aperçu est rafraîchi, puis le refus est remis au premier plan : la simulation, qui
      // efface l'erreur courante, ne doit pas emporter le message que l'utilisateur doit lire.
      await simuler(aGenerer.type_document_id, documentParentId);
      setErreur(refus);
      return false;
    }
    return true;
  }, [
    apercu,
    confirmationDue,
    documentParentId,
    executer,
    hubspotDealId,
    onContexte,
    outrepasserConfirmation,
    simuler,
  ]);

  return {
    typeChoisiId,
    apercu,
    actionEnCours,
    erreur,
    refusIncoherence: erreur !== null && refusPourIncoherence(erreur),
    outrepasserConfirmation,
    generable:
      apercu !== null &&
      apercu.generation_possible &&
      (!confirmationDue || outrepasserConfirmation) &&
      actionEnCours === null,
    reinitialiser,
    choisirType,
    resimuler,
    accepterRegeneration,
    generer,
  };
}
