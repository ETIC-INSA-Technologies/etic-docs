import { type ColumnPrefsOptionsTableau, useIsMobile } from "@etic-insa/ui";
import { useMemo } from "react";

type VisibilityState = ColumnPrefsOptionsTableau["visibiliteColonnes"];

const AUCUNE: readonly string[] = [];

/**
 * Les options de colonnes de `useColumnPrefs`, avec des colonnes masquées par la page sans
 * toucher aux préférences de « Colonnes » :
 * - `masquees` : celles qui ne diraient rien dans la vue (l'état quand tout est ouvert…) ;
 *   `useColumnPrefs` laisse affichée une colonne retirée de `disponibles`, d'où ce masquage ;
 * - `gardeesMobile` : sur téléphone, les seules colonnes réglables gardées, celles qui
 *   permettent de choisir la ligne (R17) — un tableau qui défile de côté coupe la colonne
 *   utile sans le dire. Absent : rien ne change sur téléphone.
 *
 * - `affichees` : celles que la vue impose (filtrer sur une donnée montre sa colonne, R8),
 *   au-dessus de tout le reste.
 *
 * Les listes passées doivent être stables (constantes de module). `mobile` dit à la page de
 * retirer le sélecteur de colonnes, qui n'aurait plus d'effet.
 */
export function useColonnesAffichees(
  options: ColumnPrefsOptionsTableau,
  {
    masquees = AUCUNE,
    affichees = AUCUNE,
    gardeesMobile,
  }: {
    masquees?: readonly string[];
    affichees?: readonly string[];
    gardeesMobile?: readonly string[];
  },
): { options: ColumnPrefsOptionsTableau; mobile: boolean } {
  const ecranMobile = useIsMobile();
  const mobile = ecranMobile && gardeesMobile !== undefined;
  const resultat = useMemo(() => {
    const aMasquer = [
      ...masquees,
      ...(mobile ? options.colonnesReglables.filter((c) => !gardeesMobile?.includes(c)) : []),
    ];
    const imposees = [...aMasquer, ...affichees];
    if (imposees.length === 0) return options;
    const imposer = (etat: VisibilityState): VisibilityState => ({
      ...etat,
      ...Object.fromEntries(aMasquer.map((colonne) => [colonne, false])),
      ...Object.fromEntries(affichees.map((colonne) => [colonne, true])),
    });
    return {
      ...options,
      visibiliteColonnes: imposer(options.visibiliteColonnes),
      // Un geste sur les colonnes part de l'état affiché ; les colonnes imposées ici gardent
      // leur préférence, que le geste ne voit pas.
      onVisibiliteColonnesChange: (maj) =>
        options.onVisibiliteColonnesChange((avant) => {
          const suivant = { ...(typeof maj === "function" ? maj(imposer(avant)) : maj) };
          for (const colonne of imposees) {
            if (colonne in avant || aMasquer.includes(colonne)) {
              suivant[colonne] = avant[colonne] ?? true;
            } else {
              delete suivant[colonne];
            }
          }
          return suivant;
        }),
    };
  }, [mobile, options, masquees, affichees, gardeesMobile]);
  return { options: resultat, mobile };
}
