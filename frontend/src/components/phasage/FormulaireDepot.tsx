import { useState } from "react";
import {
  ConfirmDialog,
  ErrorBanner,
  FileDropZone,
  FormField,
  SelectedFile,
  TooltipButton,
} from "@etic-insa/ui";
import { ACCEPTER_PHASAGE, TAILLE_MAX_PHASAGE_OCTETS } from "../../api/phasage";
import { useFichierPhasage } from "../../hooks/useFichierPhasage";
import { useDeposerPhasage } from "../../hooks/usePhasage";
import type { ParcoursAnalyse } from "../../lib/phasage";
import type { NatureSource } from "../../types/api";
import { ChampContexte } from "./ChampContexte";
import { ChampNature } from "./ChampNature";

/**
 * Dépôt d'un PDF — sa nature (phasage, PC, CE ou BC ; la CC seule sur une étude CC)
 * obligatoire, sans valeur présélectionnée —, avec ou sans reprise de zéro, et le contexte de l'étude — pré-rempli, commun à tous — que
 * la première analyse reçoit avec le document (PHA-01). Ce qui est envoyé le remplace ; un
 * champ vidé l'efface.
 *
 * Les contrôles de forme sont faits AVANT l'envoi — un fichier qui n'est pas un PDF ou qui
 * dépasse la taille admise ne part pas. Une reprise de zéro abandonne l'analyse ouverte : elle
 * se confirme d'abord, comme l'abandon.
 */
export function FormulaireDepot({
  etudeId,
  contexte,
  reprise = false,
  natures,
  parcours,
  libelleBouton,
  principale = true,
}: {
  etudeId: string;
  /** Le contexte de l'étude, qui pré-remplit le champ ; `null` sans contexte. */
  contexte: string | null;
  reprise?: boolean;
  /** Les natures que l'étude admet, servies avec son état : seules proposées. */
  natures: readonly NatureSource[];
  parcours: ParcoursAnalyse;
  libelleBouton: string;
  /** L'action principale de l'écran (bouton orange) ; sinon un bouton secondaire. */
  principale?: boolean;
}) {
  const depot = useDeposerPhasage(etudeId);
  const pdf = useFichierPhasage(contexte ?? "");
  // Une reprise de zéro abandonne l'analyse ouverte : le PDF contrôlé attend sa confirmation.
  // Figés pendant la question : le dépôt confirmé est bien celui qu'elle annonce.
  const [aConfirmer, setAConfirmer] = useState<File | null>(null);

  async function lancer() {
    const fichier = await pdf.controler();
    if (!fichier) return;
    if (reprise) setAConfirmer(fichier);
    else deposer(fichier);
  }

  function formulaire(fichier: File) {
    const corps = new FormData();
    corps.append("fichier", fichier);
    corps.append("etude_id", etudeId);
    pdf.joindreNature(corps);
    if (reprise) corps.append("reprise", "true");
    pdf.joindreContexte(corps);
    return corps;
  }

  function deposer(fichier: File) {
    depot.mutate(formulaire(fichier), { onSuccess: pdf.vider });
  }

  const fige = depot.isPending || aConfirmer !== null;

  return (
    <div className="flex flex-col gap-4">
      <ChampNature
        valeur={pdf.nature}
        onChange={pdf.setNature}
        desactive={fige}
        admises={natures}
      />
      <FormField
        // Format et taille : la zone de dépôt les dit déjà (R16).
        libelle="Document"
        erreur={pdf.refus ?? undefined}
      >
        {pdf.fichier ? (
          <SelectedFile fichier={pdf.fichier} desactive={fige} onChanger={() => pdf.choisir(null)} />
        ) : (
          <FileDropZone
            accepter={ACCEPTER_PHASAGE}
            tailleMax={TAILLE_MAX_PHASAGE_OCTETS}
            disabled={fige}
            onChoisir={(fichiers) => pdf.choisir(fichiers[0] ?? null)}
          />
        )}
      </FormField>
      <ChampContexte
        libelle="Contexte de l'étude (facultatif)"
        valeur={pdf.contexte}
        onChange={pdf.setContexte}
        exemple={parcours.exempleContexte}
        desactive={fige}
      />
      {depot.error && !reprise ? <ErrorBanner erreur={depot.error} /> : null}
      <div>
        <TooltipButton
          variant={principale ? "default" : "outline"}
          disabled={!pdf.pret}
          verrou={pdf.pret ? undefined : "Choisissez la nature et le PDF du document."}
          enCours={depot.isPending || pdf.enControle}
          onClick={() => void lancer()}
        >
          {libelleBouton}
        </TooltipButton>
      </div>

      {reprise && (
        <ConfirmDialog
          ouvert={aConfirmer !== null}
          onOuvertChange={(ouvert) => {
            if (!ouvert) setAConfirmer(null);
          }}
          titre="Abandonner l'analyse ouverte"
          description="L'analyse ouverte est abandonnée et une nouvelle part sur ce document. Rien ne sera écrit dans le JSON d'étude."
          libelleConfirmer="Abandonner et repartir"
          onConfirmer={async () => {
            if (aConfirmer) await depot.mutateAsync(formulaire(aConfirmer));
            pdf.vider();
          }}
        />
      )}
    </div>
  );
}
