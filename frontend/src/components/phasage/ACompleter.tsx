import { useState } from "react";
import type { CibleCorrection } from "../../lib/corrections";
import { compteManques, separerManques } from "../../lib/phasage";
import type { AnalysePhasage, ManquePhasage } from "../../types/api";
import { Button } from "../Button";
import { Card, CardBody, CardHeader } from "../Card";
import { FormulaireCorrection } from "./CorrectionApercu";

/**
 * PHA-10 — ce que l'analyse n'a pas pu établir, avant l'aperçu. Une ligne par manque, nommée
 * par son élément (« Phase 2 — nombre de JEH ») : les bloquants d'abord, comptés avec les
 * facultatifs, qui sont repliés. Chaque ligne ouvre la correction de CET élément seulement,
 * sans nouvel appel à l'IA ; une ligne comblée quitte la liste au prochain état servi.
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
    <div className="space-y-4">
      <Card>
        <CardHeader
          titre="À compléter"
          description={compteManques(bloquants.length, facultatifs.length)}
        />
        <CardBody className="space-y-3">
          <Lignes manques={bloquants} corrigeable={corrigeable} onOuvrir={setOuvert} />
          {facultatifs.length > 0 && (
            <details className="rounded-md border border-line px-3 py-2">
              <summary className="cursor-pointer text-sm font-medium text-ink">
                Facultatifs ({facultatifs.length})
              </summary>
              <div className="mt-2">
                <Lignes manques={facultatifs} corrigeable={corrigeable} onOuvrir={setOuvert} />
              </div>
            </details>
          )}
        </CardBody>
      </Card>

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
    <ul className="space-y-2">
      {manques.map((manque) => (
        <li
          key={manque.champ}
          className="flex flex-wrap items-center justify-between gap-2 text-sm"
        >
          <span className="min-w-0">
            <span className="font-medium text-ink">{manque.element_libelle}</span>
            <span className="text-muted"> · {manque.raison}</span>
          </span>
          {corrigeable && manque.cible.type !== "synthese" && (
            <Button
              taille="sm"
              variante="secondaire"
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
