import { useState } from "react";
import { useRattacherLivrable } from "../../hooks/useDocuments";
import { useEtudeJson } from "../../hooks/useEtudes";
import { refusChamp } from "../../lib/erreurs";
import {
  libelleLivrableDesigne,
  libelleOptionLivrable,
  livrablesDuJson,
} from "../../lib/livrables";
import type { Document } from "../../types/api";
import { Button } from "../Button";
import { ErrorState } from "../ErrorState";
import { Field, Select } from "../Field";
import { Modal } from "../Modal";

/**
 * MET-20 — rattacher un document de livrable (le PVFR) à un autre livrable de son étude.
 *
 * Sert surtout au document dont le livrable a quitté le JSON d'étude : rattaché, son
 * signalement se lève et il redevient régénérable. Les livrables proposés sont ceux du JSON,
 * par leur numéro et leur nom ; le serveur revérifie le choix.
 */
export function ModaleLivrable({
  document,
  onFermer,
}: {
  document: Document;
  onFermer: () => void;
}) {
  const [livrableId, setLivrableId] = useState("");
  const json = useEtudeJson(String(document.etude_id));
  const rattachement = useRattacherLivrable();
  const actuel = document.livrable;
  const possibles = livrablesDuJson(json.data?.payload).filter(
    (livrable) => livrable.id !== actuel?.id,
  );
  const choisi = possibles.some((livrable) => livrable.id === livrableId);
  const refus = refusChamp(rattachement.error, "livrable_id");

  function indice(): string | undefined {
    if (json.isError) return "Les livrables de l'étude n'ont pas pu être lus.";
    if (json.isSuccess && possibles.length === 0) {
      return "L'étude n'a aucun autre livrable : ils viennent de l'analyse d'un document.";
    }
    return actuel ? `Aujourd'hui : ${libelleLivrableDesigne(actuel)}.` : undefined;
  }

  return (
    <Modal
      titre="Rattacher à un autre livrable"
      description={document.nom_fichier}
      onFermer={onFermer}
      actions={
        <>
          <Button variante="secondaire" onClick={onFermer}>
            Annuler
          </Button>
          <Button
            variante="primaire"
            disabled={!choisi || rattachement.isPending}
            onClick={() =>
              rattachement.mutate({ id: document.id, livrableId }, { onSuccess: onFermer })
            }
          >
            {rattachement.isPending ? "Rattachement…" : "Rattacher"}
          </Button>
        </>
      }
    >
      <div className="grid gap-3">
        <Field libelle="Livrable" indice={indice()} erreur={refus}>
          {(id) => (
            <Select
              id={id}
              value={choisi ? livrableId : ""}
              aria-invalid={refus !== null || undefined}
              onChange={(e) => setLivrableId(e.target.value)}
            >
              <option value="">Choisir un livrable…</option>
              {possibles.map((livrable) => (
                <option key={livrable.id} value={livrable.id}>
                  {libelleOptionLivrable(livrable)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {rattachement.error && refus === null && (
          <ErrorState erreur={rattachement.error} compact />
        )}
      </div>
    </Modal>
  );
}
