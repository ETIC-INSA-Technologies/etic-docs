import { useState } from "react";
import { Button, ErrorBanner, FormField, SectionCard, Textarea } from "@etic-insa/ui";
import { useCorrigerPhasage } from "../../hooks/usePhasage";
import { useSaisieSignalee } from "../../hooks/useSaisies";
import type { AnalysePhasage, SyntheseCorrigee } from "../../types/api";

const CHAMPS: { cle: keyof SyntheseCorrigee; libelle: string }[] = [
  { cle: "description", libelle: "Description" },
  { cle: "objectifs", libelle: "Objectifs" },
  { cle: "limites", libelle: "Limites" },
];

/**
 * PHA-10 — la synthèse d'une analyse, corrigée dans son résultat sans appel à l'IA. Remplacée
 * en entier : un champ vidé l'efface. Rien n'est écrit au JSON d'étude avant la confirmation.
 */
export function CorrectionSynthese({
  etudeId,
  analyse,
  titre,
  onFermer,
}: {
  etudeId: string;
  analyse: AnalysePhasage;
  titre: string;
  onFermer: () => void;
}) {
  const correction = useCorrigerPhasage(etudeId);
  useSaisieSignalee("correction", true);
  // Prête : le payload que l'application écrirait ; incomplète : le résultat, sans aperçu.
  const actuelle = (analyse.apercu?.json_etude ?? analyse.resultat)?.synthese;
  const [saisie, setSaisie] = useState<Record<keyof SyntheseCorrigee, string>>({
    description: actuelle?.description ?? "",
    objectifs: actuelle?.objectifs ?? "",
    limites: actuelle?.limites ?? "",
  });

  function enregistrer() {
    const synthese: SyntheseCorrigee = {
      description: saisie.description.trim() || null,
      objectifs: saisie.objectifs.trim() || null,
      limites: saisie.limites.trim() || null,
    };
    correction.mutate({ synthese }, { onSuccess: onFermer });
  }

  return (
    <SectionCard titre={titre}>
      <div className="flex flex-col gap-3">
        {CHAMPS.map(({ cle, libelle }) => (
          <FormField key={cle} libelle={libelle}>
            <Textarea
              rows={3}
              value={saisie[cle]}
              disabled={correction.isPending}
              onChange={(e) => setSaisie((avant) => ({ ...avant, [cle]: e.target.value }))}
            />
          </FormField>
        ))}
        {correction.error ? <ErrorBanner erreur={correction.error} /> : null}
        <p className="text-sm text-muted-foreground">
          Rien n'est écrit au JSON d'étude avant la confirmation.
        </p>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" enCours={correction.isPending} onClick={enregistrer}>
            Enregistrer
          </Button>
          <Button size="sm" variant="ghost" disabled={correction.isPending} onClick={onFermer}>
            Annuler
          </Button>
        </div>
      </div>
    </SectionCard>
  );
}
