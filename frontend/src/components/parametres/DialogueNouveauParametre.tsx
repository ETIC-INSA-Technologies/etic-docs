import { useState } from "react";
import { FormDialog, FormField, Input } from "@etic-insa/ui";
import { useCreerParametre } from "../../hooks/useParametres";
import {
  LONGUEUR_MAX_CLE_PARAMETRE,
  cleParametreValide,
} from "../../lib/parametres";
import { analyserJson } from "./reglages";

/**
 * Création d'une clé, par `POST /api/v1/parametres` : le serveur refuse une clé déjà présente
 * (`409`) au lieu de l'écraser comme le ferait `PUT`. Le refus local d'une clé déjà listée n'est
 * qu'un confort ; celle qu'un autre administrateur vient de créer n'est connue que du serveur,
 * dont le refus s'affiche en tête du dialogue.
 */
export function DialogueNouveauParametre({
  ouvert,
  onOuvertChange,
  clesExistantes,
  clesPresentees,
}: {
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
  clesExistantes: string[];
  /** Les clés que la page règle dans leur propre champ. */
  clesPresentees: readonly string[];
}) {
  const creation = useCreerParametre();
  const [cle, setCle] = useState("");
  const [texte, setTexte] = useState("");

  // La saisie est oubliée à la fermeture ; la bibliothèque ne la signale qu'une fois abandonnée.
  function changer(suivant: boolean) {
    if (!suivant) {
      setCle("");
      setTexte("");
    }
    onOuvertChange(suivant);
  }

  const cleSaisie = cle.trim();
  let erreurCle: string | null = null;
  if (cleSaisie !== "" && !cleParametreValide(cleSaisie)) {
    erreurCle =
      "Clé invalide\xa0: minuscules, chiffres et « _ », segments séparés par des points, " +
      `${LONGUEUR_MAX_CLE_PARAMETRE} caractères au plus.`;
  } else if (clesPresentees.includes(cleSaisie)) {
    // Ces clés ont leur champ, leur unité et leur validation : les créer en JSON brut
    // contournerait tout cela.
    erreurCle = "Ce réglage se modifie dans son propre champ, plus haut sur la page.";
  } else if (clesExistantes.includes(cleSaisie)) {
    erreurCle = "Cette clé existe déjà\xa0: modifiez sa valeur dans la liste.";
  }
  const { valeur, erreur: erreurValeur } = analyserJson(texte);
  const complet = cleSaisie !== "" && texte.trim() !== "" && !erreurCle && !erreurValeur;

  async function creer() {
    await creation.mutateAsync({ cle: cleSaisie, valeur });
  }

  return (
    <FormDialog
      ouvert={ouvert}
      onOuvertChange={changer}
      modifie={cle.trim() !== "" || texte.trim() !== ""}
      titre="Nouveau paramètre"
      description="Une clé n'a d'effet que si un traitement de l'application la lit."
      libelleEnvoyer="Créer"
      envoiDesactive={!complet}
      onEnvoyer={creer}
    >
      <FormField
        libelle="Clé"
        description="Minuscules, chiffres et « _ », segments séparés par des points&nbsp;: seuil.fraicheur_heures."
        erreur={erreurCle}
      >
        <Input
          value={cle}
          maxLength={LONGUEUR_MAX_CLE_PARAMETRE}
          spellCheck={false}
          autoComplete="off"
          className="font-mono"
          onChange={(e) => setCle(e.target.value)}
        />
      </FormField>
      <FormField
        libelle="Valeur (JSON)"
        description='Exemples : 12, "texte", true, {"a":1}.'
        erreur={texte.trim() === "" ? null : erreurValeur}
      >
        <Input
          value={texte}
          spellCheck={false}
          autoComplete="off"
          className="font-mono"
          onChange={(e) => setTexte(e.target.value)}
        />
      </FormField>
    </FormDialog>
  );
}
