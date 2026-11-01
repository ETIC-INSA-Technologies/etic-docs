/**
 * Lien du dossier Drive de l'étude (INT-03), pour l'onglet Documents.
 *
 * Lu à part du contexte : le dossier se cherche sur le Drive, et l'ouverture de la carte ne
 * l'attend pas. Le lien est un raccourci, pas une donnée de l'étude : un échec de lecture le
 * laisse simplement absent, sans alerte.
 *
 * Le dossier naît avec le premier document déposé : sans document, rien n'est demandé ; tant
 * qu'il manque, la lecture est refaite quand le nombre de documents change, pour qu'une
 * génération faite depuis la carte fasse apparaître le lien sans recharger la fiche.
 */

import { logger } from '@hubspot/ui-extensions';
import { useEffect, useState } from 'react';

import { chargerDossierDrive, normaliserErreur } from '../api/client.ts';

export function useDossierDrive(
  hubspotDealId: string,
  nombreDocuments: number,
): string | null {
  // Rattaché à sa transaction : celui d'une autre fiche ne s'affiche jamais ici.
  const [trouve, setTrouve] = useState<{ deal: string; lien: string } | null>(
    null,
  );
  const lien = trouve?.deal === hubspotDealId ? trouve.lien : null;

  useEffect(() => {
    if (lien !== null || nombreDocuments === 0) {
      return;
    }
    let actif = true;
    chargerDossierDrive(hubspotDealId).then(
      (dossier) => {
        if (actif && dossier.lien !== null) {
          setTrouve({ deal: hubspotDealId, lien: dossier.lien });
        }
      },
      (cause: unknown) => {
        logger.warn(
          `[ETIC Docs] dossier Drive illisible : ${normaliserErreur(cause).message}`,
        );
      },
    );
    return () => {
      actif = false;
    };
  }, [hubspotDealId, nombreDocuments, lien]);

  return lien;
}
