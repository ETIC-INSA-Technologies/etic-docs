/**
 * Les gestes sur les documents d'une page (liste des documents, documents d'une étude, tiroir) :
 * un seul jeu de dialogues de confirmation, un seul export PDF en cours et un seul retour de
 * réussite ou d'échec. La liste des gestes proposés est dans `gestesDocument.ts`, le retour
 * s'affiche par `AnnonceDocument`.
 */
import { useCallback, useMemo, useState, type ReactNode } from "react";
import { useExporterPdf } from "../../hooks/useGeneration";
import { idTexte } from "../../hooks/useParametresListe";
import { creerContexteCellules } from "../../lib/contexteCellules";
import { basculer } from "../../lib/ensembles";
import { libelleEtude } from "../../lib/etudes";
import type { ActionSignature, Document, StatutDocument } from "../../types/api";
import { DialogueLivrable } from "./DialogueLivrable";
import { DialogueRenommage } from "./DialogueRenommage";
import { DialogueSignature } from "./DialogueSignature";
import { DialogueStatut } from "./DialogueStatut";
import { DialogueSuppression } from "./DialogueSuppression";
import { MenuLigneDocument } from "./MenuLigneDocument";

/** Un geste qui demande confirmation, sur le document tel qu'il était affiché. */
export type DemandeDocument =
  | { action: "statut"; document: Document; vers: StatutDocument }
  | { action: "signature"; document: Document; signature: ActionSignature }
  | { action: "livrable"; document: Document }
  | { action: "renommer"; document: Document }
  | { action: "supprimer"; document: Document };

/** Retour du dernier geste : réussite, attente (export) ou échec. */
export interface Annonce {
  ton: "success" | "info" | "destructive";
  message: string;
  erreur?: unknown;
  lien?: { href: string; libelle: string };
}

/** Ce que lisent les gestes d'une ligne ou du tiroir : des fonctions stables et l'export en
 *  cours. */
export type GestesActions = Pick<ActionsDocument, "demander" | "exporterPdf" | "exportsEnCours">;

export interface ActionsDocument {
  /** Ouvre la confirmation du geste. */
  demander: (demande: DemandeDocument) => void;
  /** GEN-05 — exporte en PDF un document généré, sans confirmation : le PDF précédent part à
   *  la corbeille du Drive. L'attente puis l'issue passent par `annonce`. */
  exporterPdf: (document: Document) => void;
  /** Documents dont l'export est en cours. */
  exportsEnCours: ReadonlySet<number>;
  annonce: Annonce | null;
  annoncer: (annonce: Annonce | null) => void;
  /** Les dialogues de confirmation : à rendre une fois dans la page. */
  dialogues: ReactNode;
}

/**
 * Gestes sur les documents d'une page : la demande ouverte, l'export en cours et le retour du
 * dernier geste. `onSupprime` : le document vient d'être supprimé (fermer son tiroir).
 */
export function useActionsDocument({
  onSupprime,
}: { onSupprime?: (document: Document) => void } = {}): ActionsDocument {
  // Chaque demande remonte son dialogue (`numero`) : saisie et erreur d'une demande précédente
  // ne survivent pas. Le dialogue fermé reste monté, le temps de son animation.
  const [courante, setCourante] = useState<{ demande: DemandeDocument; numero: number } | null>(
    null,
  );
  const [ouvert, setOuvert] = useState(false);
  const [annonce, annoncer] = useState<Annonce | null>(null);
  const [exportsEnCours, setExportsEnCours] = useState<ReadonlySet<number>>(new Set());

  // Stables : les lignes d'un tableau les lisent par un contexte, et ne se redessinent pas
  // pour autant à chaque rendu de la page.
  const demander = useCallback((demande: DemandeDocument) => {
    annoncer(null);
    setCourante((avant) => ({ demande, numero: (avant?.numero ?? 0) + 1 }));
    setOuvert(true);
  }, []);

  // `mutateAsync` et non `mutate` : deux exports lancés l'un après l'autre ont chacun leur
  // issue (les rappels de `mutate` ne valent que pour le dernier appel).
  const { mutateAsync: exporter } = useExporterPdf();
  const exporterPdf = useCallback(
    (document: Document) => {
      const { id, nom_fichier: nom } = document;
      setExportsEnCours((avant) => basculer(avant, id, true));
      annoncer({ ton: "info", message: `Export en PDF de « ${nom} »…` });
      exporter(id).then(
        (exporte) =>
          annoncer({
            ton: "success",
            message: `Le PDF de « ${nom} » est exporté.`,
            lien: exporte.lien_pdf
              ? { href: exporte.lien_pdf, libelle: "Ouvrir le PDF" }
              : undefined,
          }),
        (erreur: unknown) =>
          annoncer({
            ton: "destructive",
            message: `L'export en PDF de « ${nom} » a échoué.`,
            erreur,
          }),
      ).finally(() => setExportsEnCours((avant) => basculer(avant, id, false)));
    },
    [exporter],
  );

  let dialogues: ReactNode = null;
  if (courante) {
    const { demande, numero } = courante;
    const commun = {
      document: demande.document,
      ouvert,
      onOuvertChange: setOuvert,
      onReussite: (message: string) => {
        annoncer({ ton: "success", message });
        if (demande.action === "supprimer") onSupprime?.(demande.document);
      },
    };
    if (demande.action === "statut") {
      dialogues = <DialogueStatut key={numero} {...commun} vers={demande.vers} />;
    } else if (demande.action === "signature") {
      dialogues = <DialogueSignature key={numero} {...commun} action={demande.signature} />;
    } else if (demande.action === "livrable") {
      dialogues = <DialogueLivrable key={numero} {...commun} />;
    } else if (demande.action === "renommer") {
      dialogues = <DialogueRenommage key={numero} {...commun} />;
    } else {
      dialogues = <DialogueSuppression key={numero} {...commun} />;
    }
  }

  return { demander, exporterPdf, exportsEnCours, annonce, annoncer, dialogues };
}

/** Ce que les cellules d'une liste de documents lisent de leur page. */
interface ContexteListeDocuments {
  actions: GestesActions;
  ouvrir: (document: Document) => void;
}

/** `FournisseurListeDocuments` : à poser autour du tableau, avec le `contexte` de
 *  `useGestesListeDocuments`. */
const [FournisseurListeDocuments, useContexteListe] =
  creerContexteCellules<ContexteListeDocuments>("la liste des documents");
export { FournisseurListeDocuments };

/** Menu « … » d'une ligne de document, dans une liste posée sous `FournisseurListeDocuments`. */
export function ActionsLigneDocument({ document }: { document: Document }) {
  const { actions, ouvrir } = useContexteListe();
  return <MenuLigneDocument document={document} actions={actions} onVoirDetail={ouvrir} />;
}

/**
 * Gestes d'une liste de documents dont le détail s'ouvre dans un tiroir (liste des documents,
 * onglet Documents d'une étude) : supprimer le document ouvert ferme son tiroir. Rend les
 * gestes et le contexte des cellules, stable tant que les gestes et `ouvrir` le sont.
 */
export function useGestesListeDocuments({
  idOuvert,
  ouvrir,
  fermer,
}: {
  idOuvert: string | null;
  ouvrir: (document: Document) => void;
  fermer: () => void;
}): { actions: ActionsDocument; contexte: ContexteListeDocuments } {
  const actions = useActionsDocument({
    onSupprime: (document) => {
      if (idTexte(document) === idOuvert) fermer();
    },
  });
  const { demander, exporterPdf, exportsEnCours } = actions;
  const contexte = useMemo(
    () => ({ actions: { demander, exporterPdf, exportsEnCours }, ouvrir }),
    [demander, exporterPdf, exportsEnCours, ouvrir],
  );
  return { actions, contexte };
}

/** Le retour d'un import réussi. */
export function annonceImport(document: Document): Annonce {
  return {
    ton: "success",
    message: `« ${document.nom_fichier} » est importé dans l'étude ${libelleEtude(document.etude_numero, document.etude_id)}.`,
  };
}
