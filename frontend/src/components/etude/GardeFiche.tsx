import { UnsavedChangesDialog } from "@etic-insa/ui";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useGardeNavigation } from "../../hooks/useGardeNavigation";
import { ETAT_ETUDE_SUPPRIMEE, dansLaFicheEtude } from "../../lib/etudes";

/** Les saisies de la fiche qui retiennent la navigation, et ce que chacune perdrait. */
const SAISIES = {
  json: "du JSON d'étude",
  correction: "de la correction des phases, livrables et éléments client",
} as const;
type Saisie = keyof typeof SAISIES;

const ContexteGarde = createContext<((saisie: Saisie, modifie: boolean) => void) | null>(null);

/**
 * R9 — la garde de navigation de la fiche d'une étude, une pour toute la fiche : un routeur
 * n'admet qu'un blocage à la fois, et deux saisies peuvent être en cours ensemble (le JSON dans
 * son onglet, la correction dans l'Aperçu, montés tous deux). Changer d'onglet garde les deux ;
 * quitter la fiche, ou fermer l'onglet du navigateur, demande confirmation. Après la
 * suppression de l'étude, la saisie n'a plus où s'enregistrer : le départ n'est pas retenu.
 */
export function GardeFiche({ etudeId, children }: { etudeId: string; children: ReactNode }) {
  const [enCours, setEnCours] = useState<ReadonlySet<Saisie>>(new Set());
  const signaler = useCallback((saisie: Saisie, modifie: boolean) => {
    setEnCours((avant) => {
      if (avant.has(saisie) === modifie) return avant;
      const suivant = new Set(avant);
      if (modifie) suivant.add(saisie);
      else suivant.delete(saisie);
      return suivant;
    });
  }, []);

  const blocage = useGardeNavigation(
    enCours.size > 0,
    (_, suivante) =>
      dansLaFicheEtude(suivante.pathname, etudeId) ||
      (suivante.state as typeof ETAT_ETUDE_SUPPRIMEE | null)?.etudeSupprimee === true,
  );
  const perdues = useMemo(() => [...enCours].map((saisie) => SAISIES[saisie]), [enCours]);

  return (
    <ContexteGarde.Provider value={signaler}>
      {children}
      <UnsavedChangesDialog
        blocage={blocage}
        description={`Quitter la fiche perdra les modifications ${perdues.join(" et ")}, qui ne sont pas enregistrées.`}
      />
    </ContexteGarde.Provider>
  );
}

/** Signale à la garde de la fiche une saisie en cours ; retirée au démontage. */
export function useSaisieFiche(saisie: Saisie, modifie: boolean) {
  const signaler = useContext(ContexteGarde);
  useEffect(() => {
    signaler?.(saisie, modifie);
  }, [signaler, saisie, modifie]);
  useEffect(() => () => signaler?.(saisie, false), [signaler, saisie]);
}
