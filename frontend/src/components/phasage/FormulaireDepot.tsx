import { useState } from "react";
import { ConfirmDialog, ErrorBanner, TooltipButton } from "@etic-insa/ui";
import { useFichierPhasage } from "../../hooks/useFichierPhasage";
import { useDeposerPhasage } from "../../hooks/usePhasage";
import type { ParcoursAnalyse } from "../../lib/phasage";
import type { NatureSource } from "../../types/api";
import { ChampsDepot } from "./ChampsDepot";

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

  function corpsDepot(fichier: File) {
    return pdf.formulaire(fichier, { etude_id: etudeId, ...(reprise ? { reprise: "true" } : {}) });
  }

  function deposer(fichier: File) {
    depot.mutate(corpsDepot(fichier), { onSuccess: pdf.vider });
  }

  const fige = depot.isPending || aConfirmer !== null;

  return (
    <div className="flex flex-col gap-4">
      <ChampsDepot
        pdf={pdf}
        natures={natures}
        exemple={parcours.exempleContexte}
        desactive={fige}
        erreurFichier={pdf.refus ?? undefined}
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
            if (aConfirmer) await depot.mutateAsync(corpsDepot(aConfirmer));
            pdf.vider();
          }}
        />
      )}
    </div>
  );
}
