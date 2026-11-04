/**
 * Canal Slack des intervenants (HUB-14), pour l'onglet Intervenants : son lien, et le bouton qui
 * le crée ou y invite qui manque.
 *
 * Le lien se lit à l'affichage de l'onglet, une fois par transaction, si l'app Slack est
 * configurée (`canal_slack_disponible`) : un raccourci, dont l'échec de lecture le laisse absent
 * sans alerte. Le bouton rend un bilan — le canal, et qui n'a pas pu y entrer —, affiché sous lui.
 */

import { logger } from '@hubspot/ui-extensions';
import { useCallback, useEffect, useMemo, useState } from 'react';

import {
  chargerCanalSlack,
  creerCanalSlack,
  ErreurApi,
  normaliserErreur,
  refusPourIncoherence,
} from '../api/client.ts';
import type { CanalSlack } from '../api/types.ts';

export interface EtatCanalSlack {
  /** Lien du canal, lu ou rendu par le bouton ; `null` tant qu'il n'y en a pas. */
  lien: string | null;
  /** Bilan du dernier clic ; `null` avant. */
  bilan: CanalSlack | null;
  enCours: boolean;
  erreur: ErreurApi | null;
  /** Le dernier refus tient à une incohérence de l'étude (MET-10) : relire le contexte. */
  refusIncoherence: boolean;
  creer: () => void;
}

export function useCanalSlack(
  hubspotDealId: string,
  /** L'app est configurée et l'onglet Intervenants est affiché. */
  aLire: boolean,
): EtatCanalSlack {
  // Rattachés à leur transaction : ceux d'une autre fiche ne s'affichent jamais ici.
  const [lu, setLu] = useState<{ deal: string; lien: string | null } | null>(
    null,
  );
  const [bilan, setBilan] = useState<{
    deal: string;
    canal: CanalSlack;
  } | null>(null);
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState<ErreurApi | null>(null);
  const dejaLu = lu?.deal === hubspotDealId;

  useEffect(() => {
    if (!aLire || dejaLu) {
      return;
    }
    let actif = true;
    chargerCanalSlack(hubspotDealId).then(
      (reponse) => {
        if (actif) {
          setLu({ deal: hubspotDealId, lien: reponse.lien });
        }
      },
      (cause: unknown) => {
        logger.warn(
          `[ETIC Docs] canal Slack illisible : ${normaliserErreur(cause).message}`,
        );
      },
    );
    return () => {
      actif = false;
    };
  }, [hubspotDealId, aLire, dejaLu]);

  const creer = useCallback(() => {
    setEnCours(true);
    setErreur(null);
    creerCanalSlack(hubspotDealId).then(
      (canal) => {
        setBilan({ deal: hubspotDealId, canal });
        setLu({ deal: hubspotDealId, lien: canal.lien });
        setEnCours(false);
      },
      (cause: unknown) => {
        const refus = normaliserErreur(cause);
        logger.warn(`[ETIC Docs] canal Slack refusé (${refus.code})`);
        setErreur(refus);
        setEnCours(false);
      },
    );
  }, [hubspotDealId]);

  const canal = bilan?.deal === hubspotDealId ? bilan.canal : null;
  return useMemo(
    () => ({
      lien: canal?.lien ?? (dejaLu ? (lu?.lien ?? null) : null),
      bilan: canal,
      enCours,
      erreur,
      refusIncoherence: erreur !== null && refusPourIncoherence(erreur),
      creer,
    }),
    [canal, dejaLu, lu, enCours, erreur, creer],
  );
}
