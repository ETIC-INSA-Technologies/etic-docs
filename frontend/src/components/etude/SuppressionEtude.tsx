import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ErreurApi } from "@etic-insa/auth";
import { useSupprimerEtude } from "../../hooks/useEtudes";
import { confirmationRequise } from "../../lib/erreurs";
import { nomEtude } from "../../lib/etudes";
import type { Etude } from "../../types/api";
import { Button } from "../Button";
import { ModaleConfirmation } from "../ModaleConfirmation";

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
 * l'étude part à la corbeille avec elle.
 */
export function SuppressionEtude({ etude }: { etude: Etude }) {
  const [ouverte, setOuverte] = useState(false);

  return (
    <>
      <Button variante="danger" taille="sm" onClick={() => setOuverte(true)}>
        Supprimer
      </Button>
      {ouverte && <ModaleSuppression etude={etude} onFermer={() => setOuverte(false)} />}
    </>
  );
}

function ModaleSuppression({ etude, onFermer }: { etude: Etude; onFermer: () => void }) {
  const suppression = useSupprimerEtude(String(etude.id));
  const naviguer = useNavigate();
  // Gardé hors de la mutation : la relance remet son erreur à zéro, la question ne doit
  // pas revenir à sa première forme pendant qu'elle part.
  const [documents, setDocuments] = useState<number | null>(null);
  // Décochée par défaut : jeter des fichiers est un choix explicite, jamais une valeur reçue.
  const [corbeilleDrive, setCorbeilleDrive] = useState(false);

  function confirmer() {
    suppression.mutate(
      { confirmation: documents !== null, corbeilleDrive },
      {
        onSuccess: () => naviguer("/etudes", { replace: true }),
        onError: (erreur) => setDocuments((courant) => documentsAConfirmer(erreur) ?? courant),
      },
    );
  }

  return (
    <ModaleConfirmation
      titre="Supprimer l'étude"
      message={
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
      details={
        <>
          <p className="text-muted">
            Son JSON, ses analyses de phasage et ses incohérences sont supprimés. La transaction
            HubSpot n'est pas modifiée : l'étude pourra être recréée depuis sa carte.
          </p>
          <label className="flex items-start gap-2 select-none">
            <input
              type="checkbox"
              className="mt-0.5"
              checked={corbeilleDrive}
              disabled={suppression.isPending}
              onChange={(e) => setCorbeilleDrive(e.target.checked)}
            />
            <span>
              Mettre aussi à la corbeille le dossier Drive de l'étude et tous ses fichiers
              <span className="block text-muted">Récupérable depuis la corbeille du Drive pendant 30 jours.</span>
            </span>
          </label>
        </>
      }
      libelleConfirmer={documents !== null ? "Supprimer quand même" : "Supprimer"}
      erreur={documentsAConfirmer(suppression.error) === null ? suppression.error : null}
      occupe={suppression.isPending}
      onConfirmer={confirmer}
      onAnnuler={onFermer}
    />
  );
}
