import { useCallback, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Badge,
  Button,
  DataTable,
  DataTableToolbar,
  createDataTableColumnHelper,
  dataTableActionsColumn,
  useDataTable,
  useDetailSheet,
  useFreshDialog,
} from "@etic-insa/ui";
import { UploadIcon } from "lucide-react";
import { useDocumentsEtude } from "../../hooks/useDocuments";
import { idTexte } from "../../hooks/useParametresListe";
import { useTypesDocument } from "../../hooks/useTypesDocument";
import { ordonnerAvecAvenants, type LigneAvenant } from "../../lib/avenants";
import { PARAM_DOCUMENT } from "../../lib/etudes";
import type { Document, Etude } from "../../types/api";
import {
  ActionsLigneDocument,
  FournisseurListeDocuments,
  annonceImport,
  useGestesListeDocuments,
} from "../documents/actionsDocument";
import { AnnonceDocument } from "../documents/AnnonceDocument";
import { CelluleStatutDocument } from "../documents/BadgeStatutDocument";
import {
  CelluleAuteur,
  CelluleDocument,
  CelluleTypeDocument,
} from "../documents/CelluleDocument";
import { DialogueImport } from "../documents/DialogueImport";
import { TiroirDocument } from "../documents/TiroirDocument";

const AUCUNE: LigneAvenant[] = [];
const UNITE = { singulier: "document", pluriel: "documents" };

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
    cell: ({ row }) => <CelluleStatutDocument document={row.original.document} />,
  }),
  aide.display({
    id: "auteur",
    header: "Ajouté par",
    meta: { libelle: "Ajouté par" },
    cell: ({ row }) => <CelluleAuteur document={row.original.document} />,
  }),
  dataTableActionsColumn<LigneAvenant>({
    toujoursVisibles: true,
    actions: ({ document }) => <ActionsLigneDocument document={document} />,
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
  const definirDocument = useCallback(
    (id: string | null) =>
      setParametres(
        (avant) => {
          const suivant = new URLSearchParams(avant);
          if (id === null) suivant.delete(PARAM_DOCUMENT);
          else suivant.set(PARAM_DOCUMENT, id);
          return suivant;
        },
        { replace: true },
      ),
    [setParametres],
  );
  // Onglet masqué : aucun document n'y est ouvert.
  const idOuvert = actif ? parametres.get(PARAM_DOCUMENT) : null;
  // Un document tout juste importé ou généré n'est pas encore dans la liste relue : il se
  // charge, il n'est pas introuvable, tant qu'elle se relit.
  const tiroir = useDetailSheet({
    id: idOuvert,
    elements: documents.data?.items,
    idElement: idTexte,
    enChargement: documents.isPending || documents.isFetching,
    onIdChange: definirDocument,
  });
  const { ouvrir, fermer } = tiroir;
  const { actions, contexte } = useGestesListeDocuments({ idOuvert, ouvrir, fermer });

  const lignes = useMemo(
    () => (documents.data ? ordonnerAvecAvenants(documents.data.items) : AUCUNE),
    [documents.data],
  );
  const table = useDataTable({
    donnees: lignes,
    colonnes: COLONNES,
    idLigne: ({ document }) => idTexte(document),
  });

  const importDialogue = useFreshDialog(demandesImport);

  return (
    <div className="flex flex-col gap-4">
      <DataTableToolbar compteur={{ table, unite: UNITE }}>
        <Button variant="outline" onClick={importDialogue.ouvrir}>
          <UploadIcon data-icon="inline-start" />
          Importer
        </Button>
      </DataTableToolbar>

      <AnnonceDocument actions={actions} />

      <FournisseurListeDocuments value={contexte}>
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
      </FournisseurListeDocuments>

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
            actions.annoncer(annonceImport(document));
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
