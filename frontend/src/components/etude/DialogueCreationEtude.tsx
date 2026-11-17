import { ErrorBanner, FormDialog, FormField, Input, NO_AUTOFILL } from "@etic-insa/ui";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useCreerEtude } from "../../hooks/useEtudes";
import { titreCorrectionHubspot } from "../../lib/erreurs";
import { adresseEtude } from "../../lib/etudes";

/**
 * Création d'une étude (§5.1.1) : seul l'identifiant de la transaction HubSpot est demandé ;
 * nom, type de contrat et numéro d'étude sont lus dans HubSpot par le serveur. Pour un bon de
 * commande, la convention cadre est retrouvée, ou créée, dans la même opération. Réussie, elle
 * ouvre la fiche de l'étude.
 *
 * Le refus s'affiche ici plutôt que par `FormDialog` : un refus à corriger dans HubSpot porte
 * son propre titre (« Identifiant d'étude déjà attribué »), pas celui d'une panne.
 */
export function DialogueCreationEtude({
  ouvert,
  onOuvertChange,
}: {
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
}) {
  const [dealId, setDealId] = useState("");
  const identifiant = dealId.trim();
  const creation = useCreerEtude();
  const naviguer = useNavigate();

  async function creer() {
    try {
      const etude = await creation.mutateAsync(identifiant);
      void naviguer(adresseEtude(etude.id));
    } catch {
      // Le refus reste dans `creation.error`, affiché ci-dessous ; le dialogue reste ouvert.
      return false;
    }
  }

  return (
    <FormDialog
      titre="Créer une étude"
      taille="sm"
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      modifie={identifiant !== ""}
      libelleEnvoyer="Créer l'étude"
      envoiDesactive={identifiant === ""}
      onEnvoyer={creer}
    >
      {creation.error && (
        <ErrorBanner erreur={creation.error} titre={titreCorrectionHubspot(creation.error)} />
      )}
      <FormField
        libelle="Identifiant de la transaction HubSpot"
        obligatoire
        description="Le nombre à la fin de l'adresse de la fiche transaction (…/record/0-3/123456)."
      >
        <Input
          value={dealId}
          inputMode="numeric"
          spellCheck={false}
          {...NO_AUTOFILL}
          onChange={(e) => setDealId(e.target.value)}
        />
      </FormField>
    </FormDialog>
  );
}
