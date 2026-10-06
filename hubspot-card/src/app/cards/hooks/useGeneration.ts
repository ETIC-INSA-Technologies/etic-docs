/**
 * Génération d'un document depuis la carte (HUB-08, HUB-09, §5.5).
 *
 * **La simulation d'abord, toujours.** C'est elle qui dit si la génération est possible, ce qui
 * manque et où le corriger (GEN-04), si un document de ce type sera remplacé ou doublé (GEN-06),
 * et quels taux de rétribution sont déjà fixés (GEN-08). Aucun écran de ce parcours n'affiche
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
import { useCallback, useMemo, useState } from 'react';

import {
  ErreurApi,
  confirmerRetribution,
  genererDocument,
  normaliserErreur,
  refusPourIncoherence,
  simulerGeneration,
  type TauxAConfirmer,
} from '../api/client.ts';
import type {
  ApercuGeneration,
  ContexteCarte,
  FenetreRetribution,
  TauxRetribution,
} from '../api/types.ts';

/** Écriture en cours, pour n'animer que le bouton qui l'a déclenchée. */
export type ActionGenerationEnCours =
  'simulation' | 'retribution' | 'generation';

/**
 * Un contrôle de la fenêtre de rétribution, tel que l'écran l'affiche (GEN-08) : le taux servi,
 * la valeur en cours de saisie, et le verdict « inhabituel » qui s'applique à celle des deux qui
 * est affichée.
 *
 * Forme propre à l'écran : elle n'est servie par aucune route, et n'a donc rien à faire dans
 * `api/types.ts`.
 */
export interface LigneRetribution {
  hubspot_contact_id: string;
  /** Taux affiché : la saisie en cours si elle existe, sinon le taux enregistré. */
  valeur: number | null;
  /** Vrai tant que la saisie n'a pas été enregistrée : la génération attend. */
  modifie: boolean;
  /** JEH de l'intervenant (MET-06) : ce que le taux rétribue. `null` si aucune phase ne le cite. */
  nb_jeh: number | null;
  /** Hors de l'intervalle usuel **servi par le serveur** : la carte avertit, sans bloquer. */
  inhabituel: boolean;
}

export interface EtatGeneration {
  /** Type choisi dans la liste ; `null` tant que l'utilisateur n'a rien choisi. */
  typeChoisiId: number | null;
  /** Ce que la génération produirait (GEN-04, GEN-06, GEN-08) ; `null` avant le premier choix. */
  apercu: ApercuGeneration | null;
  actionEnCours: ActionGenerationEnCours | null;
  /** Refus de la dernière action, affiché dans la fenêtre sans rien effacer (NFR-06). */
  erreur: ErreurApi | null;
  /**
   * Le dernier refus tient à une incohérence de l'étude avec sa transaction (MET-10) : à la
   * fermeture de la fenêtre, la carte relit son contexte pour afficher le bandeau.
   */
  refusIncoherence: boolean;
  /** Les contrôles de la fenêtre de rétribution (GEN-08) ; vide hors famille commerciale. */
  lignesRetribution: LigneRetribution[];
  /** Seuils et message servis par le serveur, jamais écrits par la carte ; `null` hors PC. */
  fenetreRetribution: FenetreRetribution | null;
  /** Des taux ont été saisis et pas encore enregistrés : la génération les attend. */
  tauxNonEnregistres: boolean;
  /**
   * GEN-06 — l'utilisateur a accepté de régénérer un document envoyé ou signé malgré la
   * suggestion d'avenant. La confirmation ne part qu'avec cet accord explicite.
   */
  outrepasserConfirmation: boolean;
  /** Vrai quand « Générer » peut aboutir : aperçu obtenu, rien qui manque, rien qui attende. */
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
  reglerTaux: (hubspotContactId: string, tauxPourcent: number) => void;
  /** Écrit les taux saisis dans le JSON d'étude (GEN-08), puis rafraîchit l'aperçu. */
  enregistrerTaux: () => void;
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

/** Le taux affiché pour un intervenant : la saisie en cours, sinon ce que le serveur a enregistré. */
function valeurAffichee(
  ligne: TauxRetribution,
  saisies: Record<string, number>,
): number | null {
  const saisie = saisies[ligne.hubspot_contact_id];
  return saisie === undefined ? ligne.taux_pourcent : saisie;
}

/**
 * GEN-08 — un taux est inhabituel hors de l'intervalle **servi** : la carte ne recopie aucun seuil.
 */
function estInhabituel(
  valeur: number | null,
  fenetre: FenetreRetribution,
): boolean {
  return (
    valeur !== null &&
    (valeur < fenetre.seuil_usuel_min_pourcent ||
      valeur > fenetre.seuil_usuel_max_pourcent)
  );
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
  /** Taux saisis dans la fenêtre et pas encore enregistrés, par identifiant de contact. */
  const [saisies, setSaisies] = useState<Record<string, number>>({});
  const [outrepasserConfirmation, setOutrepasserConfirmation] = useState(false);

  const reinitialiser = useCallback(() => {
    setTypeChoisiId(null);
    setDocumentParentId(parentDeLInstance);
    setApercu(null);
    setErreur(null);
    setSaisies({});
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

  /**
   * Simule : un aperçu remplace le précédent, et les saisies non enregistrées disparaissent avec
   * lui — le serveur vient de dire ce qu'il a réellement retenu (GEN-08).
   */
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
        setSaisies({});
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

  const reglerTaux = useCallback((contactId: string, tauxPourcent: number) => {
    setSaisies((precedentes) => ({
      ...precedentes,
      [contactId]: tauxPourcent,
    }));
  }, []);

  const fenetreRetribution = apercu?.retribution ?? null;

  const lignesRetribution = useMemo<LigneRetribution[]>(
    () =>
      (fenetreRetribution?.taux ?? []).map((ligne) => {
        const valeur = valeurAffichee(ligne, saisies);
        const modifie =
          saisies[ligne.hubspot_contact_id] !== undefined &&
          saisies[ligne.hubspot_contact_id] !== ligne.taux_pourcent;
        return {
          hubspot_contact_id: ligne.hubspot_contact_id,
          valeur,
          modifie,
          nb_jeh: ligne.nb_jeh,
          // Le verdict du serveur porte sur le taux enregistré : dès qu'une saisie l'a remplacé
          // à l'écran, c'est elle qu'il faut juger, avec les mêmes seuils.
          inhabituel:
            modifie && fenetreRetribution !== null
              ? estInhabituel(valeur, fenetreRetribution)
              : ligne.inhabituel,
        };
      }),
    [fenetreRetribution, saisies],
  );

  const lignesAEnregistrer = useMemo<TauxAConfirmer[]>(() => {
    const lignes: TauxAConfirmer[] = [];
    for (const ligne of lignesRetribution) {
      if (ligne.modifie && ligne.valeur !== null) {
        lignes.push({
          hubspotContactId: ligne.hubspot_contact_id,
          tauxPourcent: ligne.valeur,
        });
      }
    }
    return lignes;
  }, [lignesRetribution]);

  /**
   * GEN-08 — écrit les taux saisis, puis **resimule** : la fenêtre rendue par l'écriture porte les
   * taux enregistrés, mais c'est l'aperçu qui dit si une donnée manque encore (un RM attend le
   * taux de son intervenant, GEN-04).
   */
  const enregistrerTaux = useCallback(() => {
    if (lignesAEnregistrer.length === 0) {
      return;
    }
    void (async () => {
      const refus = await executer('retribution', async () => {
        const fenetre = await confirmerRetribution(
          hubspotDealId,
          lignesAEnregistrer,
        );
        logger.info(
          `[ETIC Docs] rétribution confirmée pour l'étude ${fenetre.etude_id} : ${lignesAEnregistrer.length} taux`,
        );
      });
      if (refus === null && typeChoisiId !== null) {
        await simuler(typeChoisiId, documentParentId);
      }
    })();
  }, [
    documentParentId,
    executer,
    hubspotDealId,
    lignesAEnregistrer,
    simuler,
    typeChoisiId,
  ]);

  const accepterRegeneration = useCallback((accepte: boolean) => {
    setOutrepasserConfirmation(accepte);
  }, []);

  const confirmationDue = apercu?.regeneration?.confirmation_requise === true;
  const tauxNonEnregistres = lignesAEnregistrer.length > 0;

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
    lignesRetribution,
    fenetreRetribution,
    tauxNonEnregistres,
    outrepasserConfirmation,
    generable:
      apercu !== null &&
      apercu.generation_possible &&
      (!confirmationDue || outrepasserConfirmation) &&
      !tauxNonEnregistres &&
      actionEnCours === null,
    reinitialiser,
    choisirType,
    resimuler,
    reglerTaux,
    enregistrerTaux,
    accepterRegeneration,
    generer,
  };
}
