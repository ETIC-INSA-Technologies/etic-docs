import { useMemo, useState, type ReactNode } from "react";
import { useBalises, useSourcesBalises } from "../../hooks/useBalises";
import { useLibelleDonnee, useLibellesProvenance } from "../../hooks/useLibellesBalises";
import { filtrerBalises } from "../../lib/balises";
import { grouperPar } from "../../lib/grouper";
import { estTypeAvenant, estTypeIntervenant, estTypeLivrable } from "../../lib/typesDocument";
import type { ProvenanceBalise, TypeDocument } from "../../types/api";
import { ResumeSource } from "../balises/SourceBalise";
import { Button } from "../Button";
import { EtatRequete } from "../EtatRequete";
import { Field, Input } from "../Field";
import { Modal } from "../Modal";

/**
 * Ajout de balises à un type, plusieurs d'un coup : la liste du référentiel, privée de celles
 * que le type emploie déjà, cherchable et rangée par provenance. Ne sont pas proposées celles
 * que le type ne remplirait jamais : l'intervenant hors d'un document intervenant, le document
 * d'origine hors d'un avenant, le livrable désigné hors d'un PVFR (le serveur les refuse de
 * toute façon).
 *
 * « Nouvelle balise » ouvre la création sans quitter le type : `onCreer` s'en charge, et la
 * balise créée lui est ajoutée.
 */
export function ModaleAjoutBalises({
  type,
  occupe,
  erreur,
  onAjouter,
  onCreer,
  onFermer,
}: {
  type: TypeDocument;
  occupe: boolean;
  erreur?: ReactNode;
  onAjouter: (ids: number[]) => void;
  onCreer: () => void;
  onFermer: () => void;
}) {
  const balises = useBalises();
  const sources = useSourcesBalises();
  const libelleProvenance = useLibellesProvenance();
  const [recherche, setRecherche] = useState("");
  const [choisies, setChoisies] = useState<number[]>([]);

  // Proposables, rangées dans l'ordre des provenances du serveur puis par clé : ne dépend ni
  // de la recherche ni des cases cochées.
  const proposables = useMemo(() => {
    const employees = new Set(type.balises_ids);
    const intervenant = estTypeIntervenant(type);
    const avenant = estTypeAvenant(type);
    const livrable = estTypeLivrable(type);
    const rangs = new Map((sources.data?.provenances ?? []).map((p, rang) => [p.cle, rang]));
    const rang = (provenance: ProvenanceBalise | null) =>
      (provenance === null ? undefined : rangs.get(provenance)) ?? Number.MAX_SAFE_INTEGER;
    return (balises.data ?? [])
      .filter(
        (balise) =>
          !employees.has(balise.id) &&
          (intervenant || !balise.intervenant) &&
          (avenant || !balise.avenant) &&
          (livrable || !balise.livrable),
      )
      .sort((a, b) => rang(a.provenance) - rang(b.provenance) || a.cle.localeCompare(b.cle, "fr-FR"));
  }, [balises.data, sources.data, type]);
  const libelleDonnee = useLibelleDonnee(proposables);
  const proposees = filtrerBalises(proposables, { recherche, provenance: null }, libelleDonnee);
  const groupes = grouperPar(
    proposees,
    (balise) => balise.provenance ?? "",
    (balise) => libelleProvenance(balise.provenance) || "Autre",
  );

  function basculer(id: number) {
    setChoisies((actuelles) =>
      actuelles.includes(id) ? actuelles.filter((autre) => autre !== id) : [...actuelles, id],
    );
  }

  return (
    <Modal
      titre={`Ajouter des balises à ${type.code_affiche}`}
      onFermer={onFermer}
      actions={
        <div className="flex w-full flex-wrap items-center justify-between gap-2">
          <Button variante="discret" onClick={onCreer}>
            Nouvelle balise
          </Button>
          <div className="flex gap-2">
            <Button variante="secondaire" onClick={onFermer}>
              Annuler
            </Button>
            <Button
              variante="primaire"
              disabled={choisies.length === 0}
              occupe={occupe}
              onClick={() => onAjouter(choisies)}
            >
              {choisies.length > 0 ? `Ajouter (${choisies.length})` : "Ajouter"}
            </Button>
          </div>
        </div>
      }
    >
      <div className="grid gap-3">
        <Field libelle="Rechercher une balise" invisible>
          {(id) => (
            <Input
              id={id}
              type="search"
              value={recherche}
              autoFocus
              placeholder="Rechercher une balise…"
              onChange={(e) => setRecherche(e.target.value)}
            />
          )}
        </Field>
        {erreur}
        <EtatRequete
          chargement={balises.isPending}
          erreur={balises.error}
          vide={proposees.length === 0}
          onReessayer={() => void balises.refetch()}
          titreVide={recherche.trim() !== "" ? "Aucune balise pour cette recherche" : "Rien à ajouter"}
          descriptionVide={
            recherche.trim() !== ""
              ? "Créez-la si elle n'existe pas encore."
              : "Toutes les balises sont déjà employées par ce type."
          }
          lignesSquelette={4}
        >
          <div className="max-h-[50vh] overflow-y-auto pr-1">
            {groupes.map((groupe) => (
              <fieldset key={groupe.cle} className="mb-3">
                <legend className="mb-1 text-xs font-semibold tracking-wide text-muted uppercase">
                  {groupe.libelle}
                </legend>
                {groupe.elements.map((balise) => (
                  <label
                    key={balise.id}
                    className="flex items-center gap-3 rounded-md px-2 py-1.5 hover:bg-canvas"
                  >
                    <input
                      type="checkbox"
                      checked={choisies.includes(balise.id)}
                      onChange={() => basculer(balise.id)}
                    />
                    <span className="min-w-0 flex-1 truncate font-mono text-sm text-ink">
                      {`{{${balise.cle}}}`}
                    </span>
                    <span className="min-w-0 flex-1 truncate text-sm">
                      <ResumeSource balise={balise} />
                    </span>
                  </label>
                ))}
              </fieldset>
            ))}
          </div>
        </EtatRequete>
      </div>
    </Modal>
  );
}
