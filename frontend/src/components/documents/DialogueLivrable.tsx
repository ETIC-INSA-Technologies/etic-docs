import { FormDialog } from "@etic-insa/ui";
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
import { ChampChoix } from "../ChampChoix";
import { RecapDocument } from "./RecapDocument";

/**
 * MET-20 — rattacher un document de livrable (le PVFR) à un autre livrable de son étude.
 *
 * Sert surtout au document dont le livrable a quitté le JSON d'étude : rattaché, son
 * signalement se lève et il redevient régénérable. Les livrables proposés sont ceux du JSON,
 * par leur numéro et leur nom ; le serveur revérifie le choix, et son refus s'affiche sur le
 * champ.
 */
export function DialogueLivrable({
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
  const [livrableId, setLivrableId] = useState("");
  const json = useEtudeJson(ouvert ? String(document.etude_id) : "");
  const rattachement = useRattacherLivrable();
  const actuel = document.livrable;
  const possibles = livrablesDuJson(json.data?.payload).filter(
    (livrable) => livrable.id !== actuel?.id,
  );
  const choisi = possibles.find((livrable) => livrable.id === livrableId);
  const refus = refusChamp(rattachement.error, "livrable_id");

  function description(): string | undefined {
    if (json.isError) return "Les livrables de l'étude n'ont pas pu être lus.";
    if (json.isSuccess && possibles.length === 0) {
      return "L'étude n'a aucun autre livrable\xa0: ils viennent de l'analyse d'un document.";
    }
    return actuel ? `Aujourd'hui\xa0: ${libelleLivrableDesigne(actuel)}.` : undefined;
  }

  async function envoyer() {
    if (!choisi) return false;
    try {
      await rattachement.mutateAsync({ id: document.id, livrableId: choisi.id });
    } catch (erreur) {
      // Le refus du serveur sur le champ s'affiche sous le champ, pas en tête.
      if (refusChamp(erreur, "livrable_id") !== null) return false;
      throw erreur;
    }
    onReussite(
      `« ${document.nom_fichier} » est rattaché au livrable ${libelleOptionLivrable(choisi)}.`,
    );
  }

  return (
    <FormDialog
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      modifie={livrableId !== ""}
      titre="Rattacher à un autre livrable"
      libelleEnvoyer="Rattacher"
      verrouEnvoi={choisi ? undefined : "Choisissez le livrable."}
      onEnvoyer={envoyer}
    >
      <RecapDocument document={document} />
      <ChampChoix
        libelle="Livrable"
        description={description()}
        erreur={refus}
        valeur={choisi ? livrableId : null}
        onChange={setLivrableId}
        options={possibles.map((livrable) => ({
          valeur: livrable.id,
          libelle: libelleOptionLivrable(livrable),
        }))}
        placeholder="Choisir un livrable…"
        vide="Aucun autre livrable."
      />
    </FormDialog>
  );
}
