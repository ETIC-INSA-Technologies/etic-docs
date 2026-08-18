/**
 * État de la carte : chargement du contexte d'étude et des documents, resynchronisation
 * (HUB-04) et liage de compte (AUTH-05).
 *
 * Toute la logique d'état est isolée ici pour que les composants restent purement déclaratifs
 * et que le repli d'emplacement du risque 14.1 (barre latérale → onglet) ne touche aucun code.
 */

import { logger } from '@hubspot/ui-extensions';
import { useCallback, useEffect, useMemo, useState } from 'react';

import {
  ErreurApi,
  chargerContexte,
  chargerDocuments,
  confirmerLiaison,
  resynchroniser,
} from '../api/client.ts';
import {
  CODE_ACCOUNT_LINK_REQUIRED,
  CODE_REPONSE_ILLISIBLE,
  type ContexteCarte,
  type DocumentCarte,
} from '../api/types.ts';
import { PERMISSION_MANAGE } from '../config.ts';

export type StatutCarte = 'chargement' | 'pret' | 'erreur';

export interface EtatCarte {
  statut: StatutCarte;
  contexte: ContexteCarte | null;
  documents: DocumentCarte[];
  erreur: ErreurApi | null;
  /** Vrai pendant l'exécution de « Rafraîchir la synchro » (HUB-04). */
  resynchronisationEnCours: boolean;
  /** Échec de la dernière resynchronisation, signalé sans masquer le reste de la carte. */
  erreurResynchronisation: ErreurApi | null;
  /**
   * AUTH-06 — l'UI masque les actions d'écriture quand le compte lié n'a pas `eticdocs.manage`.
   * Purement cosmétique : le serveur fait autorité et répond 403 de toute façon.
   * **Défaut fermé** : permissions inconnues ⇒ actions masquées.
   */
  peutEcrire: boolean;
  /** AUTH-05 — le backend a répondu `account_link_required` : proposer la popup SSO. */
  liageRequis: boolean;
  recharger: () => void;
  lancerResynchronisation: () => void;
  finaliserLiaison: () => void;
}

/** Toute défaillance devient une `ErreurApi` : la carte n'affiche jamais d'erreur brute (NFR-06). */
function normaliser(cause: unknown): ErreurApi {
  return cause instanceof ErreurApi
    ? cause
    : new ErreurApi(
        0,
        CODE_REPONSE_ILLISIBLE,
        'Erreur inattendue de la carte.',
        null,
      );
}

export function useCarte(hubspotDealId: string): EtatCarte {
  const [statut, setStatut] = useState<StatutCarte>('chargement');
  const [contexte, setContexte] = useState<ContexteCarte | null>(null);
  const [documents, setDocuments] = useState<DocumentCarte[]>([]);
  const [erreur, setErreur] = useState<ErreurApi | null>(null);
  const [resynchronisationEnCours, setResynchronisationEnCours] =
    useState(false);
  const [erreurResynchronisation, setErreurResynchronisation] =
    useState<ErreurApi | null>(null);

  /**
   * Jeton de rechargement : l'incrémenter relance l'effet de chargement. C'est l'unique
   * déclencheur de chargement, ce qui garantit qu'il n'existe qu'un seul chemin d'accès
   * aux données.
   */
  const [jetonChargement, setJetonChargement] = useState(0);

  useEffect(() => {
    // Ce drapeau évite d'appliquer une réponse périmée : changer de transaction (ou relancer
    // un chargement) pendant qu'une requête est en vol ne doit pas écraser l'état courant
    // avec les données de la requête précédente.
    let actif = true;

    void (async () => {
      try {
        const contexteCharge = await chargerContexte(hubspotDealId);
        if (!actif) {
          return;
        }
        setContexte(contexteCharge);
        setErreur(null);

        // HUB-06 : transaction sans étude ETIC Docs. Ce n'est pas une erreur, et il n'y a aucun
        // document à demander — on évite un appel voué à l'échec plutôt que d'afficher son échec.
        if (!contexteCharge.etude) {
          setDocuments([]);
          setStatut('pret');
          return;
        }

        const documentsCharges = await chargerDocuments(hubspotDealId);
        if (!actif) {
          return;
        }
        setDocuments(documentsCharges);
        setStatut('pret');
      } catch (cause) {
        if (!actif) {
          return;
        }
        setContexte(null);
        setDocuments([]);
        setErreur(normaliser(cause));
        setStatut('erreur');
      }
    })();

    return () => {
      actif = false;
    };
  }, [hubspotDealId, jetonChargement]);

  /** Relance le chargement sans masquer la carte (le bouton porte déjà son indicateur). */
  const relancerChargement = useCallback(() => {
    setJetonChargement((jeton) => jeton + 1);
  }, []);

  /** Relance le chargement en repassant la carte à l'état « chargement ». */
  const recharger = useCallback(() => {
    setStatut('chargement');
    setErreur(null);
    setErreurResynchronisation(null);
    relancerChargement();
  }, [relancerChargement]);

  const lancerResynchronisation = useCallback(() => {
    void (async () => {
      setResynchronisationEnCours(true);
      setErreurResynchronisation(null);
      try {
        await resynchroniser(hubspotDealId);
        // On relit le contexte plutôt que de faire confiance à une fraîcheur optimiste :
        // HUB-04 exige d'afficher la fraîcheur réelle — date ET provenance (MET-08).
        relancerChargement();
      } catch (cause) {
        // L'échec d'une resynchronisation n'efface pas ce qui est déjà affiché : la carte reste
        // lisible et signale l'incident au-dessus des sections (NFR-06, MET-14, MET-15).
        setErreurResynchronisation(normaliser(cause));
      } finally {
        setResynchronisationEnCours(false);
      }
    })();
  }, [hubspotDealId, relancerChargement]);

  /**
   * Appelée à la fermeture de la popup SSO (AUTH-05). Le backend a persisté la liaison pendant
   * le callback SSO ; cet appel signé la confirme, puis la carte recharge son contexte.
   * Aucun re-liage n'est demandé aux requêtes suivantes.
   */
  const finaliserLiaison = useCallback(() => {
    void (async () => {
      try {
        await confirmerLiaison();
      } catch (cause) {
        // Le liage a échoué ou a été refusé. On ne décide rien ici : le rechargement ci-dessous
        // reproduira l'état réel renvoyé par le backend (`account_link_required` ou contexte
        // normal). L'incident est en revanche tracé : un liage qui échoue en boucle doit être
        // diagnosticable sans reproduire le cas.
        // TODO(Lot 1 — §15.4) : comportement définitif en cas de refus ou d'échec du liage non
        // tranché (carte bloquée vs lecture minimale). Voir CAHIER_DES_CHARGES.md §15.
        logger.warn(
          `[ETIC Docs] liage de compte non confirmé : ${normaliser(cause).code}`,
        );
      }
      recharger();
    })();
  }, [recharger]);

  const peutEcrire = useMemo(
    () => (contexte?.permissions ?? []).includes(PERMISSION_MANAGE),
    [contexte],
  );

  return {
    statut,
    contexte,
    documents,
    erreur,
    resynchronisationEnCours,
    erreurResynchronisation,
    peutEcrire,
    liageRequis: erreur?.code === CODE_ACCOUNT_LINK_REQUIRED,
    recharger,
    lancerResynchronisation,
    finaliserLiaison,
  };
}
