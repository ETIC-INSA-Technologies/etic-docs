/**
 * Rétribution des intervenants fixée depuis la carte (GEN-08) — réglée en place dans l'onglet
 * « Intervenants », sur le modèle de `useFrais`.
 *
 * Le taux d'un intervenant est la part du prix du JEH facturé au client qui lui revient. La
 * fenêtre le relit à chaque ouverture (la liste des intervenants a pu changer dans HubSpot),
 * pré-remplit chaque contrôle avec le taux enregistré, et n'envoie que les taux **modifiés** : un
 * intervenant laissé tel quel garde le sien. Un document qui imprime le taux (RM, RMAV) ne le règle
 * pas : sa génération est refusée tant qu'il n'est pas fixé ici (GEN-04).
 */

import { logger } from '@hubspot/ui-extensions';
import { useCallback, useMemo, useRef, useState } from 'react';

import {
  ErreurApi,
  confirmerRetribution,
  lireRetribution,
  normaliserErreur,
  refusPourIncoherence,
  type TauxAConfirmer,
} from '../api/client.ts';
import type { FenetreRetribution, TauxRetribution } from '../api/types.ts';

/**
 * Un contrôle de la fenêtre, tel que l'écran l'affiche : le taux servi, la valeur en cours de
 * saisie, et le verdict « inhabituel » qui s'applique à celle des deux qui est affichée.
 *
 * Forme propre à l'écran : elle n'est servie par aucune route, et n'a donc rien à faire dans
 * `api/types.ts`.
 */
export interface LigneRetribution {
  hubspot_contact_id: string;
  /** Taux affiché : la saisie en cours si elle existe, sinon le taux enregistré. */
  valeur: number | null;
  /** Vrai tant que la saisie diffère du taux enregistré : elle partira à l'enregistrement. */
  modifie: boolean;
  /** JEH de l'intervenant (MET-06) : ce que le taux rétribue. `null` si aucune phase ne le cite. */
  nb_jeh: number | null;
  /** Hors de l'intervalle usuel **servi par le serveur** : la carte avertit, sans bloquer. */
  inhabituel: boolean;
}

/** Le taux affiché pour un intervenant : la saisie en cours, sinon ce que le serveur a enregistré. */
function valeurAffichee(
  ligne: TauxRetribution,
  saisies: Record<string, number>,
): number | null {
  const saisie = saisies[ligne.hubspot_contact_id];
  return saisie === undefined ? ligne.taux_pourcent : saisie;
}

/** Un taux est inhabituel hors de l'intervalle **servi** : la carte ne recopie aucun seuil. */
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

export type ActionRetributionEnCours = 'lecture' | 'enregistrement';

export interface EtatRetribution {
  /** Seuils, pas et message servis par le serveur ; `null` avant la première lecture. */
  fenetre: FenetreRetribution | null;
  lignes: LigneRetribution[];
  actionEnCours: ActionRetributionEnCours | null;
  erreur: ErreurApi | null;
  /** Le dernier refus tient à une incohérence de l'étude (MET-10) : relire le contexte. */
  refusIncoherence: boolean;
  /** Au moins un taux modifié : « Enregistrer » s'active. */
  enregistrable: boolean;
  /** Ouvre la fenêtre : relit les taux et oublie toute saisie précédente. */
  ouvrir: () => void;
  /**
   * Ferme la fenêtre : oublie la fenêtre servie, les saisies et le refus. Le SDK garde monté le
   * contenu d'un `overlay` fermé : sans cela, un contrôle par intervenant y resterait rendu.
   */
  fermer: () => void;
  reglerTaux: (hubspotContactId: string, tauxPourcent: number) => void;
  /** Rend `true` si les taux ont été enregistrés — c'est ce qui referme la fenêtre. */
  enregistrer: () => Promise<boolean>;
}

export function useRetribution(hubspotDealId: string): EtatRetribution {
  const [fenetre, setFenetre] = useState<FenetreRetribution | null>(null);
  // Taux saisis, par identifiant de contact ; vidé à chaque lecture et à chaque enregistrement.
  const [saisies, setSaisies] = useState<Record<string, number>>({});
  const [actionEnCours, setActionEnCours] =
    useState<ActionRetributionEnCours | null>(null);
  const [erreur, setErreur] = useState<ErreurApi | null>(null);
  /*
   * Numéro de l'ouverture en cours, avancé à chaque ouverture et à chaque fermeture. Une réponse
   * qui arrive après une fermeture — ou pendant une ouverture suivante — n'écrit rien : elle
   * décrirait une fenêtre qui n'est plus celle qu'on regarde.
   */
  const ouverture = useRef(0);

  const appliquer = useCallback((servie: FenetreRetribution) => {
    setFenetre(servie);
    setSaisies({});
  }, []);

  const executer = useCallback(
    async (
      action: ActionRetributionEnCours,
      travail: (aJour: () => boolean) => Promise<void>,
    ): Promise<boolean> => {
      const numero = ouverture.current;
      const aJour = () => numero === ouverture.current;
      setActionEnCours(action);
      setErreur(null);
      try {
        await travail(aJour);
        return aJour();
      } catch (cause) {
        const refus = normaliserErreur(cause);
        logger.warn(
          `[ETIC Docs] rétribution : action « ${action} » refusée (${refus.code})`,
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
    ouverture.current += 1;
    setFenetre(null);
    setSaisies({});
    void executer('lecture', async (aJour) => {
      const servie = await lireRetribution(hubspotDealId);
      if (aJour()) appliquer(servie);
    });
  }, [appliquer, executer, hubspotDealId]);

  const fermer = useCallback(() => {
    ouverture.current += 1;
    setFenetre(null);
    setSaisies({});
    setErreur(null);
    setActionEnCours(null);
  }, []);

  /*
   * Le champ rend `NaN` quand il est vidé, et un nombre décimal si on en tape un : un champ
   * vide retire la saisie (le taux enregistré reste affiché et rien ne part), tout autre
   * nombre est ramené à un entier de 0 à 100 — ce que le serveur accepte.
   */
  const reglerTaux = useCallback((contactId: string, tauxPourcent: number) => {
    setSaisies((precedentes) => {
      if (Number.isFinite(tauxPourcent)) {
        return {
          ...precedentes,
          [contactId]: Math.min(100, Math.max(0, Math.round(tauxPourcent))),
        };
      }
      const { [contactId]: _retire, ...autres } = precedentes;
      return autres;
    });
  }, []);

  const lignes = useMemo<LigneRetribution[]>(
    () =>
      (fenetre?.taux ?? []).map((ligne) => {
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
            modifie && fenetre !== null
              ? estInhabituel(valeur, fenetre)
              : ligne.inhabituel,
        };
      }),
    [fenetre, saisies],
  );

  const aEnregistrer = useMemo<TauxAConfirmer[]>(
    () =>
      lignes.flatMap((ligne) =>
        ligne.modifie && ligne.valeur !== null
          ? [
              {
                hubspotContactId: ligne.hubspot_contact_id,
                tauxPourcent: ligne.valeur,
              },
            ]
          : [],
      ),
    [lignes],
  );

  const enregistrer = useCallback(async (): Promise<boolean> => {
    if (aEnregistrer.length === 0) return false;
    return executer('enregistrement', async (aJour) => {
      const servie = await confirmerRetribution(hubspotDealId, aEnregistrer);
      logger.info(
        `[ETIC Docs] rétribution confirmée pour l'étude ${servie.etude_id} : ${aEnregistrer.length} taux`,
      );
      if (aJour()) appliquer(servie);
    });
  }, [aEnregistrer, appliquer, executer, hubspotDealId]);

  // Un objet stable tant que rien ne change : l'onglet qui le lit n'est rendu à nouveau que sur
  // un changement réel.
  return useMemo(
    () => ({
      fenetre,
      lignes,
      actionEnCours,
      erreur,
      refusIncoherence: erreur !== null && refusPourIncoherence(erreur),
      enregistrable: aEnregistrer.length > 0,
      ouvrir,
      fermer,
      reglerTaux,
      enregistrer,
    }),
    [
      fenetre,
      lignes,
      actionEnCours,
      erreur,
      aEnregistrer,
      ouvrir,
      fermer,
      reglerTaux,
      enregistrer,
    ],
  );
}
