import { createContext, useCallback, useContext, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Badge,
  Button,
  DataTable,
  DataTableToolbar,
  createDataTableColumnHelper,
  dataTableActionsColumn,
  useDataTable,
} from "@etic-insa/ui";
import { UploadIcon } from "lucide-react";
import { useDialogueNeuf } from "../../hooks/useDialogueNeuf";
import { useDocumentsEtude } from "../../hooks/useDocuments";
import { useTiroirUrl } from "../../hooks/useTiroirUrl";
import { useTypesDocument } from "../../hooks/useTypesDocument";
import { ordonnerAvecAvenants, type LigneAvenant } from "../../lib/avenants";
import { PARAM_DOCUMENT, libelleEtude } from "../../lib/etudes";
import type { Document, Etude } from "../../types/api";
import { useActionsDocument, type GestesActions } from "../documents/actionsDocument";
import { AnnonceDocument } from "../documents/AnnonceDocument";
import { BadgeStatutDocument } from "../documents/BadgeStatutDocument";
import {
  CelluleAuteur,
  CelluleDocument,
  CelluleTypeDocument,
} from "../documents/CelluleDocument";
import { DialogueImport } from "../documents/DialogueImport";
import { MenuLigneDocument } from "../documents/MenuLigneDocument";
import { TiroirDocument } from "../documents/TiroirDocument";

const AUCUNE: LigneAvenant[] = [];
const UNITE = { singulier: "document", pluriel: "documents" };
/** Onglet masqué : aucun document n'y est ouvert. */
const SANS_PARAMETRES = new URLSearchParams();

/** Ce que les cellules lisent de l'onglet : les colonnes sont déclarées hors du composant. */
const ContexteListe = createContext<{
  actions: GestesActions;
  ouvrir: (document: Document) => void;
} | null>(null);

function ActionsLigne({ document }: { document: Document }) {
  const contexte = useContext(ContexteListe);
  if (!contexte) throw new Error("Ligne des documents de l'étude hors de son onglet.");
  return (
    <MenuLigneDocument
      document={document}
      actions={contexte.actions}
      onVoirDetail={contexte.ouvrir}
    />
  );
}

const aide = createDataTableColumnHelper<LigneAvenant>();

const COLONNES = aide.columns([
  aide.display({
    id: "document",
    header: "Document",
    meta: { libelle: "Document" },
    cell: ({ row }) => {
      const { document, rang } = row.original;
      return (
        // Un avenant se range sous son document d'origine, en retrait, avec son rang.
        <span className={`flex items-start gap-2 ${rang ? "pl-6" : ""}`}>
          {rang && <Badge variant="outline">{rang}</Badge>}
          <CelluleDocument document={document} />
        </span>
      );
    },
  }),
  aide.display({
    id: "type",
    header: "Type",
    meta: { libelle: "Type" },
    cell: ({ row }) => <CelluleTypeDocument document={row.original.document} />,
  }),
  aide.display({
    id: "statut",
    header: "Statut",
    meta: { libelle: "Statut" },
    cell: ({ row }) => <BadgeStatutDocument document={row.original.document} />,
  }),
  aide.display({
    id: "auteur",
    header: "Ajouté par",
    meta: { libelle: "Ajouté par" },
    cell: ({ row }) => <CelluleAuteur document={row.original.document} />,
  }),
  dataTableActionsColumn<LigneAvenant>({
    toujoursVisibles: true,
    actions: ({ document }) => <ActionsLigne document={document} />,
  }),
]);

/**
 * Onglet « Documents » de la fiche : les documents de l'étude, chacun suivi de ses avenants
 * (§5.3). Le titre ouvre le fichier sur le Drive ; la ligne (ou « Voir le détail ») ouvre le
 * tiroir du document, adressé par `?document=<id>` (R4) — l'adresse du retour de la
 * génération ; ses actions sont dans son « … ». Rien n'est lu tant que l'onglet n'a pas été
 * affiché (`actif`).
 *
 * `demandesImport` : chaque incrément (un geste de la fiche) ouvre l'import.
 */
export function DocumentsEtude({
  etude,
  actif,
  demandesImport,
}: {
  etude: Etude;
  actif: boolean;
  demandesImport: number;
}) {
  const [lu, setLu] = useState(actif);
  if (actif && !lu) setLu(true);
  const documents = useDocumentsEtude(lu ? etude.id : null);

  const [parametres, setParametres] = useSearchParams();
  const definirVue = useCallback(
    (cle: string, valeur: string | null) =>
      setParametres(
        (avant) => {
          const suivant = new URLSearchParams(avant);
          if (valeur === null) suivant.delete(cle);
          else suivant.set(cle, valeur);
          return suivant;
        },
        { replace: true },
      ),
    [setParametres],
  );
  // Un document tout juste importé ou généré n'est pas encore dans la liste relue : il se
  // charge, il n'est pas introuvable, tant qu'elle se relit.
  const tiroir = useTiroirUrl(
    { params: actif ? parametres : SANS_PARAMETRES, definirVue },
    PARAM_DOCUMENT,
    {
      data: documents.data,
      isSuccess: documents.isSuccess && !documents.isFetching,
      isError: documents.isError && !documents.isFetching,
    },
  );
  const { idOuvert, ouvrir, fermer } = tiroir;

  const actions = useActionsDocument({
    onSupprime: (document) => {
      if (document.id === idOuvert) fermer();
    },
  });
  const { demander, exporterPdf, exportsEnCours } = actions;
  const contexte = useMemo(
    () => ({ actions: { demander, exporterPdf, exportsEnCours }, ouvrir }),
    [demander, exporterPdf, exportsEnCours, ouvrir],
  );

  const lignes = useMemo(
    () => (documents.data ? ordonnerAvecAvenants(documents.data.items) : AUCUNE),
    [documents.data],
  );
  const table = useDataTable({
    donnees: lignes,
    colonnes: COLONNES,
    idLigne: ({ document }) => String(document.id),
  });

  const importDialogue = useDialogueNeuf(demandesImport);

  return (
    <div className="flex flex-col gap-4">
      <DataTableToolbar compteur={{ table, unite: UNITE }}>
        <Button variant="outline" onClick={importDialogue.ouvrir}>
          <UploadIcon data-icon="inline-start" />
          Importer
        </Button>
      </DataTableToolbar>

      <AnnonceDocument actions={actions} />

      <ContexteListe.Provider value={contexte}>
        <DataTable
          table={table}
          libelle="Documents de l'étude"
          requete={documents}
          enChargement={documents.isPending}
          lignesChargement={3}
          vide="Aucun document&nbsp;: « Nouveau document » en génère un, « Importer » en ajoute un existant."
          unite={UNITE}
          onActiverLigne={({ document }) => ouvrir(document)}
        />
      </ContexteListe.Provider>

      <TiroirDocument
        document={tiroir.element}
        ouvert={tiroir.ouvert}
        onOuvertChange={tiroir.onOuvertChange}
        actions={actions}
        onOuvrirDocument={ouvrir}
      />
      {actions.dialogues}
      {importDialogue.monte && (
        <ImportEtude
          key={importDialogue.cle}
          etude={etude}
          ouvert={importDialogue.ouvert}
          onOuvertChange={importDialogue.onOuvertChange}
          onImporte={(document) => {
            actions.annoncer({
              ton: "success",
              message: `« ${document.nom_fichier} » est importé dans l'étude ${libelleEtude(document.etude_numero, document.etude_id)}.`,
            });
            // L'étude reste modifiable dans le dialogue : un document importé ailleurs n'est
            // pas de cette liste.
            if (document.etude_id === etude.id) ouvrir(document);
          }}
        />
      )}
    </div>
  );
}

/** L'import d'un document dans l'étude, préremplie : les types ne sont lus qu'à la première
 *  ouverture. */
function ImportEtude({
  etude,
  ouvert,
  onOuvertChange,
  onImporte,
}: {
  etude: Etude;
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
  onImporte: (document: Document) => void;
}) {
  const types = useTypesDocument({ nonArchives: true });
  return (
    <DialogueImport
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      types={types.data ?? []}
      etude={etude}
      onImporte={onImporte}
    />
  );
}
