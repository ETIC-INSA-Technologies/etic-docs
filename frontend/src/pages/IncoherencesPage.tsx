import {
  Alert,
  AlertDescription,
  AlertTitle,
  Button,
  DataTable,
  DataTableCellLink,
  DataTableColumnHeader,
  DataTablePagination,
  DataTableToolbar,
  DataTableViewOptions,
  EmptyState,
  ErrorBanner,
  PageContainer,
  PageHeader,
  SegmentedControl,
  accorde,
  compte,
  createDataTableColumnHelper,
  formaterAnciennete,
  formaterDateHeure,
  participe,
  useColumnPrefs,
  useDataTable,
  useDocumentTitle,
} from "@etic-insa/ui";
import { CircleCheckIcon, RefreshCwIcon, TriangleAlertIcon } from "lucide-react";
import { createContext, useContext } from "react";
import { Link } from "react-router-dom";
import {
  BadgeEtatIncoherence,
  TiroirIncoherence,
} from "../components/incoherences/TiroirIncoherence";
import { useColonnesAffichees } from "../hooks/useColonnesAffichees";
import { useIncoherences, useVerifierTransactions } from "../hooks/useIncoherences";
import { useParametresListe, usePageListe } from "../hooks/useParametresListe";
import { useTiroirUrl } from "../hooks/useTiroirUrl";
import { useTriTableau } from "../hooks/useTriTableau";
import { libelleEtude } from "../lib/etudes";
import type {
  Incoherence,
  ParamsIncoherences,
  TriIncoherences,
  VerificationTransactions,
} from "../types/api";

/** Colonnes triables, telles que le contrat les accepte (`?tri=`) : ce sont aussi les
 *  identifiants des colonnes du tableau. */
const CLES_TRI: readonly TriIncoherences[] = [
  "detectee_at",
  "nature",
  "etude_numero",
  "hubspot_deal_id",
  "levee_at",
];

const UNITE = { singulier: "incohérence", pluriel: "incohérences" };
const AUCUNE: Incoherence[] = [];

type Vue = "ouvertes" | "toutes";
const VUES: { valeur: Vue; libelle: string }[] = [
  { valeur: "ouvertes", libelle: "Ouvertes" },
  { valeur: "toutes", libelle: "Toutes" },
];

/** La page ouvre le détail d'une ligne : les cellules le lisent par le contexte. */
const ContexteOuvrir = createContext<((incoherence: Incoherence) => void) | null>(null);

/** La nature, titre de la ligne qui ouvre son détail, suivie de la consigne du serveur sur
 *  une ligne : elle prend toute la place que les autres colonnes laissent, en entier au
 *  survol ; l'écart côte à côte est dans le détail (R8). */
function CelluleIncoherence({ incoherence }: { incoherence: Incoherence }) {
  const ouvrir = useContext(ContexteOuvrir);
  return (
    <div className="flex min-w-0 items-baseline gap-3">
      <DataTableCellLink className="shrink-0" onClick={() => ouvrir?.(incoherence)}>
        {incoherence.nature_libelle}
      </DataTableCellLink>
      <span
        className="hidden min-w-0 truncate text-muted-foreground sm:block"
        title={incoherence.message}
      >
        {incoherence.message}
      </span>
    </div>
  );
}

/** Un instant récent se lit en ancienneté ; la date exacte au survol. */
function CelluleAnciennete({ valeur }: { valeur: string }) {
  return (
    <time
      dateTime={valeur}
      title={formaterDateHeure(valeur)}
      className="whitespace-nowrap text-muted-foreground tabular-nums"
    >
      {formaterAnciennete(valeur, { arrondie: true })}
    </time>
  );
}

const aide = createDataTableColumnHelper<Incoherence>();

const COLONNES = aide.columns([
  aide.accessor("etude_numero", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Étude" />,
    meta: { libelle: "Étude", className: "w-24" },
    enableHiding: false,
    cell: ({ row }) =>
      row.original.etude_id ? (
        <Link
          to={`/etudes/${row.original.etude_id}`}
          className="rounded-sm font-medium tabular-nums underline-offset-4 outline-none hover:underline focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          {libelleEtude(row.original.etude_numero, row.original.etude_id)}
        </Link>
      ) : (
        <span className="text-muted-foreground">—</span>
      ),
  }),
  // `w-full max-w-0` : la colonne prend la largeur libre, et la consigne s'y tronque au lieu
  // d'élargir le tableau.
  aide.accessor("nature", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Incohérence" />,
    meta: { libelle: "Incohérence", className: "w-full max-w-0" },
    enableHiding: false,
    cell: ({ row }) => <CelluleIncoherence incoherence={row.original} />,
  }),
  aide.accessor("levee_at", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="État" />,
    meta: { libelle: "État" },
    cell: ({ row }) => <BadgeEtatIncoherence incoherence={row.original} />,
  }),
  aide.accessor("hubspot_deal_id", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Transaction" />,
    meta: { libelle: "Transaction HubSpot" },
    cell: ({ row }) => (
      <span className="font-mono text-xs text-muted-foreground">
        {row.original.hubspot_deal_id}
      </span>
    ),
  }),
  aide.accessor("verifiee_at", {
    header: "Vérifiée",
    meta: { libelle: "Vérifiée" },
    enableSorting: false,
    cell: ({ row }) => <CelluleAnciennete valeur={row.original.verifiee_at} />,
  }),
  aide.accessor("detectee_at", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Détectée" />,
    meta: { libelle: "Détectée", className: "text-right" },
    cell: ({ row }) => <CelluleAnciennete valeur={row.original.detectee_at} />,
  }),
]);

const COLONNES_REGLABLES = ["levee_at", "hubspot_deal_id", "verifiee_at", "detectee_at"];
// R8 — ce qui sert à choisir la ligne à traiter ; l'identifiant de transaction et la dernière
// vérification dans « Colonnes ».
const VISIBLES_PAR_DEFAUT = ["levee_at", "detectee_at"];
const ETAT = ["levee_at"];
const SANS_ETAT = COLONNES_REGLABLES.filter((colonne) => !ETAT.includes(colonne));
// Sur téléphone, l'étude et la nature suffisent à choisir la ligne : le tiroir dit le reste.
const GARDEES_MOBILE: readonly string[] = [];

/** Le bilan de « Vérifier les transactions » : un titre, ce qui reste à faire, son ton. */
function bilanVerification(bilan: VerificationTransactions) {
  const {
    etudes_verifiees: verifiees,
    etudes_non_verifiees: nonVerifiees,
    transactions_introuvables: introuvables,
  } = bilan;
  const titre = `${compte(verifiees, "étude")} ${participe("vérifié", verifiees, true)}`;
  const constats = [
    introuvables === 0
      ? "Toutes les transactions existent dans HubSpot."
      : `${compte(introuvables, "transaction")} ${accorde(introuvables, "introuvable")}.`,
    ...(nonVerifiees > 0
      ? [
          `${compte(nonVerifiees, "étude")} non ${participe("vérifié", nonVerifiees, true)}\xa0: HubSpot n'a pas répondu.`,
        ]
      : []),
  ];
  const ok = introuvables === 0 && nonVerifiees === 0;
  return { titre, description: constats.join(" "), ok };
}

function BilanVerification({ bilan }: { bilan: VerificationTransactions }) {
  const { titre, description, ok } = bilanVerification(bilan);
  const Icone = ok ? CircleCheckIcon : TriangleAlertIcon;
  return (
    <Alert variant={ok ? "success" : "warning"} role="status">
      <Icone />
      <AlertTitle>{titre}</AlertTitle>
      <AlertDescription>{description}</AlertDescription>
    </Alert>
  );
}

/**
 * Incohérences entre les études et leurs transactions HubSpot (cahier §5.1.1) : liste de
 * travail. On y voit ce qui est ouvert ; le détail d'une ligne (tiroir, `?incoherence=`) montre
 * l'écart côte à côte et mène à la fiche de l'étude, où elle se corrige (bloc « À traiter »).
 * Aucune correction ici : l'action vit sur la fiche.
 *
 * « Vérifier les transactions » relit la transaction de CHAQUE étude : une transaction
 * supprimée de HubSpot n'a plus de carte, et rien d'autre ne relirait son étude.
 */
export function IncoherencesPage() {
  useDocumentTitle("Incohérences | ETIC Docs");
  const liste = useParametresListe(CLES_TRI, {
    tri: "detectee_at",
    sens: "desc",
    limit: 25,
    vue: ["incoherence"],
  });
  const toutes = liste.params.get("toutes") === "1";

  const filtres: ParamsIncoherences = {
    ouvertes_seulement: !toutes,
    ...liste.requete,
  };
  const incoherences = useIncoherences(filtres);
  const page = usePageListe(liste, incoherences, UNITE, { feminin: true });
  const items = incoherences.data?.items ?? AUCUNE;
  const verification = useVerifierTransactions();

  const prefs = useColumnPrefs({
    cle: "incoherences:liste:v2",
    colonnes: COLONNES_REGLABLES,
    visiblesParDefaut: VISIBLES_PAR_DEFAUT,
    // Sans les levées, toutes les lignes sont ouvertes : la colonne État ne dirait rien.
    disponibles: toutes ? COLONNES_REGLABLES : SANS_ETAT,
    fixesEnTete: ["etude_numero", "nature"],
  });

  const colonnes = useColonnesAffichees(prefs.optionsTableau, {
    masquees: toutes ? undefined : ETAT,
    gardeesMobile: GARDEES_MOBILE,
  });
  const table = useDataTable({
    donnees: items,
    colonnes: COLONNES,
    idLigne: (incoherence) => String(incoherence.id),
    ...useTriTableau(liste),
    ...colonnes.options,
  });

  // Incohérence ouverte dans le tiroir : celle de la page affichée, ou la dernière ouverte (un
  // tri ou un filtre changé derrière le tiroir ne la fait pas disparaître) ; sinon introuvable
  // ici — aucune route ne lit une incohérence seule.
  const tiroir = useTiroirUrl(liste, "incoherence", incoherences);
  const { ouvrir } = tiroir;

  return (
    <PageContainer>
      <PageHeader
        titre="Incohérences"
        actions={
          <Button
            variant="outline"
            enCours={verification.isPending}
            onClick={() => verification.mutate()}
          >
            <RefreshCwIcon data-icon="inline-start" />
            Vérifier les transactions
          </Button>
        }
      />

      <div className="flex flex-col gap-4">
        {verification.error ? (
          <ErrorBanner erreur={verification.error} />
        ) : verification.data ? (
          <BilanVerification bilan={verification.data} />
        ) : null}

        <DataTableToolbar
          filtres={
            <SegmentedControl<Vue>
              aria-label="Incohérences affichées"
              valeur={toutes ? "toutes" : "ouvertes"}
              onValeurChange={(vue) => liste.definirFiltre("toutes", vue === "toutes" ? "1" : "")}
              options={VUES}
            />
          }
          compteur={page.compteur}
        >
          {!colonnes.mobile && <DataTableViewOptions table={table} />}
        </DataTableToolbar>

        <ContexteOuvrir.Provider value={ouvrir}>
          <DataTable
            table={table}
            libelle="Incohérences"
            requete={incoherences}
            lignesChargement={Math.min(liste.limit, 6)}
            vide={
              <EmptyState
                icone={CircleCheckIcon}
                titre={toutes ? "Aucune incohérence enregistrée" : "Aucune incohérence ouverte"}
                description="Toutes les études vérifiées concordent avec leur transaction HubSpot."
              />
            }
            unite={UNITE}
            onActiverLigne={ouvrir}
          />
        </ContexteOuvrir.Provider>

        {page.pagination && <DataTablePagination {...page.pagination} />}
      </div>

      <TiroirIncoherence
        incoherence={tiroir.element}
        ouvert={tiroir.ouvert}
        onOuvertChange={tiroir.onOuvertChange}
      />
    </PageContainer>
  );
}
