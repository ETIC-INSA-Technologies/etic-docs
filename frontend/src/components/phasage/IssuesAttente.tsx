import { useState } from "react";
import { TAILLE_MAX_CONTEXTE } from "../../api/phasage";
import { useCompleterPhasage, useReverifierPhasage } from "../../hooks/usePhasage";
import type { AnalysePhasage, EtatAnalyse } from "../../types/api";
import { Button } from "../Button";
import { Card, CardHeader } from "../Card";
import { ErrorState } from "../ErrorState";
import { Field, Textarea } from "../Field";
import { FormulaireDepot } from "./FormulaireDepot";
import { FormulaireRepartition } from "./FormulaireRepartition";

/* -- Les issues de l'attente (PHA-05) -------------------------------------- */

/**
 * Les issues, présentées comme des CHOIX : chacune porte ce qu'elle suppose
 * d'avoir fait avant, ce qu'elle coûte et ce qu'elle préserve. Alignées en
 * boutons, elles se vaudraient — or la dernière jette le travail fait et les
 * autres le gardent, et seul le complément appelle le fournisseur d'IA.
 *
 * La répartition des JEH ne s'offre que si la transaction a plusieurs
 * intervenants (`analyse.repartition` non nul) : avec un seul, il fait tout.
 */
export function IssuesAttente({ etudeId, analyse }: { etudeId: string; analyse: AnalysePhasage }) {
  // Le serveur désigne l'issue qui lève l'attente : seul son bouton est mis en avant.
  const principale = analyse.issues[0];
  return (
    <Card>
      <CardHeader titre="Sortir de l'attente" />
      <ol className="divide-y divide-line">
        {analyse.repartition && (
          <li className="px-4 py-4">
            <Issue
              titre="Répartir les JEH"
              description="La transaction compte plusieurs intervenants : indiquez les JEH de chacun sur chaque phase."
            >
              <FormulaireRepartition
                // Repart de ce que le serveur connaît après chaque évolution de l'analyse.
                key={analyse.updated_at}
                etudeId={etudeId}
                repartition={analyse.repartition}
                principale={principale === "repartir"}
              />
            </Issue>
          </li>
        )}
        <li className="px-4 py-4">
          <Reverifier
            etudeId={etudeId}
            etat={analyse.etat}
            principale={principale === "reverifier"}
          />
        </li>
        <li className="px-4 py-4">
          <Completer etudeId={etudeId} principale={principale === "completer"} />
        </li>
        <li className="px-4 py-4">
          <ReprendreDeZero etudeId={etudeId} />
        </li>
      </ol>
    </Card>
  );
}

/**
 * La revérification recontrôle le RÉSULTAT CONSERVÉ, sans rien redemander à
 * l'IA. Ce qu'elle peut lever dépend donc de l'état :
 *
 *   • `en_attente`, c'est l'issue attendue — l'écart vient de la transaction,
 *     corrigée dans HubSpot, et le recontrôle en prend acte ;
 *   • `incomplete`, ce qui manque vient du DOCUMENT : la recontrôler ne peut
 *     rien y ajouter. Le serveur l'accepte, mais l'intitulé ne doit pas faire
 *     croire le contraire — c'est le complément qui lève un manque.
 */
function Reverifier({
  etudeId,
  etat,
  principale,
}: {
  etudeId: string;
  etat: EtatAnalyse;
  principale: boolean;
}) {
  const reverification = useReverifierPhasage(etudeId);
  const ecartAvecLeCrm = etat === "en_attente";
  return (
    <Issue
      titre={
        ecartAvecLeCrm ? "Corriger HubSpot, puis revérifier" : "Revérifier le résultat conservé"
      }
      description={
        ecartAvecLeCrm
          ? "Une fois la transaction corrigée comme l'indique chaque écart, le résultat conservé est recontrôlé tel quel."
          : "Ce qui manque vient du document : pour le lever, complétez par un contexte."
      }
      erreur={reverification.error}
    >
      <Button
        variante={principale ? "primaire" : "secondaire"}
        taille="sm"
        occupe={reverification.isPending}
        onClick={() => reverification.mutate()}
      >
        Revérifier la cohérence
      </Button>
    </Issue>
  );
}

function Completer({ etudeId, principale }: { etudeId: string; principale: boolean }) {
  const complement = useCompleterPhasage(etudeId);
  const [texte, setTexte] = useState("");
  const contexte = texte.trim();

  return (
    <Issue
      titre="Compléter par un contexte"
      description="Ce que le document ne dit pas, mais que vous savez : les semaines d'une phase, ses JEH, un livrable. L'analyse est relancée avec ce contexte."
      erreur={complement.error}
    >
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
              placeholder="La phase 2 couvre les semaines 3 à 6 et compte 8 JEH."
              onChange={(e) => setTexte(e.target.value)}
            />
          )}
        </Field>
        <Button
          variante={principale ? "primaire" : "secondaire"}
          taille="sm"
          disabled={contexte === ""}
          occupe={complement.isPending}
          onClick={() => complement.mutate(contexte, { onSuccess: () => setTexte("") })}
        >
          Relancer avec ce contexte
        </Button>
      </div>
    </Issue>
  );
}

function ReprendreDeZero({ etudeId }: { etudeId: string }) {
  return (
    <Issue
      titre="Reprendre de zéro avec un autre document"
      description="Le phasage lui-même était à corriger : l'analyse en cours est abandonnée, et une nouvelle commence sur le document déposé."
    >
      <FormulaireDepot etudeId={etudeId} reprise libelleBouton="Abandonner et repartir de ce PDF" />
    </Issue>
  );
}

/** Une issue : ce qu'elle suppose, ce qu'elle fait, et son contrôle. */
function Issue({
  titre,
  description,
  erreur,
  children,
}: {
  titre: string;
  description: string;
  erreur?: unknown;
  children: React.ReactNode;
}) {
  return (
    <div className="grid gap-3 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
      <div className="min-w-0">
        <h3 className="text-sm font-semibold text-ink">{titre}</h3>
        <p className="mt-1 max-w-prose text-xs text-muted">{description}</p>
      </div>
      <div className="min-w-0 space-y-2">
        {children}
        {erreur ? <ErrorState erreur={erreur} compact /> : null}
      </div>
    </div>
  );
}
