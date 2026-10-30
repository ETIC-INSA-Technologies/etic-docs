/**
 * Aperçu d'un envoi en signature (SIG-02, SIG-04) : les signataires que l'envoi retiendrait, lus
 * à l'ouverture de la fenêtre de confirmation, jamais gardés au-delà (MET-18 : nom et e-mail ne
 * sont servis que pour cette confirmation).
 *
 * Une lecture par ouverture : la réponse d'une ouverture précédente, arrivée en retard, est
 * ignorée.
 */

import { useCallback, useRef, useState } from 'react';

import {
  ErreurApi,
  apercevoirSignature,
  normaliserErreur,
} from '../api/client.ts';
import type { ApercuSignature } from '../api/types.ts';

export interface EtatApercuSignature {
  apercu: ApercuSignature | null;
  chargement: boolean;
  erreur: ErreurApi | null;
  /** Lit les signataires de `documentId` ; à l'ouverture, et sous un échec (« Réessayer »). */
  lire: (documentId: number) => void;
  /** Oublie l'aperçu : à la fermeture de la fenêtre. */
  oublier: () => void;
}

export function useApercuSignature(hubspotDealId: string): EtatApercuSignature {
  const [apercu, setApercu] = useState<ApercuSignature | null>(null);
  const [chargement, setChargement] = useState(false);
  const [erreur, setErreur] = useState<ErreurApi | null>(null);
  /** Numéro de la dernière lecture : seule sa réponse compte. */
  const derniere = useRef(0);

  const lire = useCallback(
    (documentId: number) => {
      derniere.current += 1;
      const numero = derniere.current;
      setApercu(null);
      setErreur(null);
      setChargement(true);
      void (async () => {
        try {
          const lu = await apercevoirSignature(hubspotDealId, documentId);
          if (numero === derniere.current) {
            setApercu(lu);
          }
        } catch (cause) {
          if (numero === derniere.current) {
            setErreur(normaliserErreur(cause));
          }
        } finally {
          if (numero === derniere.current) {
            setChargement(false);
          }
        }
      })();
    },
    [hubspotDealId],
  );

  const oublier = useCallback(() => {
    derniere.current += 1;
    setApercu(null);
    setErreur(null);
    setChargement(false);
  }, []);

  return { apercu, chargement, erreur, lire, oublier };
}
