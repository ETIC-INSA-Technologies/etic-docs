import { Button, FormDialog, FormField, Input, NO_AUTOFILL } from "@etic-insa/ui";
import { useState } from "react";
import { useRenommerDocument } from "../../hooks/useDocuments";
import { refusChamp } from "../../lib/erreurs";
import type { Document } from "../../types/api";
import { RecapDocument } from "./RecapDocument";

/**
 * Renommer un document : le serveur renomme son fichier sur le Drive, et son PDF exporté, puis
 * le document. Un fichier renommé directement sur le Drive ne change pas le nom affiché ici.
 *
 * « Nom standard » remplit le champ du nom que donnerait ETIC Docs (`nom_standard`, calculé par
 * le serveur), absent pour l'autre document, qui n'en a pas. L'extension d'un fichier importé
 * est ajoutée par le serveur si elle manque.
 */
export function DialogueRenommage({
  document,
  ouvert,
  onOuvertChange,
  onReussite,
}: {
  document: Document;
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
  onReussite: (message: string) => void;
}) {
  const [nom, setNom] = useState(document.nom_fichier);
  const renommage = useRenommerDocument();
  const refus = refusChamp(renommage.error, "nom");
  const modifie = nom.trim() !== document.nom_fichier;

  async function envoyer() {
    try {
      const renomme = await renommage.mutateAsync({ id: document.id, nom: nom.trim() });
      // Même nom une fois assaini : il est (re)porté sur le fichier du Drive, renommé à la main.
      onReussite(
        renomme.nom_fichier === document.nom_fichier
          ? `« ${renomme.nom_fichier} » porte ce nom, sur le Drive comme ici.`
          : `« ${document.nom_fichier} » est renommé « ${renomme.nom_fichier} ».`,
      );
    } catch (erreur) {
      // Le refus du serveur sur le champ s'affiche sous le champ, pas en tête.
      if (refusChamp(erreur, "nom") !== null) return false;
      throw erreur;
    }
  }

  return (
    <FormDialog
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      modifie={modifie}
      titre="Renommer le document"
      libelleEnvoyer="Renommer"
      // Le nom actuel s'envoie aussi : il remplace sur le Drive un nom changé à la main.
      verrouEnvoi={nom.trim() === "" ? "Saisissez un nom." : undefined}
      onEnvoyer={envoyer}
    >
      <RecapDocument document={document} />
      <FormField libelle="Nom" description="Le fichier est renommé sur le Drive." erreur={refus}>
        <Input
          value={nom}
          maxLength={255}
          {...NO_AUTOFILL}
          onChange={(e) => setNom(e.target.value)}
        />
      </FormField>
      {/* L'autre document n'a pas de nom standard : son nom est celui qu'on lui a donné. */}
      {document.nom_standard != null && (
        <div>
          <Button
            type="button"
            variant="outline"
            disabled={nom === document.nom_standard}
            onClick={() => setNom(document.nom_standard ?? nom)}
          >
            Nom standard
          </Button>
        </div>
      )}
    </FormDialog>
  );
}
