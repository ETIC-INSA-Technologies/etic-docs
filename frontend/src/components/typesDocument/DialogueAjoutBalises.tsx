import { useMemo, useState } from "react";
import {
  CheckboxList,
  EmptyState,
  FieldLegend,
  FieldSet,
  FormDialog,
  InputGroup,
  InputGroupAddon,
  InputGroupInput,
  QueryErrorBanner,
  SkeletonCard,
} from "@etic-insa/ui";
import { SearchIcon } from "lucide-react";
import { useBalises, useSourcesBalises } from "../../hooks/useBalises";
import { useLibellesBalises } from "../../hooks/useLibellesBalises";
import { filtrerBalises } from "../../lib/balises";
import { grouperPar } from "../../lib/grouper";
import { estTypeAvenant, estTypeIntervenant, estTypeLivrable } from "../../lib/typesDocument";
import type { ProvenanceBalise, TypeDocument } from "../../types/api";
import { Cle } from "../balises/ListeBalises";
import { ResumeSource } from "../balises/SourceBalise";

/**
 * Ajout de balises à un type, plusieurs d'un coup : la liste du référentiel, privée de celles
 * que la saisie du type emploie déjà, cherchable et rangée par provenance. L'ajout va à la
 * saisie : il part avec « Enregistrer ». Ne sont pas proposées celles
 * que le type ne remplirait jamais : l'intervenant hors d'un document intervenant, le document
 * d'origine hors d'un avenant, le livrable désigné hors d'un PVFR (le serveur les refuse de
 * toute façon).
 *
 * Le dialogue reste monté, fermé : les cases cochées survivent à une fermeture sans ajout, et
 * se retrouvent à la réouverture. Un ajout réussi les vide.
 */
export function DialogueAjoutBalises({
  type,
  employees,
  ouvert,
  onOuvertChange,
  onAjouter,
}: {
  type: TypeDocument;
  /** Les balises de la saisie, enregistrées ou non : elles ne sont pas proposées. */
  employees: readonly number[];
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
  /** L'ajout à la saisie ; le dialogue se ferme ensuite. */
  onAjouter: (ids: number[]) => void;
}) {
  const balises = useBalises();
  const sources = useSourcesBalises();
  const [recherche, setRecherche] = useState("");
  const [choisies, setChoisies] = useState<number[]>([]);

  // Proposables, rangées dans l'ordre des provenances du serveur puis par clé : ne dépend ni
  // de la recherche ni des cases cochées.
  const proposables = useMemo(() => {
    const deja = new Set(employees);
    const intervenant = estTypeIntervenant(type);
    const avenant = estTypeAvenant(type);
    const livrable = estTypeLivrable(type);
    const rangs = new Map((sources.data?.provenances ?? []).map((p, rang) => [p.cle, rang]));
    const rang = (provenance: ProvenanceBalise | null) =>
      (provenance === null ? undefined : rangs.get(provenance)) ?? Number.MAX_SAFE_INTEGER;
    return (balises.data ?? [])
      .filter(
        (balise) =>
          !deja.has(balise.id) &&
          (intervenant || !balise.intervenant) &&
          (avenant || !balise.avenant) &&
          (livrable || !balise.livrable),
      )
      .sort((a, b) => rang(a.provenance) - rang(b.provenance) || a.cle.localeCompare(b.cle, "fr-FR"));
  }, [balises.data, sources.data, type, employees]);
  const libelles = useLibellesBalises(proposables);
  const proposees = filtrerBalises(proposables, { recherche, provenance: null }, libelles.donnee);
  const groupes = grouperPar(
    proposees,
    (balise) => balise.provenance ?? "",
    (balise) => libelles.provenance(balise.provenance) || "Autre",
  );
  // Une case cochée puis masquée par la recherche reste cochée : on ajoute ce qu'on a choisi.
  const valides = choisies.filter((id) => proposables.some((balise) => balise.id === id));
  const enRecherche = recherche.trim() !== "";

  let contenu;
  if (balises.isPending) {
    contenu = <SkeletonCard lignes={4} />;
  } else if (balises.isError) {
    contenu = <QueryErrorBanner requete={balises} />;
  } else if (proposees.length === 0) {
    contenu = (
      <EmptyState
        titre={enRecherche ? "Aucune balise pour cette recherche" : "Rien à ajouter"}
        description={
          enRecherche
            ? "Si elle n'existe pas encore, créez-la depuis « Nouvelle balise »."
            : "Toutes les balises sont déjà employées par ce type."
        }
      />
    );
  } else {
    contenu = (
      <div className="flex flex-col gap-5">
        {groupes.map((groupe) => {
          const ids = new Set(groupe.elements.map((balise) => String(balise.id)));
          return (
            <FieldSet key={groupe.cle}>
              <FieldLegend variant="label">{groupe.libelle}</FieldLegend>
              <CheckboxList
                options={groupe.elements.map((balise) => ({
                  valeur: String(balise.id),
                  libelle: balise.titre,
                  description: (
                    <span className="flex min-w-0 flex-col gap-1">
                      <Cle cle={balise.cle} />
                      <ResumeSource balise={balise} libelles={libelles} />
                    </span>
                  ),
                }))}
                valeurs={valides.map(String).filter((id) => ids.has(id))}
                onValeursChange={(valeurs) =>
                  setChoisies([
                    ...valides.filter((id) => !ids.has(String(id))),
                    ...valeurs.map(Number),
                  ])
                }
              />
            </FieldSet>
          );
        })}
      </div>
    );
  }

  return (
    <FormDialog
      titre={`Ajouter des balises à ${type.code_affiche}`}
      taille="lg"
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      libelleEnvoyer={valides.length > 0 ? `Ajouter (${valides.length})` : "Ajouter"}
      envoiDesactive={valides.length === 0}
      onEnvoyer={() => {
        onAjouter(valides);
        setChoisies([]);
      }}
    >
      <InputGroup>
        <InputGroupAddon>
          <SearchIcon />
        </InputGroupAddon>
        <InputGroupInput
          type="search"
          aria-label="Rechercher une balise"
          placeholder="Rechercher une balise…"
          autoComplete="off"
          value={recherche}
          onChange={(e) => setRecherche(e.target.value)}
        />
      </InputGroup>
      {contenu}
    </FormDialog>
  );
}
