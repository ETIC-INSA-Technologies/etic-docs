import { useState } from "react";
import { refusPhasageLocal } from "../lib/phasage";

/**
 * Le PDF d'un phasage technique choisi pour le dépôt, son contrôle avant l'envoi, et le
 * contexte de l'étude qui l'accompagne (PHA-01) — commun au dépôt depuis la fiche d'une étude
 * et au dépôt par lien signé.
 *
 * `controler` rend le fichier s'il peut partir, ou `null` en posant `refus` : un fichier qui
 * n'est pas un PDF ou qui dépasse la taille admise ne part pas. Choisir un autre fichier
 * efface le refus précédent.
 *
 * Le contexte part pré-rempli de celui de l'étude (`contexteInitial`) : ce que le dépôt envoie
 * le **remplace**. `joindreContexte` n'ajoute le champ `contexte` que s'il reste du texte une
 * fois les blancs retirés ; un champ vidé n'est pas joint, et le serveur efface alors le
 * contexte. La borne de 4000 caractères est tenue par la saisie (`ChampContexte`) ; le serveur
 * la recontrôle.
 */
export function useFichierPhasage(contexteInitial = "") {
  const [fichier, setFichier] = useState<File | null>(null);
  const [refus, setRefus] = useState<string | null>(null);
  const [contexte, setContexte] = useState(contexteInitial);
  // Le contexte de l'étude a changé entre-temps : le champ repart de lui, le fichier reste.
  const [base, setBase] = useState(contexteInitial);
  if (base !== contexteInitial) {
    setBase(contexteInitial);
    setContexte(contexteInitial);
  }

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

  /** Après un dépôt : le fichier part, le contexte envoyé est désormais celui de l'étude. */
  function vider() {
    setFichier(null);
  }

  return { fichier, refus, choisir, controler, contexte, setContexte, joindreContexte, vider };
}
