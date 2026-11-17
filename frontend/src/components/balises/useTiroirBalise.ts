import { useUnsavedChangesGuard } from "@etic-insa/ui";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  useBlocker,
  useLocation,
  useNavigate,
  useSearchParams,
  type Location,
} from "react-router-dom";
import { NOUVELLE_BALISE, lireOuvertureBalise } from "../../lib/balises";
import type { Balise } from "../../types/api";
import { PARAM_BALISE } from "../typesDocument/SectionBalises";

/** Clé proposée à la création (`?balise=nouvelle&cle=…`), depuis une balise du template. */
const PARAM_CLE = "cle";

/** Marque, dans l'état d'historique, l'entrée ajoutée par l'ouverture du tiroir. */
const MARQUE_OUVERTURE = "tiroirBalise";

function baliseDe(location: Location) {
  return new URLSearchParams(location.search).get(PARAM_BALISE);
}

/**
 * Le tiroir d'une balise (`TiroirBalise`) hébergé par une page, piloté par l'URL
 * (`?balise=12`, `?balise=nouvelle`) — le même sur le référentiel et sur la page d'un type :
 *
 *   • ouvrir ajoute une entrée à l'historique : « Précédent » referme le tiroir, et le fermer
 *     y revient ; passer à une autre balise remplace cette entrée ; ouvert par un lien collé,
 *     ou après un changement de filtre, le fermer retire son paramètre ;
 *   • une saisie modifiée dans le tiroir retient la navigation qui la perdrait — quitter la
 *     page ou changer de balise — et la fermeture de l'onglet ; `pageModifiee`, la saisie de
 *     la page hôte, retient seulement le départ de la page. Lus au moment de naviguer : fermer
 *     le tiroir change l'adresse dans le même geste que cet état.
 *
 * `blocage` est à passer à `UnsavedChangesDialog` ; `modifie` dit si c'est le tiroir qui
 * retient.
 */
export function useTiroirBalise(
  referentiel: { data?: readonly Balise[]; isSuccess: boolean; isError: boolean },
  pageModifiee: () => boolean = () => false,
) {
  const naviguer = useNavigate();
  const [params, setParams] = useSearchParams();
  const parametre = params.get(PARAM_BALISE);
  const ouverture = lireOuvertureBalise(parametre, params.get(PARAM_CLE) ?? "", referentiel);

  // L'entrée d'historique ajoutée par l'ouverture porte cette marque : seule elle se referme
  // par « Précédent ». Un lien collé, un filtre changé tiroir ouvert (qui remplace l'entrée)
  // n'en ont pas : la fermeture retire alors le paramètre.
  const { state } = useLocation();
  const entreeOuverture = (state as { [MARQUE_OUVERTURE]?: boolean } | null)?.[MARQUE_OUVERTURE];
  const poser = useCallback(
    (valeur: string, cle = "") =>
      setParams(
        (avant) => {
          const suivants = new URLSearchParams(avant);
          suivants.set(PARAM_BALISE, valeur);
          if (cle) suivants.set(PARAM_CLE, cle);
          else suivants.delete(PARAM_CLE);
          return suivants;
        },
        // Passer d'une balise à une autre remplace l'entrée : fermer revient à la liste.
        parametre === null
          ? { state: { [MARQUE_OUVERTURE]: true } }
          : { replace: true, state },
      ),
    [setParams, parametre, state],
  );
  const ouvrir = useCallback((balise: Balise) => poser(String(balise.id)), [poser]);
  const creer = useCallback((cle = "") => poser(NOUVELLE_BALISE, cle), [poser]);

  const fermer = useCallback(() => {
    if (entreeOuverture) {
      void naviguer(-1);
      return;
    }
    setParams(
      (avant) => {
        const suivants = new URLSearchParams(avant);
        suivants.delete(PARAM_BALISE);
        suivants.delete(PARAM_CLE);
        return suivants;
      },
      { replace: true },
    );
  }, [entreeOuverture, naviguer, setParams]);

  const garde = useRef(false);
  const [modifie, setModifie] = useState(false);
  const onModification = useCallback((valeur: boolean) => {
    garde.current = valeur;
    setModifie(valeur);
  }, []);
  // Tiroir quitté sans passer par sa fermeture (« Précédent », départ confirmé) : sa saisie
  // n'existe plus, la garde non plus.
  useEffect(() => {
    if (parametre === null) garde.current = false;
  }, [parametre]);

  const blocage = useBlocker(
    useUnsavedChangesGuard<Location>(
      () => garde.current || pageModifiee(),
      (courante, suivante) =>
        courante.pathname === suivante.pathname &&
        (!garde.current || baliseDe(courante) === baliseDe(suivante)),
    ),
  );

  return {
    ouverture,
    ouvrir,
    creer,
    fermer,
    onModification,
    modifie: modifie && parametre !== null,
    blocage,
  };
}
