import { useState } from "react";
import { ErrorBanner, TooltipButton } from "@etic-insa/ui";
import { useCompleterPhasage } from "../../hooks/usePhasage";
import { MOTIF_SAISIE_EN_COURS, useSaisieSignalee } from "../../hooks/useSaisies";
import { ChampContexte } from "./ChampContexte";

/**
 * PHA-05 — compléter le contexte de l'étude, en langage naturel, et relancer l'analyse avec
 * lui : le fournisseur d'IA part de la fiche actuelle, corrections comprises, et la modifie à
 * sa lumière. Sert l'attente (ce que le document ne dit pas) comme le résultat d'une analyse
 * prête (ce qu'il faut y changer) : le même geste, sous le même nom.
 *
 * Un seul contexte, commun à tous : le champ est pré-rempli avec celui de l'étude, repart de
 * lui quand il change, et ce qui est envoyé le remplace. Une modification pas encore envoyée
 * retient la confirmation.
 */
export function FormulaireContexte({
  etudeId,
  contexteEtude,
  principale,
  exemple,
  retenu = false,
}: {
  etudeId: string;
  /** Le contexte de l'étude, qui pré-remplit le champ ; `null` sans contexte. */
  contexteEtude: string | null;
  principale: boolean;
  exemple: string;
  /** Une correction ouverte : la relance remplacerait le résultat et la perdrait sans un mot. */
  retenu?: boolean;
}) {
  const complement = useCompleterPhasage(etudeId);
  const enregistre = contexteEtude ?? "";
  const [texte, setTexte] = useState(enregistre);
  // Le contexte enregistré a changé (envoyé ici ou ailleurs) : le champ repart de lui. Une
  // saisie en cours survit à toute autre évolution de l'analyse.
  const [base, setBase] = useState(enregistre);
  if (base !== enregistre) {
    setBase(enregistre);
    setTexte(enregistre);
  }
  const contexte = texte.trim();
  useSaisieSignalee("contexte", contexte !== enregistre.trim());

  return (
    <div className="flex flex-col gap-3">
      <ChampContexte
        libelle="Contexte de l'étude"
        valeur={texte}
        onChange={setTexte}
        exemple={exemple}
        desactive={complement.isPending}
      />
      <div>
        <TooltipButton
          variant={principale ? "default" : "outline"}
          disabled={contexte === "" || retenu}
          verrou={
            retenu
              ? MOTIF_SAISIE_EN_COURS
              : contexte === ""
                ? "Saisissez d'abord le contexte."
                : undefined
          }
          enCours={complement.isPending}
          onClick={() => complement.mutate(contexte)}
        >
          Relancer l'analyse
        </TooltipButton>
      </div>
      {complement.error ? <ErrorBanner erreur={complement.error} /> : null}
    </div>
  );
}
