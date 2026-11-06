import { useCallback, useState } from "react";

/**
 * Le tiroir d'une liste piloté par l'URL (`?document=12`, `?erreur=3`…), partout le même :
 *
 *   • l'élément affiché est celui de la page courante, ou le dernier ouvert — un tri, un
 *     filtre ou un geste qui le fait sortir de la liste ne referme pas le tiroir ;
 *   • `undefined` tant que la liste se charge, `null` quand il est introuvable (absent de la
 *     page chargée, liste en échec, identifiant illisible) : le tiroir s'ouvre alors sur cet
 *     état, avec de quoi le fermer — un lien abîmé n'est jamais ignoré en silence ;
 *   • ouvrir et fermer posent ou retirent le paramètre en gardant la page (`definirVue`) ;
 *     les deux fonctions sont stables.
 */
export function useTiroirUrl<T extends { id: number }>(
  liste: {
    params: URLSearchParams;
    definirVue: (cle: string, valeur: string | null) => void;
  },
  cle: string,
  requete: { data?: { items: readonly T[] }; isSuccess: boolean; isError: boolean },
) {
  const brut = liste.params.get(cle);
  const idOuvert = brut === null ? null : Number(brut) || null;
  const [dernier, setDernier] = useState<T | null>(null);
  const dansLaPage =
    idOuvert === null ? undefined : requete.data?.items.find((element) => element.id === idOuvert);
  // Retenu dès qu'il paraît dans la page, même ouvert par un lien : il reste affiché quand
  // la liste ne le contient plus.
  if (dansLaPage && dansLaPage !== dernier) setDernier(dansLaPage);

  let element: T | null | undefined;
  if (brut !== null) {
    element =
      idOuvert === null
        ? null
        : (dansLaPage ??
          (dernier?.id === idOuvert ? dernier : undefined) ??
          (requete.isSuccess || requete.isError ? null : undefined));
  }

  const { definirVue } = liste;
  const ouvrir = useCallback(
    (choisi: T) => {
      setDernier(choisi);
      definirVue(cle, String(choisi.id));
    },
    [definirVue, cle],
  );
  const fermer = useCallback(() => definirVue(cle, null), [definirVue, cle]);
  /** Pour `onOpenChange` d'un `Sheet` : seule la fermeture a un effet. */
  const onOuvertChange = useCallback(
    (ouvert: boolean) => {
      if (!ouvert) fermer();
    },
    [fermer],
  );

  return { idOuvert, ouvert: brut !== null, element, ouvrir, fermer, onOuvertChange };
}
