import type { ReactNode } from "react";
import { Button, ErrorBanner, SectionCard } from "@etic-insa/ui";
import { useReverifierPhasage } from "../../hooks/usePhasage";
import type { ParcoursAnalyse } from "../../lib/phasage";
import type { AnalysePhasage, EtatAnalyse, NatureSource } from "../../types/api";
import { FormulaireContexte } from "./FormulaireContexte";
import { FormulaireDepot } from "./FormulaireDepot";
import { FormulaireRepartition } from "./FormulaireRepartition";

/* -- Les issues de l'attente (PHA-05) -------------------------------------- */

/**
 * Les issues, présentées comme des CHOIX : chacune porte ce qu'elle suppose d'avoir fait
 * avant, ce qu'elle coûte et ce qu'elle préserve. Alignées en boutons, elles se vaudraient —
 * or la dernière jette le travail fait et les autres le gardent, et seul le complément appelle
 * le fournisseur d'IA. Le serveur désigne celle qui lève l'attente : seul son bouton est
 * l'action principale.
 *
 * La répartition des JEH ne s'offre que si la transaction a plusieurs intervenants
 * (`analyse.repartition` non nul) : avec un seul, il fait tout.
 */
export function IssuesAttente({
  etudeId,
  analyse,
  natures,
  parcours,
}: {
  etudeId: string;
  analyse: AnalysePhasage;
  /** Les natures que l'étude admet, et son parcours : ceux du dépôt d'une reprise de zéro. */
  natures: readonly NatureSource[];
  parcours: ParcoursAnalyse;
}) {
  const principale = analyse.issues[0];
  return (
    <SectionCard titre="Sortir de l'attente">
      <ol className="flex flex-col divide-y">
        {analyse.repartition && (
          <li className="pb-4">
            <Issue
              titre="Répartir les JEH"
              description="La transaction compte plusieurs intervenants&nbsp;: indiquez les JEH de chacun sur chaque phase."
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
        <li className="py-4 first:pt-0">
          <Reverifier
            etudeId={etudeId}
            etat={analyse.etat}
            principale={principale === "reverifier"}
          />
        </li>
        <li className="py-4">
          <Issue
            titre="Compléter le contexte"
            description="Ce que le document ne dit pas, mais que vous savez&nbsp;: les semaines d'une phase, ses JEH, un livrable. Le contexte de l'étude, commun à tous, est remplacé par ce texte, et l'analyse relancée avec lui."
          >
            <FormulaireContexte
              etudeId={etudeId}
              contexteEtude={analyse.contexte}
              principale={principale === "completer"}
              exemple="La phase 2 couvre les semaines 3 à 6 et compte 8 JEH."
            />
          </Issue>
        </li>
        <li className="pt-4">
          <Issue
            titre="Reprendre de zéro avec un autre document"
            description="Le document lui-même était à corriger&nbsp;: l'analyse en cours est abandonnée, et une nouvelle commence sur le document déposé."
          >
            <FormulaireDepot
              etudeId={etudeId}
              contexte={analyse.contexte}
              natures={natures}
              parcours={parcours}
              reprise
              principale={false}
              libelleBouton="Abandonner et repartir de ce document"
            />
          </Issue>
        </li>
      </ol>
    </SectionCard>
  );
}

/**
 * La revérification recontrôle le RÉSULTAT CONSERVÉ, sans rien redemander à l'IA. Ce qu'elle
 * peut lever dépend donc de l'état :
 *
 *   • `en_attente`, c'est l'issue attendue — l'écart vient de la transaction, corrigée dans
 *     HubSpot, et le recontrôle en prend acte ;
 *   • `incomplete`, ce qui manque vient du DOCUMENT : la recontrôler ne peut rien y ajouter.
 *     L'intitulé ne doit pas faire croire le contraire — c'est le complément qui lève un
 *     manque.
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
          : "Ce qui manque vient du document\xa0: pour le lever, complétez le contexte."
      }
      erreur={reverification.error}
    >
      <Button
        variant={principale ? "default" : "outline"}
        enCours={reverification.isPending}
        onClick={() => reverification.mutate()}
      >
        Revérifier la cohérence
      </Button>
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
  children: ReactNode;
}) {
  return (
    <div className="grid gap-3 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
      <div className="min-w-0">
        <h3 className="text-sm font-medium">{titre}</h3>
        <p className="mt-1 max-w-prose text-sm text-muted-foreground">{description}</p>
      </div>
      <div className="flex min-w-0 flex-col items-start gap-2 [&>*]:w-full">
        {children}
        {erreur ? <ErrorBanner erreur={erreur} /> : null}
      </div>
    </div>
  );
}
