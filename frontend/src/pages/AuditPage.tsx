import {
  DataTable,
  DataTableCellLink,
  DataTableColumnHeader,
  DataTablePagination,
  DataTableSelectFilter,
  DataTableToolbar,
  DataTableViewOptions,
  EmptyState,
  FormField,
  Input,
  PageContainer,
  PageHeader,
  SearchSelect,
  correspondance,
  createDataTableColumnHelper,
  formaterDateHeure,
  useColumnPrefs,
  useDataTable,
  useDocumentTitle,
} from "@etic-insa/ui";
import { createContext, useContext, type ReactNode } from "react";
import { FiltresReplies } from "../components/FiltresReplies";
import { VideFiltres } from "../components/VideFiltres";
import { TYPES_CIBLE } from "../components/journal/cibles";
import { Acteur, Cible } from "../components/journal/presentation";
import { TiroirEvenement } from "../components/journal/TiroirEvenement";
import { useAudit } from "../hooks/useAudit";
import { useColonnesAffichees } from "../hooks/useColonnesAffichees";
import { useParametresListe, usePageListe } from "../hooks/useParametresListe";
import { useTriTableau } from "../hooks/useTriTableau";
import { useRechercheUrl } from "../hooks/useRechercheUrl";
import { useTiroirUrl } from "../hooks/useTiroirUrl";
import { ACTIONS_AUDIT } from "../lib/libelles";
import type { EvenementAudit, ParamsAudit, TriAudit } from "../types/api";

/** Colonnes triables, telles que le contrat les accepte (`?tri=`). */
const CLES_TRI: readonly TriAudit[] = ["horodatage", "acteur_id", "action", "cible_type", "cible_id"];

/** Les filtres du contrat (`GET /api/v1/audit`), tous combinables : un filtre inventé côté
 *  front serait ignoré par le serveur sans le moindre signal. */
const CHAMPS_FILTRE = [
  "action",
  "cible_type",
  "cible_id",
  "acteur_id",
  "correlation_id",
] as const satisfies readonly (keyof ParamsAudit)[];
type ChampFiltre = (typeof CHAMPS_FILTRE)[number];

const UNITE = { singulier: "événement", pluriel: "événements" };
const AUCUN: EvenementAudit[] = [];

interface ActionAudit {
  action: string;
  libelle: string;
}

/** La page ouvre le détail d'une ligne : les cellules le lisent par le contexte. */
const ContexteOuvrir = createContext<((evenement: EvenementAudit) => void) | null>(null);

function TitreLigne({ evenement }: { evenement: EvenementAudit }) {
  const ouvrir = useContext(ContexteOuvrir);
  return (
    <DataTableCellLink onClick={() => ouvrir?.(evenement)}>
      {evenement.action_libelle}
    </DataTableCellLink>
  );
}

const aide = createDataTableColumnHelper<EvenementAudit>();

const COLONNES = aide.columns([
  aide.accessor("horodatage", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Date" />,
    meta: { libelle: "Date" },
    enableHiding: false,
    cell: ({ row }) => (
      <span className="whitespace-nowrap tabular-nums">
        {formaterDateHeure(row.original.horodatage)}
      </span>
    ),
  }),
  aide.accessor("action", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Action" />,
    meta: { libelle: "Action" },
    enableHiding: false,
    cell: ({ row }) => <TitreLigne evenement={row.original} />,
  }),
  aide.accessor("acteur_id", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Acteur" />,
    meta: { libelle: "Acteur" },
    cell: ({ row }) => <Acteur evenement={row.original} />,
  }),
  aide.accessor("cible_type", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Cible" />,
    meta: { libelle: "Cible" },
    cell: ({ row }) => <Cible evenement={row.original} />,
  }),
  aide.accessor("correlation_id", {
    header: "Corrélation",
    enableSorting: false,
    cell: ({ row }) => (
      <span className="font-mono text-xs">{row.original.correlation_id ?? "—"}</span>
    ),
  }),
]);

const COLONNES_REGLABLES = ["acteur_id", "cible_type", "correlation_id"];
// La corrélation est dans le détail : à la demande en colonne.
const VISIBLES_PAR_DEFAUT = ["acteur_id", "cible_type"];
const AUCUNE_COLONNE: readonly string[] = [];

/** Actions proposées au filtre : celles dont le libellé (ou le code) contient la saisie. */
function rechercherActions(texte: string): Promise<ActionAudit[]> {
  const correspond = correspondance(texte);
  return Promise.resolve(ACTIONS_AUDIT.filter((a) => correspond(a.libelle, a.action)));
}

/** Champ texte d'un filtre, recopié dans l'URL après une pause de frappe : un identifiant
 *  tapé en entier ne déclenche qu'une requête. Le popover « Filtres » refermé avant la fin
 *  de la pause démonte le champ : la saisie en attente est alors recopiée aussitôt. */
function FiltreTexte({
  libelle,
  valeurUrl,
  onDefinir,
}: {
  libelle: string;
  valeurUrl: string;
  onDefinir: (valeur: string) => void;
}) {
  const [saisie, setSaisie] = useRechercheUrl(valeurUrl, onDefinir, { recopierAuDemontage: true });
  return (
    <FormField libelle={libelle}>
      <Input
        value={saisie}
        spellCheck={false}
        autoComplete="off"
        className="font-mono"
        onChange={(e) => setSaisie(e.target.value)}
      />
    </FormField>
  );
}

/**
 * Journal (NFR-04), consultation en LECTURE SEULE : l'API n'expose aucune écriture et le rôle
 * PostgreSQL de l'application n'a que INSERT/SELECT sur `evenements_audit` (DATABASE.md §9).
 * Ne pas ajouter de bouton « supprimer » ou « éditer ».
 *
 * L'action se choisit par son libellé ; les filtres techniques (cible, acteur, corrélation)
 * sont repliés dans « Filtres » (R18). Le détail d'un événement s'ouvre dans un tiroir
 * (`?evenement=`).
 */
export function AuditPage() {
  useDocumentTitle("Journal | ETIC Docs");
  const liste = useParametresListe(CLES_TRI, {
    tri: "horodatage",
    sens: "desc",
    limit: 50,
    vue: ["evenement"],
  });
  const { params } = liste;

  const valeurs = Object.fromEntries(
    CHAMPS_FILTRE.map((champ) => [champ, params.get(champ) ?? ""]),
  ) as Record<ChampFiltre, string>;
  const filtres: ParamsAudit = {
    ...Object.fromEntries(CHAMPS_FILTRE.map((champ) => [champ, valeurs[champ] || undefined])),
    ...liste.requete,
  };
  const nombreFiltres = CHAMPS_FILTRE.filter((champ) => valeurs[champ] !== "").length;
  const filtresReplies = nombreFiltres - (valeurs.action !== "" ? 1 : 0);

  const evenements = useAudit(filtres);
  const page = usePageListe(liste, evenements, UNITE);
  const items = evenements.data?.items ?? AUCUN;

  // Une action de l'URL hors du vocabulaire (lien ancien) reste affichée par son code : le
  // filtre ne doit pas sembler retiré pendant qu'il filtre.
  const actionChoisie: ActionAudit | null =
    valeurs.action === ""
      ? null
      : (ACTIONS_AUDIT.find((a) => a.action === valeurs.action) ?? {
          action: valeurs.action,
          libelle: valeurs.action,
        });

  const prefs = useColumnPrefs({
    cle: "journal:liste",
    colonnes: COLONNES_REGLABLES,
    visiblesParDefaut: VISIBLES_PAR_DEFAUT,
    fixesEnTete: ["horodatage", "action"],
  });
  // Sur téléphone, la date et l'action suffisent à choisir l'événement : le tiroir dit le reste.
  const colonnes = useColonnesAffichees(prefs.optionsTableau, { gardeesMobile: AUCUNE_COLONNE });
  const table = useDataTable({
    donnees: items,
    colonnes: COLONNES,
    idLigne: (evenement) => String(evenement.id),
    ...useTriTableau(liste),
    ...colonnes.options,
  });

  // Événement ouvert : celui de la page, ou le dernier ouvert — un changement de tri ou de
  // page derrière le tiroir ne le fait pas disparaître. Un lien vers un événement hors de la
  // page affichée le dit introuvable (aucune route ne lit un événement seul).
  const tiroir = useTiroirUrl(liste, "evenement", evenements);
  const { ouvrir } = tiroir;

  let vide: ReactNode;
  if (nombreFiltres > 0) {
    vide = (
      <VideFiltres
        titre="Aucun événement pour ces filtres"
        onReinitialiser={liste.reinitialiserFiltres}
      />
    );
  } else {
    vide = (
      <EmptyState
        titre="Aucun événement"
        description="Le journal se remplit dès la première action sensible&nbsp;: import, génération, édition du JSON, liage de compte…"
      />
    );
  }

  return (
    <PageContainer>
      {/* Hauteur d'un en-tête à actions : le tableau commence au même endroit dans chaque
          liste. */}
      <PageHeader titre="Journal" className="min-h-9" />

      <div className="flex flex-col gap-4">
        <DataTableToolbar
          filtres={
            <>
              <SearchSelect<ActionAudit>
                aria-label="Action"
                placeholder="Action"
                className="w-full sm:w-64"
                valeur={actionChoisie}
                onValeurChange={(choisie) => liste.definirFiltre("action", choisie?.action ?? "")}
                rechercher={rechercherActions}
                libelleElement={(a) => a.libelle}
                idElement={(a) => a.action}
                vide="Aucune action ne correspond."
                delai={0}
              />
              <FiltresReplies actifs={filtresReplies}>
                <DataTableSelectFilter
                  libelle="Type de cible"
                  libelleTous="Toutes les cibles"
                  className="w-full"
                  valeur={valeurs.cible_type || null}
                  onValeurChange={(valeur) => liste.definirFiltre("cible_type", valeur ?? "")}
                  options={TYPES_CIBLE}
                />
                <FiltreTexte
                  libelle="Identifiant de la cible"
                  valeurUrl={valeurs.cible_id}
                  onDefinir={(valeur) => liste.definirFiltre("cible_id", valeur)}
                />
                <FiltreTexte
                  libelle="Identifiant de l'acteur"
                  valeurUrl={valeurs.acteur_id}
                  onDefinir={(valeur) => liste.definirFiltre("acteur_id", valeur)}
                />
                <FiltreTexte
                  libelle="Corrélation"
                  valeurUrl={valeurs.correlation_id}
                  onDefinir={(valeur) => liste.definirFiltre("correlation_id", valeur)}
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

        <ContexteOuvrir.Provider value={ouvrir}>
          <DataTable
            table={table}
            libelle="Journal"
            requete={evenements}
            lignesChargement={10}
            vide={vide}
            unite={UNITE}
            onActiverLigne={ouvrir}
          />
        </ContexteOuvrir.Provider>

        {page.pagination && <DataTablePagination {...page.pagination} />}
      </div>

      <TiroirEvenement
        evenement={tiroir.element}
        ouvert={tiroir.ouvert}
        onOuvertChange={tiroir.onOuvertChange}
      />
    </PageContainer>
  );
}
