import { useState } from "react";
import { TAILLE_MAX_CONTEXTE } from "../../api/phasage";
import { useCompleterPhasage } from "../../hooks/usePhasage";
import { MOTIF_SAISIE_EN_COURS, useSaisieSignalee } from "../../hooks/useSaisies";
import { Button } from "../Button";
import { ErrorState } from "../ErrorState";
import { Field, Textarea } from "../Field";

/**
 * PHA-05 — un contexte rédigé en langage naturel, avec lequel l'analyse est relancée : le
 * fournisseur d'IA reprend le résultat conservé, corrections comprises, et le document à sa
 * lumière. Sert l'attente (ce que le document ne dit pas) comme l'aperçu d'une analyse prête
 * (ce qu'il faut y changer). Un texte écrit et pas encore envoyé retient la confirmation.
 */
export function FormulaireContexte({
  etudeId,
  principale,
  exemple,
  retenu = false,
}: {
  etudeId: string;
  principale: boolean;
  exemple: string;
  /** Une correction ouverte : la relance remplacerait l'aperçu et la perdrait sans un mot. */
  retenu?: boolean;
}) {
  const complement = useCompleterPhasage(etudeId);
  const [texte, setTexte] = useState("");
  const contexte = texte.trim();
  useSaisieSignalee("contexte", contexte !== "");

  return (
    <div className="space-y-2">
      <Field
        libelle="Contexte complémentaire"
        indice={`${contexte.length} / ${TAILLE_MAX_CONTEXTE} caractères`}
      >
        {(id) => (
          <Textarea
            id={id}
            rows={4}
            value={texte}
            maxLength={TAILLE_MAX_CONTEXTE}
            disabled={complement.isPending}
            placeholder={exemple}
            onChange={(e) => setTexte(e.target.value)}
          />
        )}
      </Field>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          variante={principale ? "primaire" : "secondaire"}
          taille="sm"
          disabled={contexte === "" || retenu}
          occupe={complement.isPending}
          onClick={() => complement.mutate(contexte, { onSuccess: () => setTexte("") })}
        >
          Relancer avec ce contexte
        </Button>
        {retenu && <span className="text-xs text-muted">{MOTIF_SAISIE_EN_COURS}</span>}
      </div>
      {complement.error ? <ErrorState erreur={complement.error} compact /> : null}
    </div>
  );
}
