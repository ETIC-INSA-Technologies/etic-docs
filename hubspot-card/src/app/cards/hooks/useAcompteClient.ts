/**
 * Acompte et type de client de l'étude, réglés dans l'onglet Trésorerie (GEN-18, GEN-14).
 *
 * Les mêmes choix que les fenêtres de la génération, sans document à générer : le serveur
 * propose ce que la fenêtre proposerait et rend, à chaque enregistrement, l'état relu. Les
 * saisies vivent dans leurs composants (`DemandeAcompte`, `DemandeTypeClient`), comme dans la
 * fenêtre.
 */

import { logger } from '@hubspot/ui-extensions';
import { useCallback, useMemo, useRef, useState } from 'react';

import {
  ErreurApi,
  fixerAcompte,
  fixerTypeClient,
  lireAcompteClient,
  normaliserErreur,
  refusPourIncoherence,
} from '../api/client.ts';
import type { AcompteClient, TypeClient } from '../api/types.ts';

export type ActionAcompteClient = 'lecture' | 'acompte' | 'type_client';

export interface EtatAcompteClient {
  lu: AcompteClient | null;
  actionEnCours: ActionAcompteClient | null;
  erreur: ErreurApi | null;
  /** Le dernier refus tient à une incohérence de l'étude (MET-10) : relire le contexte. */
  refusIncoherence: boolean;
  /** Lit l'acompte et le type de client (le JSON a pu changer depuis). */
  ouvrir: () => void;
  /** Rend `true` si l'écriture a abouti (l'étude a été resynchronisée). */
  enregistrerAcompte: (actif: boolean, pourcentage: number) => Promise<boolean>;
  enregistrerTypeClient: (typeClient: TypeClient) => Promise<boolean>;
}

export function useAcompteClient(hubspotDealId: string): EtatAcompteClient {
  const [lu, setLu] = useState<AcompteClient | null>(null);
  const [actionEnCours, setActionEnCours] =
    useState<ActionAcompteClient | null>(null);
  const [erreur, setErreur] = useState<ErreurApi | null>(null);
  // Numéro de la dernière action lancée : seule sa réponse s'applique, une lecture lancée à
  // une version plus ancienne de l'étude ne l'écrase pas.
  const derniere = useRef(0);

  const executer = useCallback(
    async (
      action: ActionAcompteClient,
      travail: () => Promise<AcompteClient>,
    ): Promise<boolean> => {
      const numero = ++derniere.current;
      const aJour = () => numero === derniere.current;
      setActionEnCours(action);
      setErreur(null);
      try {
        const servi = await travail();
        if (aJour()) setLu(servi);
        return true;
      } catch (cause) {
        const refus = normaliserErreur(cause);
        logger.warn(
          `[ETIC Docs] acompte et client : action « ${action} » refusée (${refus.code})`,
        );
        if (aJour()) setErreur(refus);
        return false;
      } finally {
        if (aJour()) setActionEnCours(null);
      }
    },
    [],
  );

  const ouvrir = useCallback(() => {
    void executer('lecture', () => lireAcompteClient(hubspotDealId));
  }, [executer, hubspotDealId]);

  const enregistrerAcompte = useCallback(
    (actif: boolean, pourcentage: number) =>
      executer('acompte', () =>
        fixerAcompte(hubspotDealId, { actif, pourcentage }),
      ),
    [executer, hubspotDealId],
  );

  const enregistrerTypeClient = useCallback(
    (typeClient: TypeClient) =>
      executer('type_client', () => fixerTypeClient(hubspotDealId, typeClient)),
    [executer, hubspotDealId],
  );

  return useMemo(
    () => ({
      lu,
      actionEnCours,
      erreur,
      refusIncoherence: erreur !== null && refusPourIncoherence(erreur),
      ouvrir,
      enregistrerAcompte,
      enregistrerTypeClient,
    }),
    [
      lu,
      actionEnCours,
      erreur,
      ouvrir,
      enregistrerAcompte,
      enregistrerTypeClient,
    ],
  );
}
