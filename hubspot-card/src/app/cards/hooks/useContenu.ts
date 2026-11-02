/**
 * Contenu en vigueur de l'étude, pour l'onglet Contenu (`GET /carte/contenu`).
 *
 * Lu à chaque affichage de l'onglet — une application de phasage, faite dans l'onglet Phasage,
 * ou une édition dans l'admin ont pu changer le JSON —, et relu sous l'onglet affiché après un
 * « Rafraîchir la synchro ». L'ouverture de la carte ne l'attend pas (NFR-10). Une
 * relecture laisse affiché le contenu déjà lu ; un échec ne l'efface pas (NFR-06).
 */

import { useCallback, useEffect, useState } from 'react';

import { chargerContenu, ErreurApi, normaliserErreur } from '../api/client.ts';
import type { ContenuEtude } from '../api/types.ts';

export interface EtatContenu {
  /** `undefined` avant la première lecture ; `null` : l'étude n'a pas encore de JSON. */
  contenu: ContenuEtude | null | undefined;
  /** La première lecture est en vol. */
  chargement: boolean;
  erreur: ErreurApi | null;
  relire: () => void;
}

/**
 * `affiche` : l'onglet est affiché. `version` : la synchronisation de l'étude, qui fait relire
 * l'onglet affiché — la seule écriture qu'on y déclenche (« Rafraîchir la synchro »).
 */
export function useContenu(
  hubspotDealId: string,
  affiche: boolean,
  version: string,
): EtatContenu {
  // Rattachés à leur transaction : ceux d'une autre fiche ne s'affichent jamais ici.
  const [lu, setLu] = useState<{
    deal: string;
    contenu: ContenuEtude | null;
  } | null>(null);
  const [echec, setEchec] = useState<{
    deal: string;
    erreur: ErreurApi;
  } | null>(null);
  const [jeton, setJeton] = useState(0);

  useEffect(() => {
    if (!affiche) {
      return;
    }
    let actif = true;
    chargerContenu(hubspotDealId).then(
      (reponse) => {
        if (actif) {
          setLu({ deal: hubspotDealId, contenu: reponse.contenu });
          setEchec(null);
        }
      },
      (cause: unknown) => {
        if (actif) {
          setEchec({ deal: hubspotDealId, erreur: normaliserErreur(cause) });
        }
      },
    );
    return () => {
      actif = false;
    };
  }, [hubspotDealId, affiche, version, jeton]);

  // « Réessayer » efface l'échec : la relecture s'annonce, et ne se relance pas deux fois.
  const relire = useCallback(() => {
    setEchec(null);
    setJeton((valeur) => valeur + 1);
  }, []);

  const contenu = lu?.deal === hubspotDealId ? lu.contenu : undefined;
  const erreur = echec?.deal === hubspotDealId ? echec.erreur : null;
  return {
    contenu,
    // Seule la première lecture s'annonce : une relecture laisse le contenu lu affiché.
    chargement: affiche && contenu === undefined && erreur === null,
    erreur,
    relire,
  };
}
