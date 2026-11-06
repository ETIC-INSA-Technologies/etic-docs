import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ErreurApi } from "@etic-insa/auth";
import {
  Checkbox,
  ConfirmDialog,
  Field,
  FieldContent,
  FieldDescription,
  FieldLabel,
} from "@etic-insa/ui";
import { useSupprimerEtude } from "../../hooks/useEtudes";
import { confirmationRequise } from "../../lib/erreurs";
import { ETAT_ETUDE_SUPPRIMEE, nomEtude } from "../../lib/etudes";
import type { Etude } from "../../types/api";

/**
 * Nombre de documents d'un refus qui n'attend qu'une confirmation, `null` pour tout autre
 * échec. Un conflit (convention cadre qui encadre encore des BC) est un refus ferme : il ne
 * s'offre jamais en « supprimer quand même ».
 */
function documentsAConfirmer(erreur: unknown): number | null {
  if (!(erreur instanceof ErreurApi) || !confirmationRequise(erreur, "query.confirmation")) {
    return null;
  }
  const documents = erreur.details?.["documents"];
  return typeof documents === "number" ? documents : null;
}

/**
 * Suppression de l'étude d'ETIC Docs, en deux temps comme dans ETIC Members : une première
 * demande, puis, si l'étude référence des documents, la question reformulée avec leur
 * nombre et « Supprimer quand même ». L'administrateur choisit si le dossier Drive de
 * l'étude part à la corbeille avec elle. Ouverte depuis « Plus d'actions » de la fiche.
 */
export function SuppressionEtude({
  etude,
  ouvert,
  onOuvertChange,
}: {
  etude: Etude;
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
}) {
  const suppression = useSupprimerEtude(String(etude.id));
  const naviguer = useNavigate();
  const [documents, setDocuments] = useState<number | null>(null);
  // Décochée par défaut : jeter des fichiers est un choix explicite, jamais une valeur reçue.
  const [corbeilleDrive, setCorbeilleDrive] = useState(false);

  function changerOuverture(valeur: boolean) {
    if (!valeur) {
      // Refermée : la prochaine ouverture repart de la première question.
      setDocuments(null);
      setCorbeilleDrive(false);
    }
    onOuvertChange(valeur);
  }

  async function confirmer() {
    try {
      await suppression.mutateAsync({ confirmation: documents !== null, corbeilleDrive });
    } catch (erreur) {
      const nombre = documentsAConfirmer(erreur);
      // Un refus ferme s'affiche dans la boîte ; la confirmation demandée change la question.
      if (documents !== null || nombre === null) throw erreur;
      setDocuments(nombre);
      return false;
    }
    naviguer("/etudes", { replace: true, state: ETAT_ETUDE_SUPPRIMEE });
  }

  return (
    <ConfirmDialog
      ouvert={ouvert}
      onOuvertChange={changerOuverture}
      titre="Supprimer l'étude"
      taille="md"
      description={
        documents !== null ? (
          <>
            L'étude {nomEtude(etude)} référence{" "}
            {documents === 1 ? "1 document" : `${documents} documents`}.{" "}
            {corbeilleDrive
              ? "Leurs fichiers partiront à la corbeille du Drive avec le dossier de l'étude."
              : "Leurs fichiers restent sur le Drive, mais ETIC Docs ne les suivra plus."}
          </>
        ) : (
          <>
            Supprimer l'étude {nomEtude(etude)} d'ETIC Docs ? Cette action est définitive et
            journalisée.
          </>
        )
      }
      libelleConfirmer={documents !== null ? "Supprimer quand même" : "Supprimer"}
      onConfirmer={confirmer}
    >
      <div className="flex flex-col gap-4 text-sm">
        <p className="text-muted-foreground">
          Son JSON, ses analyses de phasage et ses incohérences sont supprimés. La transaction
          HubSpot n'est pas modifiée : l'étude pourra être recréée depuis sa carte.
        </p>
        <Field orientation="horizontal">
          <Checkbox
            id="suppression-corbeille-drive"
            checked={corbeilleDrive}
            disabled={suppression.isPending}
            onCheckedChange={(coche) => setCorbeilleDrive(coche === true)}
            aria-describedby="suppression-corbeille-drive-aide"
          />
          <FieldContent>
            <FieldLabel htmlFor="suppression-corbeille-drive">
              Mettre aussi à la corbeille le dossier Drive de l'étude et tous ses fichiers
            </FieldLabel>
            <FieldDescription id="suppression-corbeille-drive-aide">
              Récupérable depuis la corbeille du Drive pendant 30 jours.
            </FieldDescription>
          </FieldContent>
        </Field>
      </div>
    </ConfirmDialog>
  );
}
