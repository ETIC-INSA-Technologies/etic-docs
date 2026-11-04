import { useRef, useState } from "react";
import { ACCEPT_PHASAGE, TAILLE_MAX_PHASAGE_LIBELLE } from "../../api/phasage";
import { useFichierPhasage } from "../../hooks/useFichierPhasage";
import { useDeposerPhasage } from "../../hooks/usePhasage";
import { EXEMPLE_CONTEXTE_DEPOT } from "../../lib/phasage";
import { Button } from "../Button";
import { ChampFichier } from "../ChampFichier";
import { ErrorState } from "../ErrorState";
import { ChampContexte } from "./ChampContexte";
import { ChampNature } from "./ChampNature";
import { ConfirmationEnLigne } from "./ConfirmationEnLigne";

/**
 * Dépôt d'un PDF — sa nature (phasage, PC, CE ou BC) obligatoire, sans valeur présélectionnée —, avec ou sans reprise de zéro, et le contexte de l'étude — pré-rempli, commun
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
  // Une reprise de zéro abandonne l'analyse ouverte : le PDF contrôlé attend sa confirmation.
  // Figés pendant la question : le dépôt confirmé est bien celui qu'elle annonce.
  const [aConfirmer, setAConfirmer] = useState<File | null>(null);
  // Un fichier choisi pendant le contrôle du précédent rend ce contrôle caduc.
  const choix = useRef(0);

  async function lancer() {
    const choixControle = choix.current;
    const fichier = await pdf.controler();
    if (!fichier || choixControle !== choix.current) return;
    if (reprise) setAConfirmer(fichier);
    else deposer(fichier);
  }

  function deposer(fichier: File) {
    const formulaire = new FormData();
    formulaire.append("fichier", fichier);
    formulaire.append("etude_id", etudeId);
    pdf.joindreNature(formulaire);
    if (reprise) formulaire.append("reprise", "true");
    pdf.joindreContexte(formulaire);
    depot.mutate(formulaire, { onSuccess: pdf.vider, onSettled: () => setAConfirmer(null) });
  }

  function choisir(fichier: File | null) {
    choix.current += 1;
    pdf.choisir(fichier);
  }
  const fige = depot.isPending || aConfirmer !== null;

  return (
    <div className="space-y-2">
      <ChampNature valeur={pdf.nature} onChange={pdf.setNature} desactive={fige} />
      <ChampFichier
        libelle="Document"
        indice={`Un fichier PDF, de ${TAILLE_MAX_PHASAGE_LIBELLE} au plus.`}
        accept={ACCEPT_PHASAGE}
        desactive={fige}
        onChoisir={choisir}
      />
      <ChampContexte
        libelle="Contexte de l'étude (facultatif)"
        valeur={pdf.contexte}
        onChange={pdf.setContexte}
        exemple={EXEMPLE_CONTEXTE_DEPOT}
        desactive={fige}
      />

      {pdf.refus && (
        <p role="alert" className="text-sm text-danger">
          {pdf.refus}
        </p>
      )}
      {depot.error ? <ErrorState erreur={depot.error} compact /> : null}

      {aConfirmer ? (
        <ConfirmationEnLigne
          libelleConfirmer="Oui, abandonner"
          occupe={depot.isPending}
          onConfirmer={() => deposer(aConfirmer)}
          onRevenir={() => setAConfirmer(null)}
        >
          Abandonner l'analyse ouverte et en lancer une nouvelle sur ce document ? Rien ne sera écrit
          dans le JSON d'étude.
        </ConfirmationEnLigne>
      ) : (
        <Button
          variante="primaire"
          taille="sm"
          disabled={!pdf.pret}
          occupe={depot.isPending}
          onClick={() => void lancer()}
        >
          {libelleBouton}
        </Button>
      )}
    </div>
  );
}
