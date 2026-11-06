import {
  Button,
  ConfirmDialog,
  DataTable,
  DataTableCellLink,
  DataTableColumnHeader,
  DataTableRowActions,
  DataTableToolbar,
  DataTableViewOptions,
  DropdownMenuAction,
  DropdownMenuItem,
  DropdownMenuSeparator,
  EmptyState,
  ErrorBanner,
  PageContainer,
  PageHeader,
  StatusBadge,
  correspondance,
  createDataTableColumnHelper,
  dataTableActionsColumn,
  formaterDateHeure,
  useColumnPrefs,
  useDataTable,
  useDocumentTitle,
} from "@etic-insa/ui";
import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { CelluleTemplate } from "../components/typesDocument/CelluleTemplate";
import { DialogueCreationType } from "../components/typesDocument/DialogueCreationType";
import { LienDossierTemplates } from "../components/typesDocument/LienDossierTemplates";
import { useColonnesAffichees } from "../hooks/useColonnesAffichees";
import { useParametresListe } from "../hooks/useParametresListe";
import { useTriTableau } from "../hooks/useTriTableau";
import { useDialogueNeuf } from "../hooks/useDialogueNeuf";
import {
  useModifierTypeDocument,
  useSupprimerTypeDocument,
  useTypesDocument,
} from "../hooks/useTypesDocument";
import { roleAvenants } from "../lib/typesDocument";
import type { TypeDocument } from "../types/api";

/** Clés de tri, côté navigateur — chacune désigne une valeur comparable du type, et la
 *  colonne du même identifiant. */
const CLES_TRI = ["code", "libelle", "famille", "role_destinataire", "balises", "updated_at"] as const;
type TriTypes = (typeof CLES_TRI)[number];

const VALEUR_TRI: Record<TriTypes, (type: TypeDocument) => string | number> = {
  code: (type) => type.code,
  libelle: (type) => type.libelle.toLocaleLowerCase("fr-FR"),
  famille: (type) => type.famille_libelle,
  role_destinataire: (type) => type.role_destinataire_libelle,
  balises: (type) => type.balises_ids.length,
  updated_at: (type) => type.updated_at,
};

const UNITE = { singulier: "type", pluriel: "types" };
const AUCUN: TypeDocument[] = [];

/** Ce que les cellules lisent de la page : codes des types, gestes de la ligne. */
const ContexteListe = createContext<{
  codeParId: ReadonlyMap<number, string>;
  archivageEnCours: boolean;
  basculerArchive: (type: TypeDocument) => void;
  supprimer: (type: TypeDocument) => void;
} | null>(null);

function useContexteListe() {
  const contexte = useContext(ContexteListe);
  if (!contexte) throw new Error("Cellule de la liste des types hors de sa page.");
  return contexte;
}

/** Place d'un type parmi les avenants, en clair : « Reçoit », « Avenant de CE, CC », rien. */
function CelluleAvenants({ type }: { type: TypeDocument }) {
  const { codeParId } = useContexteListe();
  const role = roleAvenants(type);
  if (role === "recoit") return <span>Reçoit</span>;
  if (role === "aucun") return <span className="text-muted-foreground">—</span>;
  return (
    <span>
      Avenant de {type.types_parents_ids.map((id) => codeParId.get(id) ?? "?").join(", ")}
    </span>
  );
}

/** Menu « … » d'une ligne : archiver ou désarchiver, supprimer. Un type de référence
 *  s'archive mais ne se supprime pas : l'entrée reste visible, verrouillée, avec sa raison. */
function ActionsLigne({ type }: { type: TypeDocument }) {
  const { archivageEnCours, basculerArchive, supprimer } = useContexteListe();
  return (
    <DataTableRowActions libelle={`Actions sur le type ${type.code_affiche}`}>
      <DropdownMenuItem disabled={archivageEnCours} onClick={() => basculerArchive(type)}>
        {type.archive ? "Désarchiver" : "Archiver"}
      </DropdownMenuItem>
      <DropdownMenuSeparator />
      <DropdownMenuAction
        libelle="Supprimer"
        destructif
        verrou={
          type.reference ? "Type de référence : il s'archive, mais ne se supprime pas." : undefined
        }
        onChoisir={() => supprimer(type)}
      />
    </DataTableRowActions>
  );
}

const aide = createDataTableColumnHelper<TypeDocument>();

const COLONNES = aide.columns([
  aide.accessor("code", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Code" />,
    meta: { libelle: "Code" },
    enableHiding: false,
    cell: ({ row }) => (
      <DataTableCellLink href={`/types-document/${row.original.id}`} className="font-mono">
        {row.original.code_affiche}
      </DataTableCellLink>
    ),
  }),
  aide.accessor("libelle", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Libellé" />,
    meta: { libelle: "Libellé" },
    cell: ({ row }) => (
      <span className="flex flex-wrap items-center gap-2">
        <span className={row.original.archive ? "text-muted-foreground" : undefined}>
          {row.original.libelle}
        </span>
        {row.original.archive && <StatusBadge ton="neutral">Archivé</StatusBadge>}
      </span>
    ),
  }),
  // Presque tous les types sont de référence : un badge sur chaque ligne ne distinguerait
  // rien. L'origine est une colonne à la demande ; le menu « … » dit déjà pourquoi un type de
  // référence ne se supprime pas.
  aide.accessor("reference", {
    id: "origine",
    header: "Origine",
    enableSorting: false,
    cell: ({ row }) => (row.original.reference ? "Référence" : "Personnalisé"),
  }),
  aide.display({
    id: "template",
    header: "Template",
    cell: ({ row }) => <CelluleTemplate type={row.original} />,
  }),
  aide.accessor((type) => type.balises_ids.length, {
    id: "balises",
    header: ({ column }) => (
      <DataTableColumnHeader column={column} libelle="Balises" className="justify-end" />
    ),
    meta: { libelle: "Balises", className: "text-right" },
    cell: ({ row }) =>
      row.original.balises_ids.length > 0 ? (
        <span className="tabular-nums">{row.original.balises_ids.length}</span>
      ) : (
        <span className="text-muted-foreground">—</span>
      ),
  }),
  aide.display({
    id: "avenants",
    header: "Avenants",
    cell: ({ row }) => <CelluleAvenants type={row.original} />,
  }),
  aide.accessor("famille_libelle", {
    id: "famille",
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Famille" />,
    meta: { libelle: "Famille" },
  }),
  // Rôle MÉTIER : le nom interne HubSpot n'apparaît jamais côté front.
  aide.accessor("role_destinataire_libelle", {
    id: "role_destinataire",
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Destinataire" />,
    meta: { libelle: "Destinataire" },
  }),
  aide.accessor("updated_at", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Modifié le" />,
    meta: { libelle: "Modifié le" },
    cell: ({ row }) => (
      <span className="whitespace-nowrap">{formaterDateHeure(row.original.updated_at)}</span>
    ),
  }),
  dataTableActionsColumn<TypeDocument>({
    actions: (type) => <ActionsLigne type={type} />,
    toujoursVisibles: true,
  }),
]);

const COLONNES_REGLABLES = [
  "libelle",
  "origine",
  "template",
  "balises",
  "avenants",
  "famille",
  "role_destinataire",
  "updated_at",
];
/** Par défaut, le minimum : ce qu'on cherche d'un coup d'œil — un template, des balises. */
const VISIBLES_PAR_DEFAUT = ["libelle", "template", "balises"];
const GARDEES_MOBILE = ["libelle"];

/**
 * Référentiel des types de documents : une liste à parcourir et à chercher. Le code d'une
 * ligne (ou un clic sur la ligne) ouvre la page du type, où tout se règle ; archiver et
 * supprimer sont dans son menu « … ».
 *
 * Le référentiel n'est pas paginé (quelques dizaines de types) : tri et recherche se font côté
 * navigateur, et vivent dans l'URL. Archivés compris : un archivage doit rester réversible
 * depuis l'interface.
 */
export function TypesDocumentPage() {
  useDocumentTitle("Types de documents | ETIC Docs");
  const naviguer = useNavigate();
  const types = useTypesDocument();
  const archivage = useModifierTypeDocument();
  const suppression = useSupprimerTypeDocument();
  const liste = useParametresListe(CLES_TRI, { tri: "code", sens: "asc" });
  const rechercheUrl = liste.params.get("recherche") ?? "";
  const creation = useDialogueNeuf();
  const [aSupprimer, setASupprimer] = useState<TypeDocument | null>(null);

  const tous = types.data ?? AUCUN;
  const lignes = useMemo(() => {
    const correspond = correspondance(rechercheUrl);
    const valeur = VALEUR_TRI[liste.tri];
    const sens = liste.sens === "asc" ? 1 : -1;
    return tous
      .filter((type) =>
        correspond(type.code, type.code_affiche, type.libelle, type.famille_libelle),
      )
      .sort((a, b) => {
        const va = valeur(a);
        const vb = valeur(b);
        const ordre =
          typeof va === "number" && typeof vb === "number"
            ? va - vb
            : String(va).localeCompare(String(vb), "fr-FR");
        return sens * ordre || a.code.localeCompare(b.code, "fr-FR");
      });
  }, [tous, rechercheUrl, liste.tri, liste.sens]);

  const prefs = useColumnPrefs({
    cle: "types-document:liste",
    colonnes: COLONNES_REGLABLES,
    visiblesParDefaut: VISIBLES_PAR_DEFAUT,
    fixesEnTete: ["code"],
  });
  // Sur téléphone, le code et le libellé suffisent à choisir le type.
  const colonnes = useColonnesAffichees(prefs.optionsTableau, { gardeesMobile: GARDEES_MOBILE });
  const table = useDataTable({
    donnees: lignes,
    colonnes: COLONNES,
    idLigne: (type) => String(type.id),
    ...useTriTableau(liste),
    ...colonnes.options,
  });

  const { mutate: modifier, isPending: archivageEnCours } = archivage;
  const contexte = useMemo(
    () => ({
      codeParId: new Map(tous.map((type) => [type.id, type.code_affiche])),
      archivageEnCours,
      basculerArchive: (type: TypeDocument) =>
        modifier({ id: type.id, corps: { archive: !type.archive } }),
      supprimer: setASupprimer,
    }),
    [tous, archivageEnCours, modifier],
  );

  let vide: ReactNode;
  if (rechercheUrl !== "") {
    vide = (
      <EmptyState
        titre="Aucun type pour cette recherche"
        description="Aucun code, libellé ou famille ne contient ce texte."
        action={
          <Button variant="outline" onClick={() => liste.saisirRecherche("")}>
            Effacer la recherche
          </Button>
        }
      />
    );
  } else {
    vide = (
      <EmptyState
        titre="Aucun type de document"
        action={
          <Button variant="outline" onClick={creation.ouvrir}>
            Nouveau type
          </Button>
        }
      />
    );
  }

  return (
    <PageContainer>
      <PageHeader
        titre="Types de documents"
        actions={
          <>
            <LienDossierTemplates />
            <Button onClick={creation.ouvrir}>Nouveau type</Button>
          </>
        }
      />

      <div className="flex flex-col gap-4">
        <ErrorBanner erreur={archivage.error} />

        <DataTableToolbar
          recherche={{
            valeur: liste.recherche,
            onValeurChange: liste.saisirRecherche,
            placeholder: "Code ou libellé…",
            libelle: "Rechercher un type",
          }}
          compteur={
            types.data
              ? { total: lignes.length, decalage: 0, nombre: lignes.length, unite: UNITE }
              : undefined
          }
        >
          {!colonnes.mobile && <DataTableViewOptions table={table} />}
        </DataTableToolbar>

        <ContexteListe.Provider value={contexte}>
          <DataTable
            table={table}
            libelle="Types de documents"
            requete={types}
            lignesChargement={6}
            vide={vide}
            unite={UNITE}
            onActiverLigne={(type) => void naviguer(`/types-document/${type.id}`)}
          />
        </ContexteListe.Provider>
      </div>

      {creation.monte && (
        <DialogueCreationType
          key={creation.cle}
          ouvert={creation.ouvert}
          onOuvertChange={creation.onOuvertChange}
        />
      )}

      <ConfirmDialog
        ouvert={aSupprimer !== null}
        onOuvertChange={(ouvert) => {
          if (!ouvert) setASupprimer(null);
        }}
        titre="Supprimer le type"
        description={
          aSupprimer
            ? `Le type ${aSupprimer.code_affiche} — ${aSupprimer.libelle} sera supprimé définitivement.`
            : undefined
        }
        libelleConfirmer="Supprimer"
        onConfirmer={async () => {
          if (aSupprimer) await suppression.mutateAsync(aSupprimer.id);
        }}
      >
        <p className="text-sm text-muted-foreground">
          Ses balises et son template restent disponibles.
        </p>
      </ConfirmDialog>
    </PageContainer>
  );
}
