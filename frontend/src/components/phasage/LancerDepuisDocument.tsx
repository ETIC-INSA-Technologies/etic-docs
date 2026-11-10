import { useState } from "react";
import {
  ConfirmDialog,
  ErrorBanner,
  ExternalLink,
  SectionCard,
  TooltipButton,
  formaterDateHeure,
} from "@etic-insa/ui";
import { useFichierPhasage } from "../../hooks/useFichierPhasage";
import { useLancerDepuisDocument } from "../../hooks/usePhasage";
import type { ParcoursAnalyse } from "../../lib/phasage";
import type { DocumentAnalysable } from "../../types/api";
import { ChampContexte } from "./ChampContexte";

/**
 * PHA-08 — lancer l'analyse d'un document DE l'étude (proposition commerciale, convention
 * d'étude, bon de commande ou convention cadre déjà référencé), sans rien déposer : le serveur
 * le lit, l'exporte
 * en PDF pour la seule analyse, et ne le modifie jamais. Rend `null` quand l'étude n'en a aucun.
 *
 * Le contexte de l'étude se pré-remplit : l'envoyer le remplace, et l'omettre l'effacerait
 * (comme au dépôt). `reprise` : une analyse est ouverte, que le lancement abandonne — ce qui se
 * confirme d'abord.
 */
export function LancerDepuisDocument({
  etudeId,
  documents,
  contexte,
  reprise,
  parcours,
}: {
  etudeId: string;
  documents: readonly DocumentAnalysable[];
  contexte: string | null;
  reprise: boolean;
  parcours: ParcoursAnalyse;
}) {
  const lancement = useLancerDepuisDocument(etudeId);
  // Seul le contexte de ce hook sert ici : pas de fichier, la source est un document de l'étude.
  const saisie = useFichierPhasage(contexte ?? "");
  const [aConfirmer, setAConfirmer] = useState<DocumentAnalysable | null>(null);

  if (documents.length === 0) return null;

  function corps(documentId: number) {
    const texte = saisie.contexte.trim();
    return { document_id: documentId, ...(texte === "" ? {} : { contexte: texte }), reprise };
  }

  return (
    <SectionCard titre="Analyser un document de l'étude">
      <div className="flex flex-col gap-4">
        <ChampContexte
          libelle="Contexte de l'étude (facultatif)"
          valeur={saisie.contexte}
          onChange={saisie.setContexte}
          exemple={parcours.exempleContexte}
          desactive={lancement.isPending}
        />
        <ul className="divide-y rounded-lg border">
          {documents.map((document) => (
            <li
              key={document.id}
              className="flex flex-wrap items-center justify-between gap-2 px-3 py-2"
            >
              <div className="min-w-0 text-sm">
                <ExternalLink href={document.lien_drive}>{document.nom_fichier}</ExternalLink>
                <p className="text-xs text-muted-foreground">
                  {document.nature_libelle} · {document.statut_libelle} ·{" "}
                  {formaterDateHeure(document.created_at)}
                </p>
              </div>
              <TooltipButton
                variant="outline"
                size="sm"
                disabled={lancement.isPending}
                aria-label={`Analyser ${document.nom_fichier}`}
                enCours={lancement.isPending && lancement.variables?.document_id === document.id}
                onClick={() =>
                  reprise ? setAConfirmer(document) : lancement.mutate(corps(document.id))
                }
              >
                Analyser
              </TooltipButton>
            </li>
          ))}
        </ul>
        {lancement.error && aConfirmer === null ? <ErrorBanner erreur={lancement.error} /> : null}
      </div>

      <ConfirmDialog
        ouvert={aConfirmer !== null}
        onOuvertChange={(ouvert) => {
          if (!ouvert) setAConfirmer(null);
        }}
        titre="Remplacer l'analyse ouverte"
        description={`Une analyse est ouverte\xa0: analyser ${aConfirmer?.nom_fichier ?? "ce document"} la remplace, sans rien écrire dans le JSON d'étude. Le document n'est pas modifié.`}
        libelleConfirmer="Remplacer l'analyse"
        onConfirmer={() =>
          aConfirmer ? lancement.mutateAsync(corps(aConfirmer.id)).then(() => undefined) : undefined
        }
      />
    </SectionCard>
  );
}
