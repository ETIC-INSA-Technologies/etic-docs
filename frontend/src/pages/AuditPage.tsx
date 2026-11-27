import {
  DataTable,
  DataTableCellLink,
  DataTableColumnHeader,
  DataTablePagination,
  DataTableSelectFilter,
  DataTableToolbar,
  DataTableViewOptions,
  EmptyState,
  EmptyValue,
  FilteredEmptyState,
  FormField,
  Input,
  NO_AUTOFILL,
  PageContainer,
  PageHeader,
  SearchSelect,
  correspondance,
  createDataTableColumnHelper,
  formaterDateHeure,
  useColumnPrefs,
  useDataTable,
  useDebouncedSearch,
  useDocumentTitle,
  useServerPagination,
  useServerSorting,
} from "@etic-insa/ui";
import type { ReactNode } from "react";
import { ChampActeur } from "../components/journal/ChampActeur";
import { Acteur, Cible, LibelleIdentifiant } from "../components/journal/presentation";
import { TiroirEvenement } from "../components/journal/TiroirEvenement";
import { useActeursAudit, useAudit } from "../hooks/useAudit";
import { idTexte, useParametresListe, useTiroirListe } from "../hooks/useParametresListe";
import { acteurDesigne, cleActeur, filtreActeur } from "../lib/acteursAudit";
import { creerContexteCellules } from "../lib/contexteCellules";
import { ACTIONS_AUDIT, TYPES_CIBLE_AUDIT } from "../lib/libelles";
import type { EvenementAudit, ParamsAudit, TriAudit } from "../types/api";

/** Colonnes triables, telles que le contrat les accepte (`?tri=`) ; pas l'acteur : affiché par
 *  son nom, il ne se trierait que par son identifiant, dans un ordre illisible. */
const CLES_TRI: readonly TriAudit[] = ["horodatage", "action", "cible_type", "cible_id"];

/** Les filtres du contrat (`GET /api/v1/audit`) portés tels quels par l'URL, tous
 *  combinables : un filtre inventé côté front serait ignoré par le serveur sans le moindre
 *  signal. L'auteur a son propre paramètre (`?acteur=`, `filtreActeur`). */
const CHAMPS_FILTRE = [
  "action",
  "cible_type",
  "cible_id",
  "correlation_id",
] as const satisfies readonly (keyof ParamsAudit)[];
type ChampFiltre = (typeof CHAMPS_FILTRE)[number];

/** Ceux repliés dans « Plus de filtres » ; l'action et l'auteur restent en vue. */
const CHAMPS_SECONDAIRES: readonly ChampFiltre[] = ["cible_type", "cible_id", "correlation_id"];

const UNITE = { singulier: "événement", pluriel: "événements" };
const AUCUN: EvenementAudit[] = [];

interface ActionAudit {
  action: string;
  libelle: string;
}

/** La page ouvre le détail d'une ligne : les cellules le lisent par le contexte. */
const [FournisseurOuvrir, useOuvrir] =
  creerContexteCellules<(evenement: EvenementAudit) => void>("la liste du journal");

function TitreLigne({ evenement }: { evenement: EvenementAudit }) {
  const ouvrir = useOuvrir();
  return (
    <DataTableCellLink onClick={() => ouvrir(evenement)}>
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
    header: "Auteur",
    enableSorting: false,
    meta: { libelle: "Auteur" },
    cell: ({ row }) => <Acteur evenement={row.original} />,
  }),
  aide.accessor("cible_type", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Cible" />,
    meta: { libelle: "Cible" },
    cell: ({ row }) => <Cible evenement={row.original} dansCellule />,
  }),
  aide.accessor("correlation_id", {
    header: "Corrélation",
    enableSorting: false,
    cell: ({ row }) =>
      row.original.correlation_id ? (
        <span className="font-mono text-xs">{row.original.correlation_id}</span>
      ) : (
        <EmptyValue />
      ),
  }),
]);

const COLONNES_REGLABLES = ["acteur_id", "cible_type", "correlation_id"];
// La corrélation est dans le détail : à la demande en colonne.
const VISIBLES_PAR_DEFAUT = ["acteur_id", "cible_type"];

/** Actions proposées au filtre : celles dont le libellé (ou le code) contient la saisie. */
function rechercherActions(texte: string): Promise<ActionAudit[]> {
  const correspond = correspondance(texte);
  return Promise.resolve(ACTIONS_AUDIT.filter((a) => correspond(a.libelle, a.action)));
}

/** Champ texte d'un filtre, recopié dans l'URL après une pause de frappe : un identifiant
 *  tapé en entier ne déclenche qu'une requête. Le panneau « Plus de filtres » refermé avant la fin
 *  de la pause démonte le champ : la saisie en attente est alors recopiée aussitôt. */
function FiltreTexte({
  libelle,
  valeurUrl,
  onDefinir,
}: {
  libelle: ReactNode;
  valeurUrl: string;
  onDefinir: (valeur: string) => void;
}) {
  const [saisie, setSaisie] = useDebouncedSearch(valeurUrl, onDefinir, {
    recopierAuDemontage: true,
  });
  return (
    <FormField libelle={libelle}>
      <Input
        value={saisie}
        spellCheck={false}
        {...NO_AUTOFILL}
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
 * L'action se choisit par son libellé, l'auteur par son nom ; les filtres techniques (cible,
 * corrélation) sont repliés dans « Plus de filtres » (R18). Le détail d'un événement s'ouvre
 * dans un tiroir (`?evenement=`).
 */
export function AuditPage() {
  useDocumentTitle("Journal | ETIC Docs");
  const liste = useParametresListe(CLES_TRI, {
    tri: "horodatage",
    sens: "desc",
    limite: 50,
    tiroir: "evenement",
  });
  const { params } = liste;

  const valeurs = Object.fromEntries(
    CHAMPS_FILTRE.map((champ) => [champ, params.get(champ) ?? ""]),
  ) as Record<ChampFiltre, string>;
  const acteur = params.get("acteur") ?? "";
  const filtres: ParamsAudit = {
    ...Object.fromEntries(CHAMPS_FILTRE.map((champ) => [champ, valeurs[champ] || undefined])),
    ...filtreActeur(acteur),
    ...liste.requete,
  };
  const nombreFiltres =
    CHAMPS_FILTRE.filter((champ) => valeurs[champ] !== "").length + (acteur !== "" ? 1 : 0);
  const filtresSecondaires = CHAMPS_SECONDAIRES.filter((champ) => valeurs[champ] !== "").length;

  const evenements = useAudit(filtres);
  const page = useServerPagination({ ...liste.pagination, requete: evenements, unite: UNITE });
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

  // L'auteur de l'URL se nomme par la liste des auteurs, lue seulement s'il y en a un.
  const acteurs = useActeursAudit({ actif: acteur !== "" });
  const acteurChoisi = acteurDesigne(acteur, acteurs.data);

  const prefs = useColumnPrefs({
    cle: "journal:liste",
    colonnes: COLONNES_REGLABLES,
    visiblesParDefaut: VISIBLES_PAR_DEFAUT,
    fixesEnTete: ["horodatage", "action"],
    // Sur téléphone, la date et l'action suffisent à choisir l'événement : le tiroir dit le
    // reste.
    mobile: [],
  });
  const table = useDataTable({
    donnees: items,
    colonnes: COLONNES,
    idLigne: idTexte,
    ...useServerSorting(liste),
    ...prefs.optionsTableau,
  });

  // Événement ouvert : celui de la page, ou le dernier ouvert — un changement de tri ou de
  // page derrière le tiroir ne le fait pas disparaître. Un lien vers un événement hors de la
  // page affichée le dit introuvable (aucune route ne lit un événement seul).
  const tiroir = useTiroirListe(liste.tiroir, evenements);
  const { ouvrir } = tiroir;

  let vide: ReactNode;
  if (nombreFiltres > 0) {
    vide = (
      <FilteredEmptyState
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
      <PageHeader
        titre="Journal"
        description="Actions effectuées dans ETIC Docs, par qui et quand."
        className="min-h-9"
      />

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
              <ChampActeur
                aria-label="Auteur"
                placeholder="Auteur"
                className="w-full sm:w-64"
                valeur={acteurChoisi}
                onValeurChange={(choisi) =>
                  liste.definirFiltre("acteur", choisi ? cleActeur(choisi) : "")
                }
              />
            </>
          }
          filtresSecondaires={
            <>
              <DataTableSelectFilter
                libelle="Type de cible"
                libelleTous="Toutes les cibles"
                className="w-full"
                valeur={valeurs.cible_type || null}
                onValeurChange={(valeur) => liste.definirFiltre("cible_type", valeur ?? "")}
                options={TYPES_CIBLE_AUDIT}
              />
              <FiltreTexte
                libelle={<LibelleIdentifiant quoi="cible" />}
                valeurUrl={valeurs.cible_id}
                onDefinir={(valeur) => liste.definirFiltre("cible_id", valeur)}
              />
              <FiltreTexte
                libelle={<LibelleIdentifiant quoi="correlation" />}
                valeurUrl={valeurs.correlation_id}
                onDefinir={(valeur) => liste.definirFiltre("correlation_id", valeur)}
              />
            </>
          }
          filtresSecondairesActifs={filtresSecondaires}
          filtresActifs={nombreFiltres}
          onReinitialiser={liste.reinitialiserFiltres}
          compteur={page.compteur}
        >
          <DataTableViewOptions table={table} />
        </DataTableToolbar>

        <FournisseurOuvrir value={ouvrir}>
          <DataTable
            table={table}
            libelle="Journal"
            requete={evenements}
            lignesChargement={10}
            vide={vide}
            unite={UNITE}
            onActiverLigne={ouvrir}
          />
        </FournisseurOuvrir>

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
