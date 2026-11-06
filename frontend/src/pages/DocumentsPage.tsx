import {
  Button,
  ButtonLink,
  DataTable,
  DataTableColumnHeader,
  DataTablePagination,
  DataTableSelectFilter,
  DataTableToolbar,
  DataTableViewOptions,
  EmptyState,
  Input,
  PageContainer,
  PageHeader,
  SearchSelect,
  createDataTableColumnHelper,
  dataTableActionsColumn,
  formaterDateHeure,
  useColumnPrefs,
  useDataTable,
  useDocumentTitle,
} from "@etic-insa/ui";
import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import { estIdentifiantEtude } from "../api/etudes";
import { useActionsDocument, type GestesActions } from "../components/documents/actionsDocument";
import { AnnonceDocument } from "../components/documents/AnnonceDocument";
import { BadgeStatutDocument } from "../components/documents/BadgeStatutDocument";
import {
  CelluleAuteur,
  CelluleDocument,
  CelluleTypeDocument,
} from "../components/documents/CelluleDocument";
import { CelluleIntervenant } from "../components/documents/CelluleIntervenant";
import { DialogueImport } from "../components/documents/DialogueImport";
import { FiltresReplies } from "../components/FiltresReplies";
import { VideFiltres } from "../components/VideFiltres";
import { FiltreIntervenant } from "../components/documents/FiltreIntervenant";
import { MenuLigneDocument } from "../components/documents/MenuLigneDocument";
import { rechercherEtudes, type EtudeDesignee } from "../components/documents/recherches";
import { TiroirDocument } from "../components/documents/TiroirDocument";
import { useColonnesAffichees } from "../hooks/useColonnesAffichees";
import { useDialogueNeuf } from "../hooks/useDialogueNeuf";
import { useDocuments } from "../hooks/useDocuments";
import { useEtudeParNumero } from "../hooks/useEtudes";
import { useParametresListe, usePageListe } from "../hooks/useParametresListe";
import { useTiroirUrl } from "../hooks/useTiroirUrl";
import { useTriTableau } from "../hooks/useTriTableau";
import { useTypesDocument } from "../hooks/useTypesDocument";
import { libelleEtude, nomEtude } from "../lib/etudes";
import { STATUTS_DOCUMENT, libelleStatut } from "../lib/libelles";
import type {
  Document,
  ParamsDocuments,
  StatutDocument,
  TriDocuments,
  TypeDocument,
} from "../types/api";

/** Colonnes triables, telles que le contrat les accepte (`?tri=`) : ce sont aussi les
 *  identifiants des colonnes du tableau. */
const CLES_TRI: readonly TriDocuments[] = [
  "nom_fichier",
  "etude_numero",
  "type_code",
  "statut",
  "created_at",
  "updated_at",
];
const TRI_DEFAUT = { tri: "created_at", sens: "desc" } as const;

const UNITE = { singulier: "document", pluriel: "documents" };
const AUCUN: Document[] = [];

/** Ce que les cellules lisent de la page : les colonnes sont déclarées hors du composant. */
const ContexteListe = createContext<{
  actions: GestesActions;
  ouvrir: (document: Document) => void;
} | null>(null);

function useContexteListe() {
  const contexte = useContext(ContexteListe);
  if (!contexte) throw new Error("Cellule de la liste des documents hors de sa page.");
  return contexte;
}

function ActionsLigne({ document }: { document: Document }) {
  const { actions, ouvrir } = useContexteListe();
  return <MenuLigneDocument document={document} actions={actions} onVoirDetail={ouvrir} />;
}

const aide = createDataTableColumnHelper<Document>();

const COLONNES = aide.columns([
  aide.accessor("nom_fichier", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Document" />,
    meta: { libelle: "Document" },
    enableHiding: false,
    cell: ({ row }) => <CelluleDocument document={row.original} />,
  }),
  aide.accessor("etude_numero", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Étude" />,
    meta: { libelle: "Étude" },
    cell: ({ row }) => (
      <ButtonLink href={`/etudes/${row.original.etude_id}`} variant="link" size="inline">
        {libelleEtude(row.original.etude_numero, row.original.etude_id)}
      </ButtonLink>
    ),
  }),
  aide.accessor("type_code", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Type" />,
    meta: { libelle: "Type" },
    cell: ({ row }) => <CelluleTypeDocument document={row.original} />,
  }),
  aide.accessor("statut", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Statut" />,
    meta: { libelle: "Statut" },
    cell: ({ row }) => <BadgeStatutDocument document={row.original} />,
  }),
  aide.accessor("created_at", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Référencé le" />,
    meta: { libelle: "Référencé le" },
    cell: ({ row }) => (
      <span className="whitespace-nowrap">{formaterDateHeure(row.original.created_at)}</span>
    ),
  }),
  aide.accessor("cree_par_nom", {
    id: "auteur",
    header: "Ajouté par",
    enableSorting: false,
    cell: ({ row }) => <CelluleAuteur document={row.original} />,
  }),
  aide.accessor("updated_at", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Modifié le" />,
    meta: { libelle: "Modifié le" },
    cell: ({ row }) => (
      <span className="whitespace-nowrap">{formaterDateHeure(row.original.updated_at)}</span>
    ),
  }),
  // Seuls les documents d'intervenant (RM et leurs avenants) en désignent un, nommé depuis
  // HubSpot (MET-18) : un tiret partout ailleurs.
  aide.accessor("hubspot_contact_id", {
    id: "intervenant",
    header: "Intervenant",
    enableSorting: false,
    cell: ({ row }) => <CelluleIntervenant hubspotContactId={row.original.hubspot_contact_id} />,
  }),
  aide.accessor("origine_libelle", { id: "origine", header: "Origine", enableSorting: false }),
  aide.accessor("drive_file_id", {
    header: "Identifiant Drive",
    enableSorting: false,
    cell: ({ row }) => <span className="font-mono text-xs">{row.original.drive_file_id}</span>,
  }),
  dataTableActionsColumn<Document>({
    actions: (document) => <ActionsLigne document={document} />,
    toujoursVisibles: true,
  }),
]);

const COLONNES_REGLABLES = [
  "etude_numero",
  "type_code",
  "statut",
  "created_at",
  "auteur",
  "updated_at",
  "intervenant",
  "origine",
  "drive_file_id",
];
// R8 — d'emblée, ce qui sert à décider : où est le document, ce qu'il est, où il en est,
// depuis quand et par qui. Le reste dans « Colonnes ».
const VISIBLES_PAR_DEFAUT = ["etude_numero", "type_code", "statut", "created_at", "auteur"];
/** Filtrer par intervenant montre sa colonne (R8). */
const INTERVENANT = ["intervenant"];
/** Sur téléphone, le nom du fichier et son statut suffisent à choisir le document. */
const GARDEES_MOBILE = ["statut"];

/** Types proposés au filtre : les non archivés d'abord, puis les archivés, signalés. */
function optionsTypes(types: readonly TypeDocument[], saisie: string) {
  const options = [...types]
    .sort((a, b) => Number(a.archive) - Number(b.archive) || a.code.localeCompare(b.code))
    .map((type) => ({
      valeur: type.code,
      libelle: `${type.code_affiche} — ${type.libelle}${type.archive ? " (archivé)" : ""}`,
    }));
  // Un `?type=` que le référentiel ne connaît pas (lien ancien, code supprimé) reste affiché :
  // le filtre ne doit pas dire « Tous les types » pendant qu'il filtre.
  if (saisie !== "" && !types.some((type) => type.code === saisie)) {
    options.push({ valeur: saisie, libelle: `${saisie} (type inconnu)` });
  }
  return options;
}

/**
 * ADM-01 — liste de TOUS les documents référencés : recherche et filtres combinables (étude,
 * type, statut, intervenant), tri par en-tête, colonnes choisies par personne.
 *
 * Filtres, tri, page et document ouvert vivent dans l'URL (R4) : une vue se partage, se
 * recharge et survit au retour arrière. Le titre d'une ligne ouvre le fichier sur le Drive ; le
 * reste de la ligne ouvre le tiroir du document ; son menu « … » porte tous les gestes.
 */
export function DocumentsPage() {
  useDocumentTitle("Documents | ETIC Docs");
  const liste = useParametresListe(CLES_TRI, { ...TRI_DEFAUT, limit: 25, vue: ["document"] });
  const { params } = liste;

  const saisie = {
    etude: (params.get("etude") ?? "").trim(),
    type: params.get("type") ?? "",
    statut: (params.get("statut") ?? "") as StatutDocument | "",
    // Identifiant de contact HubSpot exact, CHOISI parmi les intervenants connus.
    intervenant: params.get("intervenant") ?? "",
    recherche: params.get("recherche") ?? "",
  };
  // Une étude invalide dans l'adresse (lien abîmé) n'est pas envoyée — elle reviendrait en
  // 422 — et n'est pas présentée comme un filtre.
  const etudeValide = estIdentifiantEtude(saisie.etude);
  const filtres: ParamsDocuments = {
    etude_numero: etudeValide ? saisie.etude : undefined,
    type: saisie.type || undefined,
    statut: saisie.statut || undefined,
    intervenant: saisie.intervenant || undefined,
    recherche: saisie.recherche || undefined,
    ...liste.requete,
  };
  // Statut, étude et intervenant sont repliés dans « Filtres » (R18) : la barre garde une
  // seule recherche et le type, et tient sur une ligne même filtrée.
  const filtresReplies = [saisie.statut, etudeValide, saisie.intervenant].filter(Boolean).length;
  const nombreFiltres = filtresReplies + [saisie.type, saisie.recherche].filter(Boolean).length;

  const documents = useDocuments(filtres);
  const page = usePageListe(liste, documents, UNITE);
  const items = documents.data?.items ?? AUCUN;

  // Étude du filtre, nommée pour le champ et reprise par l'import (rien n'est lu sans numéro
  // valide).
  const etudeFiltre = useEtudeParNumero(saisie.etude);
  const etudeChoisie: EtudeDesignee | null = etudeValide
    ? (etudeFiltre.data ?? { id: 0, numero: saisie.etude, titre: null })
    : null;

  // Le référentiel COMPLET alimente le filtre : les documents d'un type archivé restent à
  // retrouver ; seul l'import se limite aux types non archivés.
  const types = useTypesDocument();
  const typesImport = (types.data ?? []).filter((type) => !type.archive);

  // Colonnes : préférences de la personne ; filtrer par intervenant montre sa colonne (R8).
  const prefs = useColumnPrefs({
    cle: "documents:liste",
    colonnes: COLONNES_REGLABLES,
    visiblesParDefaut: VISIBLES_PAR_DEFAUT,
    fixesEnTete: ["nom_fichier"],
  });
  const colonnes = useColonnesAffichees(prefs.optionsTableau, {
    affichees: saisie.intervenant ? INTERVENANT : undefined,
    gardeesMobile: GARDEES_MOBILE,
  });

  const table = useDataTable({
    donnees: items,
    colonnes: COLONNES,
    idLigne: (document) => String(document.id),
    ...useTriTableau(liste),
    ...colonnes.options,
  });

  // Document ouvert dans le tiroir (`?document=`) : celui de la page, ou le dernier vu — un
  // geste peut le faire sortir de la liste filtrée, un avenant ou un document importé n'y est
  // pas forcément. Le tiroir relit lui-même sa version à jour.
  const tiroir = useTiroirUrl(liste, "document", documents);
  const { idOuvert, ouvrir, fermer } = tiroir;

  const actions = useActionsDocument({
    onSupprime: (supprime) => {
      if (supprime.id === idOuvert) fermer();
    },
  });
  const { demander, exporterPdf, exportsEnCours } = actions;
  const contexteListe = useMemo(
    () => ({ actions: { demander, exporterPdf, exportsEnCours }, ouvrir }),
    [demander, exporterPdf, exportsEnCours, ouvrir],
  );
  // Le retour d'un geste vaut pour la vue où il a été fait : il ne survit pas à un changement
  // de filtre ou de tri. La page, elle, peut changer d'elle-même (dernière ligne supprimée).
  const [selectionAnnoncee, setSelectionAnnoncee] = useState(liste.selection);
  if (liste.selection !== selectionAnnoncee) {
    setSelectionAnnoncee(liste.selection);
    if (actions.annonce) actions.annoncer(null);
  }

  const importDialogue = useDialogueNeuf();

  let vide: ReactNode;
  if (nombreFiltres > 0) {
    vide = (
      <VideFiltres
        titre="Aucun document pour ces filtres"
        description={
          saisie.intervenant
            ? "Le filtre par intervenant ne retient que les documents qui lui sont rattachés\xa0: récapitulatifs de mission et leurs avenants."
            : "Aucun document ne correspond à la recherche et aux filtres choisis."
        }
        onReinitialiser={liste.reinitialiserFiltres}
      />
    );
  } else {
    vide = (
      <EmptyState
        titre="Aucun document référencé"
        description="Les documents apparaissent ici dès qu'un premier fichier est généré ou importé."
        action={
          <Button variant="outline" onClick={importDialogue.ouvrir}>
            Importer un document
          </Button>
        }
      />
    );
  }

  return (
    <PageContainer>
      <PageHeader
        titre="Documents"
        actions={<Button onClick={importDialogue.ouvrir}>Importer un document</Button>}
      />

      <div className="flex flex-col gap-4">
        {!tiroir.ouvert && <AnnonceDocument actions={actions} />}

        <DataTableToolbar
          recherche={{
            valeur: liste.recherche,
            onValeurChange: liste.saisirRecherche,
            placeholder: "Rechercher un document…",
            libelle: "Rechercher un document",
          }}
          filtres={
            <>
              {types.isError ? (
                // Référentiel indisponible : le filtre reste lisible et modifiable, par son code,
                // plutôt qu'un menu vide qui laisserait croire le filtre retiré.
                <Input
                  aria-label="Type de document"
                  className="w-full sm:w-44"
                  value={saisie.type}
                  placeholder="Code du type (CE, FA…)"
                  title="Référentiel indisponible&nbsp;: saisissez le code du type."
                  spellCheck={false}
                  onChange={(e) => liste.definirFiltre("type", e.target.value)}
                />
              ) : (
                // Bornée : le libellé d'un type choisi (« AVRM — Avenant au récapitulatif… »)
                // pousserait sinon « Colonnes » à la ligne (R18).
                <DataTableSelectFilter
                  libelle="Type de document"
                  libelleTous="Tous les types"
                  className="max-w-56"
                  valeur={saisie.type || null}
                  onValeurChange={(valeur) => liste.definirFiltre("type", valeur ?? "")}
                  options={optionsTypes(types.data ?? [], saisie.type)}
                />
              )}
              <FiltresReplies actifs={filtresReplies}>
                <fieldset className="flex flex-col gap-2">
                  <legend className="mb-2 text-sm font-medium">Statut</legend>
                  <DataTableSelectFilter
                    libelle="Statut"
                    libelleTous="Tous les statuts"
                    className="w-full"
                    valeur={saisie.statut || null}
                    onValeurChange={(valeur) => liste.definirFiltre("statut", valeur ?? "")}
                    options={STATUTS_DOCUMENT.map((statut) => ({
                      valeur: statut,
                      libelle: libelleStatut(statut),
                    }))}
                  />
                </fieldset>
                <fieldset className="flex flex-col gap-2">
                  <legend className="mb-2 text-sm font-medium">Étude</legend>
                  <SearchSelect<EtudeDesignee>
                    aria-label="Étude"
                    placeholder="Numéro ou nom de l'étude…"
                    className="w-full"
                    valeur={etudeChoisie}
                    onValeurChange={(etude) => liste.definirFiltre("etude", etude?.numero ?? "")}
                    rechercher={rechercherEtudes}
                    libelleElement={nomEtude}
                    idElement={(etude) => etude.numero}
                    vide="Aucune étude ne correspond."
                  />
                </fieldset>
                {/* Seuls les récapitulatifs de mission et leurs avenants désignent un
                    intervenant : le filtre ne retient qu'eux. */}
                <FiltreIntervenant
                  valeur={saisie.intervenant}
                  onValeurChange={(valeur) => liste.definirFiltre("intervenant", valeur)}
                  aide="Ne retient que les documents rattachés à un intervenant (récapitulatifs de mission et avenants)."
                />
              </FiltresReplies>
            </>
          }
          filtresActifs={nombreFiltres}
          onReinitialiser={liste.reinitialiserFiltres}
          compteur={page.compteur}
        >
          {!colonnes.mobile && <DataTableViewOptions table={table} />}
        </DataTableToolbar>

        <ContexteListe.Provider value={contexteListe}>
          <DataTable
            table={table}
            libelle="Documents"
            requete={documents}
            lignesChargement={Math.min(liste.limit, 10)}
            vide={vide}
            unite={UNITE}
            onActiverLigne={ouvrir}
          />
        </ContexteListe.Provider>

        {page.pagination && <DataTablePagination {...page.pagination} />}
      </div>

      <TiroirDocument
        document={tiroir.element}
        ouvert={tiroir.ouvert}
        onOuvertChange={tiroir.onOuvertChange}
        actions={actions}
        onOuvrirDocument={ouvrir}
      />

      {importDialogue.monte && (
        <DialogueImport
          key={importDialogue.cle}
          ouvert={importDialogue.ouvert}
          onOuvertChange={importDialogue.onOuvertChange}
          types={typesImport}
          etude={etudeFiltre.data ?? null}
          onImporte={(document) => {
            actions.annoncer({
              ton: "success",
              message: `« ${document.nom_fichier} » est importé dans l'étude ${libelleEtude(document.etude_numero, document.etude_id)}.`,
            });
            ouvrir(document);
          }}
        />
      )}

      {actions.dialogues}
    </PageContainer>
  );
}
