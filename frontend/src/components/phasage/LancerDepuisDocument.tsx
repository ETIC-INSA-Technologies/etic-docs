import { useState } from "react";
import { useFichierPhasage } from "../../hooks/useFichierPhasage";
import { useLancerDepuisDocument } from "../../hooks/usePhasage";
import { formaterDateHeure } from "../../lib/format";
import { EXEMPLE_CONTEXTE_DEPOT } from "../../lib/phasage";
import type { DocumentAnalysable } from "../../types/api";
import { Button } from "../Button";
import { Card, CardBody, CardHeader } from "../Card";
import { ErrorState } from "../ErrorState";
import { LienExterne } from "../LienExterne";
import { ChampContexte } from "./ChampContexte";

/**
 * PHA-08 — lancer l'analyse d'un document DE l'étude (proposition commerciale, convention
 * d'étude ou bon de commande déjà référencé), sans rien déposer : le serveur le lit, l'exporte
 * en PDF pour la seule analyse, et ne le modifie jamais. Rend `null` quand l'étude n'en a aucun.
 *
 * Le contexte de l'étude se pré-remplit : l'envoyer le remplace, et l'omettre l'effacerait
 * (comme au dépôt). `reprise` : une analyse est ouverte, que le lancement abandonne — ce qui se
 * confirme d'abord, sur la ligne choisie.
 */
export function LancerDepuisDocument({
  etudeId,
  documents,
  contexte,
  reprise,
}: {
  etudeId: string;
  documents: readonly DocumentAnalysable[];
  contexte: string | null;
  reprise: boolean;
}) {
  const lancement = useLancerDepuisDocument(etudeId);
  // Seul le contexte de ce hook sert ici : pas de fichier, la source est un document de l'étude.
  const saisie = useFichierPhasage(contexte ?? "");
  const [aConfirmer, setAConfirmer] = useState<number | null>(null);

  if (documents.length === 0) return null;

  function lancer(documentId: number) {
    const texte = saisie.contexte.trim();
    lancement.mutate(
      {
        document_id: documentId,
        ...(texte === "" ? {} : { contexte: texte }),
        reprise,
      },
      { onSuccess: () => setAConfirmer(null) },
    );
  }

  return (
    <Card>
      <CardHeader titre="Analyser un document de l'étude" />
      <CardBody className="space-y-4">
        <ChampContexte
          libelle="Contexte de l'étude (facultatif)"
          valeur={saisie.contexte}
          onChange={saisie.setContexte}
          exemple={EXEMPLE_CONTEXTE_DEPOT}
          desactive={lancement.isPending}
        />
        <ul className="divide-y divide-line rounded-md border border-line">
          {documents.map((document) => (
            <li key={document.id} className="px-3 py-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0 text-sm">
                  <LienExterne href={document.lien_drive} className="font-medium">
                    {document.nom_fichier}
                  </LienExterne>
                  <p className="text-xs text-muted">
                    {document.nature_libelle} · {document.statut_libelle} ·{" "}
                    {formaterDateHeure(document.created_at)}
                  </p>
                </div>
                {aConfirmer !== document.id && (
                  <Button
                    taille="sm"
                    variante={reprise ? "secondaire" : "primaire"}
                    disabled={lancement.isPending}
                    aria-label={`Analyser ${document.nom_fichier}`}
                    onClick={() => (reprise ? setAConfirmer(document.id) : lancer(document.id))}
                  >
                    Analyser
                  </Button>
                )}
              </div>
              {aConfirmer === document.id && (
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <p className="max-w-prose text-sm text-ink">
                    Une analyse est ouverte : l'analyser remplace l'analyse en cours, sans rien
                    écrire dans le JSON d'étude. Le document n'est pas modifié.
                  </p>
                  <Button
                    taille="sm"
                    variante="primaire"
                    occupe={lancement.isPending}
                    onClick={() => lancer(document.id)}
                  >
                    Oui, remplacer l'analyse
                  </Button>
                  <Button taille="sm" variante="discret" onClick={() => setAConfirmer(null)}>
                    Revenir
                  </Button>
                </div>
              )}
            </li>
          ))}
        </ul>
        {lancement.error ? <ErrorState erreur={lancement.error} compact /> : null}
      </CardBody>
    </Card>
  );
}
