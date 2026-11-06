import { useCallback, useState } from "react";

/**
 * L'enregistrement d'un formulaire de réglages (Paramètres, prompts) : chaque clé modifiée part
 * l'une après l'autre. Un refus de la saisie reste sous son champ et les suivantes partent quand
 * même ; une panne arrête l'enregistrement et s'affiche en bandeau.
 *
 * `R` : ce que le champ refusé affiche (l'erreur, ou son motif).
 */
export function useEnregistrementParCle<R>() {
  const [refus, setRefus] = useState<Readonly<Record<string, R>>>({});
  const [panne, setPanne] = useState<unknown>(null);
  const [enCours, setEnCours] = useState(false);
  const [enregistre, setEnregistre] = useState(false);

  /**
   * Envoie chaque élément, dans l'ordre. `refusDe` lit le refus d'une saisie, ou `null` pour une
   * panne, qui arrête l'enregistrement.
   */
  async function enregistrer<E extends { cle: string }>(
    envois: readonly E[],
    envoyer: (envoi: E) => Promise<unknown>,
    refusDe: (erreur: unknown) => R | null,
  ) {
    setEnCours(true);
    setPanne(null);
    setEnregistre(false);
    const refuses: Record<string, R> = {};
    let echec: unknown = null;
    try {
      for (const envoi of envois) {
        try {
          await envoyer(envoi);
        } catch (erreur) {
          const motif = refusDe(erreur);
          if (motif === null) {
            echec = erreur;
            break;
          }
          refuses[envoi.cle] = motif;
        }
      }
    } catch (erreur) {
      // Une lecture du refus qui lève : une panne, pas un formulaire bloqué « en cours ».
      echec = erreur;
    } finally {
      setRefus(refuses);
      setPanne(echec);
      setEnCours(false);
      setEnregistre(echec === null && Object.keys(refuses).length === 0);
    }
  }

  const oublierRefus = useCallback((cle: string) => {
    setRefus((avant) => {
      if (!(cle in avant)) return avant;
      const { [cle]: _oublie, ...reste } = avant;
      return reste;
    });
  }, []);

  /** Une saisie change : son refus visait la précédente, et « Enregistré » ne vaut plus. */
  const saisieChangee = useCallback(
    (cle: string) => {
      setEnregistre(false);
      oublierRefus(cle);
    },
    [oublierRefus],
  );

  /** « Annuler » : refus et panne disparaissent avec la saisie. */
  const oublierTout = useCallback(() => {
    setRefus({});
    setPanne(null);
  }, []);

  return {
    refus,
    panne,
    enCours,
    enregistre,
    enregistrer,
    saisieChangee,
    oublierRefus,
    oublierTout,
  };
}
