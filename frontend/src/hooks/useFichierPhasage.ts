import { useState } from "react";
import { refusPhasageLocal } from "../lib/phasage";

/**
 * Le PDF d'un phasage technique choisi pour le dépôt, et son contrôle avant l'envoi —
 * commun au dépôt depuis la fiche d'une étude et au dépôt par lien signé.
 *
 * `controler` rend le fichier s'il peut partir, ou `null` en posant `refus` : un fichier qui
 * n'est pas un PDF ou qui dépasse la taille admise ne part pas. Choisir un autre fichier
 * efface le refus précédent.
 */
export function useFichierPhasage() {
  const [fichier, setFichier] = useState<File | null>(null);
  const [refus, setRefus] = useState<string | null>(null);

  function choisir(nouveau: File | null) {
    setFichier(nouveau);
    setRefus(null);
  }

  async function controler(): Promise<File | null> {
    if (!fichier) return null;
    const refusLocal = await refusPhasageLocal(fichier);
    setRefus(refusLocal);
    return refusLocal ? null : fichier;
  }

  return { fichier, refus, choisir, controler, vider: () => setFichier(null) };
}
