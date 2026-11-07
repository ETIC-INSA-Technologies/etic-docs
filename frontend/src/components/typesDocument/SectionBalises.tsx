import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import {
  DataTable,
  DataTableCellLink,
  DataTableRowActions,
  DataTableToolbar,
  DropdownMenuAction,
  ErrorBanner,
  SectionCard,
  createDataTableColumnHelper,
  dataTableActionsColumn,
  useDataTable,
  type DataTableRequete,
} from "@etic-insa/ui";
import { useLibellesBalises, type LibellesBalises } from "../../hooks/useLibellesBalises";
import { filtrerBalises } from "../../lib/balises";
import type { Balise } from "../../types/api";
import { TitreEtCle } from "../balises/ListeBalises";
import { ResumeSource } from "../balises/SourceBalise";

const RAISON_ECRITE = "Écrite dans un template du type : retirez-la d'abord du template.";

/** Paramètre d'URL du tiroir d'une balise : son identifiant, ou « nouvelle ». */
export const PARAM_BALISE = "balise";

/** Adresse du tiroir d'une balise, sur la page courante. */
function lienBalise(balise: Balise) {
  return `?${PARAM_BALISE}=${balise.id}`;
}

/** Ce que le menu d'une ligne lit de la page : les colonnes restent stables (définies une
 *  fois), l'état passe par ce contexte. */
interface EtatLigne {
  ecrites: Set<string> | undefined;
  occupe: boolean;
  onRetirer: (ids: number[]) => void;
  libelles: LibellesBalises;
}
const ContexteLigne = createContext<EtatLigne | null>(null);

function useContexteLigne() {
  const contexte = useContext(ContexteLigne);
  if (!contexte) throw new Error("Ligne des balises d'un type hors de sa section.");
  return contexte;
}

function CelluleDonnee({ balise }: { balise: Balise }) {
  return <ResumeSource balise={balise} libelles={useContexteLigne().libelles} />;
}

function ActionsBalise({ balise }: { balise: Balise }) {
  const { ecrites, occupe, onRetirer } = useContexteLigne();
  const ecrite = ecrites?.has(balise.cle) === true;
  return (
    <DataTableRowActions libelle={`Actions pour {{${balise.cle}}}`}>
      <DropdownMenuAction
        libelle="Retirer de ce type"
        disabled={occupe}
        verrou={ecrite ? RAISON_ECRITE : undefined}
        onChoisir={() => onRetirer([balise.id])}
      />
    </DataTableRowActions>
  );
}

const aide = createDataTableColumnHelper<Balise>();
const COLONNES = aide.columns([
  aide.accessor("cle", {
    header: "Balise",
    cell: ({ row }) => (
      <TitreEtCle
        cle={row.original.cle}
        titre={
          <DataTableCellLink href={lienBalise(row.original)}>{row.original.titre}</DataTableCellLink>
        }
      />
    ),
  }),
  aide.display({
    id: "donnee",
    header: "Donnée",
    cell: ({ row }) => <CelluleDonnee balise={row.original} />,
  }),
  aide.accessor("format_libelle", { header: "Format" }),
  dataTableActionsColumn<Balise>({
    toujoursVisibles: true,
    actions: (balise) => <ActionsBalise balise={balise} />,
  }),
]);

/**
 * Les balises qu'un type emploie, triées par clé. Elles se définissent une fois, au référentiel
 * des balises ; ici, on choisit celles que les documents du type remplissent. Une balise s'ouvre
 * dans un tiroir (son titre est un lien vers `?balise=…`, la ligne un raccourci) ; son menu la
 * retire de la saisie du type — refusé tant qu'un template du type l'écrit, ce que disent les
 * lectures des templates (`ecrites`). Ajouts et retraits partent avec « Enregistrer ».
 */
export function SectionBalises({
  nombre,
  balisesType,
  referentiel,
  ecrites,
  occupe,
  annonce,
  erreur,
  actions,
  onOuvrir,
  onRetirer,
}: {
  /** Nombre de balises du type, connu avant le référentiel qui les définit. */
  nombre: number;
  balisesType: readonly Balise[];
  /** Le référentiel, où se lisent les définitions des balises du type. */
  referentiel: DataTableRequete & { isPending: boolean };
  /** Clés écrites dans un template du type ; `undefined` tant qu'on ne sait pas. */
  ecrites: Set<string> | undefined;
  occupe: boolean;
  /** Ce qui attend « Enregistrer », ou ce que le dernier geste a changé, annoncé sous le titre. */
  annonce: string | null;
  /** Refus de l'enregistrement des balises. */
  erreur: unknown;
  /** « Nouvelle balise », « Ajouter des balises » : dans la barre d'outils du tableau, l'en-tête
   *  de `SectionCard` ne repliant pas ses actions à 390 px (défaut de la bibliothèque). */
  actions: ReactNode;
  onOuvrir: (balise: Balise) => void;
  onRetirer: (ids: number[]) => void;
}) {
  const [recherche, setRecherche] = useState("");
  const libelles = useLibellesBalises(balisesType);
  const lignes = useMemo(
    () =>
      filtrerBalises(balisesType, { recherche, provenance: null }, libelles.donnee).sort((a, b) =>
        a.cle.localeCompare(b.cle, "fr-FR"),
      ),
    [balisesType, recherche, libelles],
  );
  const table = useDataTable({
    donnees: lignes,
    colonnes: COLONNES,
    idLigne: (balise) => String(balise.id),
  });
  const enRecherche = recherche.trim() !== "";

  return (
    <ContexteLigne.Provider value={{ ecrites, occupe, onRetirer, libelles }}>
      <SectionCard
        titre={`Balises (${nombre})`}
        description={<span role="status">{annonce}</span>}
      >
        <div className="flex flex-col gap-4">
          <ErrorBanner erreur={erreur} />
          <DataTableToolbar
            recherche={
              balisesType.length > 0
                ? {
                    valeur: recherche,
                    onValeurChange: setRecherche,
                    libelle: "Filtrer les balises",
                    placeholder: "Filtrer les balises…",
                  }
                : undefined
            }
          >
            {actions}
          </DataTableToolbar>
          <DataTable
            table={table}
            libelle="Balises du type"
            requete={referentiel}
            enChargement={referentiel.isPending}
            lignesChargement={4}
            onActiverLigne={onOuvrir}
            vide={
              enRecherche
                ? "Aucune balise pour ce filtre."
                : "Aucune balise : ajoutez celles que le template de ce type contient."
            }
            unite={{ singulier: "balise", pluriel: "balises" }}
            feminin
          />
        </div>
      </SectionCard>
    </ContexteLigne.Provider>
  );
}
