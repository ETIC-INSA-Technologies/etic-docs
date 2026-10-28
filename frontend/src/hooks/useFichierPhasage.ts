import { useState } from "react";
import { refusPhasageLocal } from "../lib/phasage";

/**
 * Le PDF d'un phasage technique choisi pour le dépôt, son contrôle avant l'envoi, et le
 * contexte facultatif qui l'accompagne (PHA-01) — commun au dépôt depuis la fiche d'une étude
 * et au dépôt par lien signé.
 *
 * `controler` rend le fichier s'il peut partir, ou `null` en posant `refus` : un fichier qui
 * n'est pas un PDF ou qui dépasse la taille admise ne part pas. Choisir un autre fichier
 * efface le refus précédent.
 *
 * `joindreContexte` ajoute le champ `contexte` au formulaire **seulement** s'il reste du texte
 * une fois les blancs retirés : un dépôt sans contexte part exactement comme avant. La borne
 * de 4000 caractères est tenue par la saisie (`ChampContexte`) ; le serveur la recontrôle.
 */
export function useFichierPhasage() {
  const [fichier, setFichier] = useState<File | null>(null);
  const [refus, setRefus] = useState<string | null>(null);
  const [contexte, setContexte] = useState("");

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

  function joindreContexte(formulaire: FormData) {
    const texte = contexte.trim();
    if (texte !== "") formulaire.append("contexte", texte);
  }

  function vider() {
    setFichier(null);
    setContexte("");
  }

  return { fichier, refus, choisir, controler, contexte, setContexte, joindreContexte, vider };
}
