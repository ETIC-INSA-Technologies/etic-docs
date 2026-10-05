import { ACCEPT_PHASAGE, TAILLE_MAX_PHASAGE_LIBELLE } from "../../api/phasage";
import { useFichierPhasage } from "../../hooks/useFichierPhasage";
import { useDeposerPhasage } from "../../hooks/usePhasage";
import { Button } from "../Button";
import { ChampFichier } from "../ChampFichier";
import { ErrorState } from "../ErrorState";

/**
 * Dépôt d'un PDF, avec ou sans reprise de zéro.
 *
 * Les contrôles de forme sont faits AVANT l'envoi — un fichier qui n'est pas un
 * PDF ou qui dépasse la taille admise ne part pas. Ici, aucun lien n'est en jeu ;
 * c'est l'aller-retour, et le temps de l'utilisateur, qui sont épargnés.
 */
export function FormulaireDepot({
  etudeId,
  reprise = false,
  libelleBouton,
}: {
  etudeId: string;
  reprise?: boolean;
  libelleBouton: string;
}) {
  const depot = useDeposerPhasage(etudeId);
  const pdf = useFichierPhasage();

  async function envoyer() {
    const fichier = await pdf.controler();
    if (!fichier) return;
    const formulaire = new FormData();
    formulaire.append("fichier", fichier);
    formulaire.append("etude_id", etudeId);
    if (reprise) formulaire.append("reprise", "true");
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
