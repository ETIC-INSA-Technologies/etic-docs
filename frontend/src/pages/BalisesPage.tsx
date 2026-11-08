import { createContext, useContext, useMemo, useState } from "react";
import {
  Button,
  ConfirmDialog,
  DataTable,
  DataTableCellLink,
  DataTableRowActions,
  DataTableSelectFilter,
  DataTableToolbar,
  DropdownMenuItem,
  DropdownMenuSeparator,
  EmptyState,
  PageContainer,
  PageHeader,
  UnsavedChangesDialog,
  createDataTableColumnHelper,
  dataTableActionsColumn,
  useDataTable,
  useDocumentTitle,
} from "@etic-insa/ui";
import { TitreEtCle } from "../components/balises/ListeBalises";
import { ProvenanceSource } from "../components/balises/SourceBalise";
import { TiroirBalise } from "../components/balises/TiroirBalise";
import { BadgesTypes, typesDe, useTypesParId } from "../components/balises/TypesBalise";
import { useTiroirBalise } from "../components/balises/useTiroirBalise";
import { PARAM_BALISE } from "../components/typesDocument/SectionBalises";
import { VideFiltres } from "../components/VideFiltres";
import { useBalises, useSourcesBalises, useSupprimerBalise } from "../hooks/useBalises";
import { useLibellesBalises, type LibellesBalises } from "../hooks/useLibellesBalises";
import { useParametresListe } from "../hooks/useParametresListe";
import { filtrerBalises } from "../lib/balises";
import type { Balise, ProvenanceBalise, TypeDocument } from "../types/api";

/** La liste est triée par clé, et seulement ainsi : le serveur la sert dans cet ordre. */
const CLES_TRI = ["cle"] as const;

/** Filtre « Emploi » : les balises qu'aucun type n'emploie ne remplissent aucun document. */
const EMPLOIS = [
  { valeur: "aucun", libelle: "Employées par aucun type" },
  { valeur: "employee", libelle: "Employées par un type" },
];

const UNITE = { singulier: "balise", pluriel: "balises" };

/** Ce que les cellules lisent de la page, une fois pour toute la liste : les colonnes sont
 *  déclarées hors du composant. */
const ContexteListe = createContext<{
  /** Paramètres de l'URL de la liste, que le lien d'une balise garde. */
  params: URLSearchParams;
  libelles: LibellesBalises;
  types: ReadonlyMap<number, TypeDocument>;
  onModifier: (balise: Balise) => void;
  onSupprimer: (balise: Balise) => void;
} | null>(null);

function useContexteListe() {
  const contexte = useContext(ContexteListe);
  if (!contexte) throw new Error("Cellule de la liste des balises hors de sa page.");
  return contexte;
}

function CelluleTypes({ balise }: { balise: Balise }) {
  const { types } = useContexteListe();
  // Par les identifiants, servis avec la balise : le tiret ne paraît pas le temps que la liste
  // des types arrive.
  if (balise.types_document_ids.length === 0) {
    return <span className="text-muted-foreground">—</span>;
  }
  return <BadgesTypes types={typesDe(balise, types)} />;
}

/** Le titre de la ligne : un lien vers le tiroir de la balise, filtres de la liste gardés ;
 *  dessous, la clé. */
function CelluleBalise({ balise }: { balise: Balise }) {
  const suivants = new URLSearchParams(useContexteListe().params);
  suivants.set(PARAM_BALISE, String(balise.id));
  return (
    <TitreEtCle
      cle={balise.cle}
      titre={<DataTableCellLink href={`?${suivants.toString()}`}>{balise.titre}</DataTableCellLink>}
    />
  );
}

function CelluleProvenance({ balise }: { balise: Balise }) {
  return <ProvenanceSource balise={balise} libelles={useContexteListe().libelles} />;
}

function ActionsBalise({ balise }: { balise: Balise }) {
  const { onModifier, onSupprimer } = useContexteListe();
  return (
    <DataTableRowActions libelle={`Actions pour {{${balise.cle}}}`}>
      <DropdownMenuItem onClick={() => onModifier(balise)}>
        Modifier
      </DropdownMenuItem>
      <DropdownMenuSeparator />
      <DropdownMenuItem variant="destructive" onClick={() => onSupprimer(balise)}>
        Supprimer
      </DropdownMenuItem>
    </DataTableRowActions>
  );
}

const aide = createDataTableColumnHelper<Balise>();

const COLONNES = aide.columns([
  aide.accessor("cle", {
    header: "Balise",
    cell: ({ row }) => <CelluleBalise balise={row.original} />,
  }),
  aide.display({
    id: "provenance",
    header: "Provenance",
    cell: ({ row }) => <CelluleProvenance balise={row.original} />,
  }),
  // Au téléphone, la liste ne garde que la balise et sa provenance : le format et les types se
  // lisent dans le tiroir.
  aide.accessor("format_libelle", { header: "Format", meta: { className: "max-sm:hidden" } }),
  aide.display({
    id: "types",
    header: "Types",
    meta: { className: "max-sm:hidden" },
    cell: ({ row }) => <CelluleTypes balise={row.original} />,
  }),
  dataTableActionsColumn<Balise>({
    toujoursVisibles: true,
    actions: (balise) => <ActionsBalise balise={balise} />,
  }),
]);

/**
 * Référentiel des balises (ADM-03, §15.15) : chaque balise se définit ici une fois — clé,
 * donnée, format — puis se rattache aux types qui l'emploient, depuis leur page. Une balise
 * s'ouvre dans un tiroir, dont l'adresse est dans l'URL (`?balise=12`, `?balise=nouvelle`).
 *
 * Rien n'est semé : chaque Junior-Entreprise crée les siennes contre son propre portail. La
 * liste est servie d'un bloc (quelques centaines au plus) et filtrée dans le navigateur.
 */
export function BalisesPage() {
  useDocumentTitle("Balises | ETIC Docs");
  const balises = useBalises();
  const sources = useSourcesBalises();
  const toutes = useMemo(() => balises.data ?? [], [balises.data]);
  const libelles = useLibellesBalises(toutes);

  // Recherche et filtres dans l'URL, comme toute liste : partageables, gardés au retour.
  const liste = useParametresListe(CLES_TRI, { tri: "cle", sens: "asc", vue: [PARAM_BALISE] });
  const { params } = liste;
  const provenance = (params.get("provenance") || null) as ProvenanceBalise | null;
  const emploi = params.get("emploi") || null;
  const rechercheUrl = params.get("recherche") ?? "";
  const nombreFiltres = [rechercheUrl, provenance, emploi].filter(Boolean).length;

  const visibles = useMemo(
    () =>
      filtrerBalises(toutes, { recherche: rechercheUrl, provenance }, libelles.donnee).filter(
        (balise) => {
          if (emploi === "aucun") return balise.types_document_ids.length === 0;
          if (emploi === "employee") return balise.types_document_ids.length > 0;
          return true;
        },
      ),
    [toutes, rechercheUrl, provenance, emploi, libelles],
  );

  const typesParId = useTypesParId();

  /* -- Suppression ------------------------------------------------------------------------- */
  const suppression = useSupprimerBalise();
  const [aSupprimer, setASupprimer] = useState<Balise | null>(null);

  /* -- Tiroir, par l'URL ------------------------------------------------------------------- */
  const tiroir = useTiroirBalise(balises);
  const { ouvrir } = tiroir;

  const contexte = useMemo(
    () => ({ params, libelles, types: typesParId, onModifier: ouvrir, onSupprimer: setASupprimer }),
    [params, libelles, typesParId, ouvrir],
  );
  const table = useDataTable({
    donnees: visibles,
    colonnes: COLONNES,
    idLigne: (balise) => String(balise.id),
  });

  const vide =
    toutes.length === 0 ? (
      <EmptyState
        titre="Aucune balise"
        description="Une balise affiche une donnée de l'étude dans un template."
        action={<Button onClick={() => tiroir.creer()}>Nouvelle balise</Button>}
      />
    ) : (
      <VideFiltres
        titre="Aucune balise ne correspond"
        onReinitialiser={liste.reinitialiserFiltres}
      />
    );

  return (
    <PageContainer>
      <PageHeader
        titre="Balises"
        className="min-h-9"
        actions={
          toutes.length > 0 ? (
            <Button onClick={() => tiroir.creer()}>Nouvelle balise</Button>
          ) : undefined
        }
      />

      <div className="flex flex-col gap-4">
        <DataTableToolbar
          recherche={{
            valeur: liste.recherche,
            onValeurChange: liste.saisirRecherche,
            placeholder: "Titre, clé, donnée, nom interne",
            libelle: "Rechercher une balise",
          }}
          filtres={
            <>
              <DataTableSelectFilter
                libelle="Provenance"
                libelleTous="Toutes les provenances"
                valeur={provenance}
                onValeurChange={(valeur) => liste.definirFiltre("provenance", valeur ?? "")}
                options={(sources.data?.provenances ?? []).map((element) => ({
                  valeur: element.cle,
                  libelle: element.libelle,
                }))}
              />
              <DataTableSelectFilter
                libelle="Emploi"
                libelleTous="Tous les emplois"
                valeur={emploi}
                onValeurChange={(valeur) => liste.definirFiltre("emploi", valeur ?? "")}
                options={EMPLOIS}
              />
            </>
          }
          filtresActifs={nombreFiltres}
          onReinitialiser={liste.reinitialiserFiltres}
          compteur={
            balises.data
              ? {
                  total: visibles.length,
                  decalage: 0,
                  nombre: visibles.length,
                  unite: UNITE,
                  feminin: true,
                }
              : undefined
          }
        />

        <ContexteListe.Provider value={contexte}>
          <DataTable
            table={table}
            libelle="Balises"
            requete={balises}
            lignesChargement={8}
            vide={vide}
            unite={UNITE}
            feminin
            onActiverLigne={ouvrir}
          />
        </ContexteListe.Provider>
      </div>

      <TiroirBalise
        ouverture={tiroir.ouverture}
        onModification={tiroir.onModification}
        onFermer={tiroir.fermer}
      />

      <ConfirmDialog
        ouvert={aSupprimer !== null}
        onOuvertChange={(ouvert) => {
          if (!ouvert) setASupprimer(null);
        }}
        titre="Supprimer la balise"
        description={
          aSupprimer ? (
            <>
              La balise « {aSupprimer.titre} » (
              <span className="font-mono">{`{{${aSupprimer.cle}}}`}</span>) sera supprimée.
              {aSupprimer.types_document_ids.length > 0 &&
                ` Elle sera retirée de ${typesDe(aSupprimer, typesParId)
                  .map((type) => type.code_affiche)
                  .join(", ")}.`}
            </>
          ) : (
            ""
          )
        }
        libelleConfirmer="Supprimer"
        destructif
        onConfirmer={async () => {
          if (aSupprimer) await suppression.mutateAsync(aSupprimer.id);
        }}
      />

      <UnsavedChangesDialog
        blocage={tiroir.blocage}
        description="La balise n'est pas enregistrée. Si vous quittez, la saisie sera perdue."
      />
    </PageContainer>
  );
}
