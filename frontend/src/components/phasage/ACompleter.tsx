import { useState } from "react";
import { Button, Disclosure, SectionCard } from "@etic-insa/ui";
import type { CibleCorrection } from "../../lib/corrections";
import { compteManques, separerManques } from "../../lib/phasage";
import type { AnalysePhasage, ManquePhasage } from "../../types/api";
import { FormulaireCorrection } from "./CorrectionApercu";

/**
 * PHA-10 — ce que l'analyse n'a pas pu établir, avant le résultat. Une ligne par manque,
 * nommée par son élément (« Phase 2 — nombre de JEH ») : les bloquants d'abord, comptés avec
 * les facultatifs, qui sont repliés. Chaque ligne ouvre la correction de CET élément
 * seulement, sans nouvel appel à l'IA ; une ligne comblée quitte la liste au prochain état
 * servi.
 *
 * La synthèse n'a pas d'éditeur : sa ligne se lit, et c'est le contexte qui la comble.
 * `corrigeable` : seule une analyse incomplète ou prête se corrige (une analyse en attente
 * d'un écart avec HubSpot montre sa liste sans l'ouvrir).
 */
export function ACompleter({
  etudeId,
  analyse,
  corrigeable,
}: {
  etudeId: string;
  analyse: AnalysePhasage;
  corrigeable: boolean;
}) {
  const [ouvert, setOuvert] = useState<ManquePhasage | null>(null);
  const { bloquants, facultatifs } = separerManques(analyse.manques);
  if (analyse.manques.length === 0) return null;

  return (
    <div className="flex flex-col gap-4">
      <SectionCard
        titre="À compléter"
        description={compteManques(bloquants.length, facultatifs.length)}
      >
        <div className="flex flex-col gap-3">
          <Lignes manques={bloquants} corrigeable={corrigeable} onOuvrir={setOuvert} />
          {facultatifs.length > 0 && (
            <Disclosure titre="Facultatifs" compteur={facultatifs.length} variante="carte">
              <Lignes manques={facultatifs} corrigeable={corrigeable} onOuvrir={setOuvert} />
            </Disclosure>
          )}
        </div>
      </SectionCard>

      {ouvert !== null && ouvert.cible.type !== "synthese" && (
        <FormulaireCorrection
          // Une autre ligne repart de zéro : l'éditeur ne garde que la saisie de la sienne.
          key={ouvert.champ}
          etudeId={etudeId}
          analyse={analyse}
          cible={{ type: ouvert.cible.type, rang: ouvert.cible.rang } satisfies CibleCorrection}
          titre={ouvert.element_libelle}
          onFermer={() => setOuvert(null)}
        />
      )}
    </div>
  );
}

function Lignes({
  manques,
  corrigeable,
  onOuvrir,
}: {
  manques: ManquePhasage[];
  corrigeable: boolean;
  onOuvrir: (manque: ManquePhasage) => void;
}) {
  return (
    <ul className="flex flex-col divide-y">
      {manques.map((manque) => (
        <li
          key={manque.champ}
          className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm first:pt-0 last:pb-0"
        >
          <span className="min-w-0">
            <span className="font-medium">{manque.element_libelle}</span>
            <span className="text-muted-foreground"> · {manque.raison}</span>
          </span>
          {corrigeable && manque.cible.type !== "synthese" && (
            <Button
              size="sm"
              variant="outline"
              aria-label={`Compléter ${manque.element_libelle}`}
              onClick={() => onOuvrir(manque)}
            >
              Compléter
            </Button>
          )}
        </li>
      ))}
    </ul>
  );
}
