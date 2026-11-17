import { useRef, useState } from "react";
import { refusPhasageLocal } from "../lib/phasage";
import type { NatureSource } from "../types/api";

/**
 * Le PDF d'un document source choisi pour le dépôt — phasage technique, PC, CE ou BC, dont la
 * nature se choisit aussi —, son contrôle avant l'envoi, et le contexte de l'étude qui l'accompagne (PHA-01) — commun au dépôt depuis la fiche d'une étude
 * et au dépôt par lien signé.
 *
 * `controler` rend le fichier s'il peut partir, ou `null` en posant `refus` : un fichier qui
 * n'est pas un PDF ou qui dépasse la taille admise ne part pas. Choisir un autre fichier
 * efface le refus précédent, et rend caduc un contrôle en cours (il rend alors `null`).
 *
 * Le contexte part pré-rempli de celui de l'étude (`contexteInitial`) : ce que le dépôt envoie
 * le **remplace**. `formulaire` n'ajoute le champ `contexte` que s'il reste du texte une
 * fois les blancs retirés ; un champ vidé n'est pas joint, et le serveur efface alors le
 * contexte. La borne de 4000 caractères est tenue par la saisie (`ChampContexte`) ; le serveur
 * la recontrôle.
 */
export function useFichierPhasage(contexteInitial = "") {
  const [fichier, setFichier] = useState<File | null>(null);
  const [refus, setRefus] = useState<string | null>(null);
  // Aucune nature présélectionnée : le dépôt n'est possible qu'une fois choisie (PHA-08).
  const [nature, setNature] = useState<NatureSource | "">("");
  const [contexte, setContexte] = useState(contexteInitial);
  // Le contexte de l'étude a changé entre-temps : le champ repart de lui, le fichier reste.
  const [base, setBase] = useState(contexteInitial);
  if (base !== contexteInitial) {
    setBase(contexteInitial);
    setContexte(contexteInitial);
  }

  // Un fichier choisi ou retiré pendant le contrôle du précédent rend ce contrôle caduc.
  const choix = useRef(0);
  // Contrôle en cours (lecture du fichier) : le bouton d'envoi est occupé, un second clic
  // ne lance pas un second envoi.
  const [enControle, setEnControle] = useState(false);
  const controleEnCours = useRef(false);

  function choisir(nouveau: File | null) {
    choix.current += 1;
    setFichier(nouveau);
    setRefus(null);
  }

  async function controler(): Promise<File | null> {
    if (!fichier || controleEnCours.current) return null;
    const choixControle = choix.current;
    controleEnCours.current = true;
    setEnControle(true);
    try {
      const refusLocal = await refusPhasageLocal(fichier);
      if (choixControle !== choix.current) return null;
      setRefus(refusLocal);
      return refusLocal ? null : fichier;
    } finally {
      controleEnCours.current = false;
      setEnControle(false);
    }
  }

  /** Prêt à partir : un fichier ET sa nature, que le serveur exige sans valeur par défaut. */
  const pret = fichier !== null && nature !== "";

  /** Le corps du dépôt : `champs` (l'étude et la reprise, ou le jeton du lien), le fichier, sa
   *  nature et le contexte. */
  function formulaire(fichierControle: File, champs: Record<string, string>): FormData {
    const corps = new FormData();
    for (const [cle, valeur] of Object.entries(champs)) corps.append(cle, valeur);
    corps.append("fichier", fichierControle);
    if (nature !== "") corps.append("nature", nature);
    const texte = contexte.trim();
    if (texte !== "") corps.append("contexte", texte);
    return corps;
  }

  /** Après un dépôt : le fichier part, le contexte envoyé est désormais celui de l'étude. */
  function vider() {
    choix.current += 1;
    setFichier(null);
    setNature("");
  }

  return {
    fichier,
    refus,
    choisir,
    controler,
    enControle,
    nature,
    setNature,
    pret,
    contexte,
    setContexte,
    formulaire,
    vider,
  };
}

/** Le PDF d'un dépôt et ce qui l'accompagne, tel que `useFichierPhasage` le tient. */
export type FichierPhasage = ReturnType<typeof useFichierPhasage>;
