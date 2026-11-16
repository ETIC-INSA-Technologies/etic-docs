/**
 * Contenu en vigueur de l'étude, pour l'onglet Contenu (`GET /carte/contenu`), et sa correction
 * (`POST /carte/contenu/correction`, GEN-17).
 *
 * Lu à chaque affichage de l'onglet — une application de phasage, faite dans l'onglet Phasage,
 * ou une édition dans l'admin ont pu changer le JSON —, et relu sous l'onglet affiché après un
 * « Rafraîchir la synchro ». L'ouverture de la carte ne l'attend pas (NFR-10). Une
 * relecture laisse affiché le contenu déjà lu ; un échec ne l'efface pas (NFR-06).
 *
 * Une correction enregistrée remplace le contenu par celui que le serveur relit, garde les
 * incohérences qu'elle a créées pour les annoncer (MET-17), et fait relire le contexte : le
 * bandeau des incohérences et la section des livrables suivent. Un refus pour un intervenant
 * ajouté dans HubSpot que la répartition omet relit le contenu, qui le sert à l'éditeur resté
 * ouvert — saisie gardée — ; tout autre refus s'affiche, le contenu inchangé.
 */

import { useCallback, useEffect, useRef, useState } from 'react';

import {
  chargerContenu,
  corrigerContenu,
  ErreurApi,
  normaliserErreur,
  refusRepartitionASaisir,
  type CorrectionsContenuEnvoyees,
} from '../api/client.ts';
import type {
  ContenuEtude,
  CorrectionsContenu,
  IncoherencePrevue,
} from '../api/types.ts';

export interface EtatContenu {
  /** `undefined` avant la première lecture ; `null` : l'étude n'a pas encore de JSON. */
  contenu: ContenuEtude | null | undefined;
  /** Ce que « Corriger » pré-remplit ; `null` : rien à corriger (aucune phase). */
  corrections: CorrectionsContenu | null;
  /** La première lecture est en vol. */
  chargement: boolean;
  erreur: ErreurApi | null;
  relire: () => void;
  /** Enregistre une correction ; vrai si elle l'est — l'éditeur se referme alors. */
  corriger: (corps: CorrectionsContenuEnvoyees) => Promise<boolean>;
  /** Efface le refus de la dernière tentative, pas l'annonce d'une correction enregistrée. */
  oublierRefus: () => void;
  enregistrement: boolean;
  erreurCorrection: ErreurApi | null;
  /** Incohérences créées par la dernière correction ; `null` tant qu'aucune n'est enregistrée. */
  incoherencesCreees: IncoherencePrevue[] | null;
}

interface Lu {
  deal: string;
  contenu: ContenuEtude | null;
  corrections: CorrectionsContenu | null;
}

interface Correction {
  deal: string;
  erreur: ErreurApi | null;
  incoherencesCreees: IncoherencePrevue[] | null;
}

/**
 * `affiche` : l'onglet est affiché. `version` : la synchronisation de l'étude, qui fait relire
 * l'onglet affiché. `onCorrige` : relire le contexte après une correction enregistrée.
 */
export function useContenu(
  hubspotDealId: string,
  affiche: boolean,
  version: string,
  onCorrige: () => void,
): EtatContenu {
  // Rattachés à leur transaction : ceux d'une autre fiche ne s'affichent jamais ici.
  const [lu, setLu] = useState<Lu | null>(null);
  const [echec, setEchec] = useState<{
    deal: string;
    erreur: ErreurApi;
  } | null>(null);
  const [jeton, setJeton] = useState(0);
  const [enregistrement, setEnregistrement] = useState(false);
  const [correction, setCorrection] = useState<Correction | null>(null);
  // Compte les corrections lancées : une lecture partie avant l'une d'elles est périmée, et ne
  // remplace pas le contenu que la correction a rendu.
  const corrections = useRef(0);

  useEffect(() => {
    if (!affiche) {
      return;
    }
    let actif = true;
    const depart = corrections.current;
    chargerContenu(hubspotDealId).then(
      (reponse) => {
        if (actif && corrections.current === depart) {
          setLu({
            deal: hubspotDealId,
            contenu: reponse.contenu,
            corrections: reponse.corrections,
          });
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

  const corriger = useCallback(
    async (corps: CorrectionsContenuEnvoyees): Promise<boolean> => {
      corrections.current += 1;
      setEnregistrement(true);
      setCorrection(null);
      try {
        const reponse = await corrigerContenu(hubspotDealId, corps);
        setLu({
          deal: hubspotDealId,
          contenu: reponse.contenu,
          corrections: reponse.corrections,
        });
        setCorrection({
          deal: hubspotDealId,
          erreur: null,
          incoherencesCreees: reponse.incoherences_creees,
        });
        onCorrige();
        return true;
      } catch (cause: unknown) {
        const erreur = normaliserErreur(cause);
        setCorrection({
          deal: hubspotDealId,
          erreur,
          incoherencesCreees: null,
        });
        if (refusRepartitionASaisir(erreur)) {
          setJeton((valeur) => valeur + 1);
        }
        return false;
      } finally {
        setEnregistrement(false);
      }
    },
    [hubspotDealId, onCorrige],
  );

  // L'éditeur refermé sans enregistrer : le refus de la tentative ne reste pas affiché. Une
  // correction enregistrée, elle, reste annoncée.
  const oublierRefus = useCallback(() => {
    setCorrection((courante) => (courante?.erreur ? null : courante));
  }, []);

  const courant = lu?.deal === hubspotDealId ? lu : null;
  const contenu = courant === null ? undefined : courant.contenu;
  const erreur = echec?.deal === hubspotDealId ? echec.erreur : null;
  const corrige = correction?.deal === hubspotDealId ? correction : null;
  return {
    contenu,
    corrections: courant?.corrections ?? null,
    // Seule la première lecture s'annonce : une relecture laisse le contenu lu affiché.
    chargement: affiche && contenu === undefined && erreur === null,
    erreur,
    relire,
    corriger,
    oublierRefus,
    enregistrement,
    erreurCorrection: corrige?.erreur ?? null,
    incoherencesCreees: corrige?.incoherencesCreees ?? null,
  };
}
