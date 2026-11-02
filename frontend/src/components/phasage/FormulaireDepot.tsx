import { ACCEPT_PHASAGE, TAILLE_MAX_PHASAGE_LIBELLE } from "../../api/phasage";
import { useFichierPhasage } from "../../hooks/useFichierPhasage";
import { useDeposerPhasage } from "../../hooks/usePhasage";
import { EXEMPLE_CONTEXTE_DEPOT } from "../../lib/phasage";
import { Button } from "../Button";
import { ChampFichier } from "../ChampFichier";
import { ErrorState } from "../ErrorState";
import { ChampContexte } from "./ChampContexte";

/**
 * Dépôt d'un PDF, avec ou sans reprise de zéro, et le contexte de l'étude — pré-rempli, commun
 * à tous — que la première analyse reçoit avec le document (PHA-01). Ce qui est envoyé le
 * remplace ; un champ vidé l'efface.
 *
 * Les contrôles de forme sont faits AVANT l'envoi — un fichier qui n'est pas un
 * PDF ou qui dépasse la taille admise ne part pas. Ici, aucun lien n'est en jeu ;
 * c'est l'aller-retour, et le temps de l'utilisateur, qui sont épargnés.
 */
export function FormulaireDepot({
  etudeId,
  contexte,
  reprise = false,
  libelleBouton,
}: {
  etudeId: string;
  /** Le contexte de l'étude, qui pré-remplit le champ ; `null` sans contexte. */
  contexte: string | null;
  reprise?: boolean;
  libelleBouton: string;
}) {
  const depot = useDeposerPhasage(etudeId);
  const pdf = useFichierPhasage(contexte ?? "");

  async function envoyer() {
    const fichier = await pdf.controler();
    if (!fichier) return;
    const formulaire = new FormData();
    formulaire.append("fichier", fichier);
    formulaire.append("etude_id", etudeId);
    if (reprise) formulaire.append("reprise", "true");
    pdf.joindreContexte(formulaire);
    depot.mutate(formulaire, { onSuccess: pdf.vider });
  }

  return (
    <div className="space-y-2">
      <ChampFichier
        libelle={`Phasage technique (PDF, ${TAILLE_MAX_PHASAGE_LIBELLE} au plus)`}
        accept={ACCEPT_PHASAGE}
        desactive={depot.isPending}
        onChoisir={pdf.choisir}
      />
      <ChampContexte
        libelle="Contexte de l'étude (facultatif)"
        valeur={pdf.contexte}
        onChange={pdf.setContexte}
        exemple={EXEMPLE_CONTEXTE_DEPOT}
        desactive={depot.isPending}
      />

      {pdf.refus && (
        <p role="alert" className="text-sm text-danger">
          {pdf.refus}
        </p>
      )}
      {depot.error ? <ErrorState erreur={depot.error} compact /> : null}

      <Button
        variante="primaire"
        taille="sm"
        disabled={pdf.fichier === null}
        occupe={depot.isPending}
        onClick={() => void envoyer()}
      >
        {libelleBouton}
      </Button>
    </div>
  );
}
