import {
  Badge,
  Button,
  DataTable,
  DataTableCellLink,
  DataTableColumnHeader,
  DataTablePagination,
  DataTableRowActions,
  DataTableSelectFilter,
  DataTableToolbar,
  DataTableViewOptions,
  DatePicker,
  EmptyState,
  PageContainer,
  PageHeader,
  StatusBadge,
  compte,
  createDataTableColumnHelper,
  dataTableActionsColumn,
  ecrireDateIso,
  formaterDateHeure,
  lireDateIso,
  useColumnPrefs,
  useDataTable,
  useDocumentTitle,
  type DatePickerDetails,
} from "@etic-insa/ui";
import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { DialogueCreationEtude } from "../components/etude/DialogueCreationEtude";
import { FiltresReplies } from "../components/FiltresReplies";
import { EntreeMenuExterne } from "../components/LienExterne";
import { FiltreIntervenant } from "../components/documents/FiltreIntervenant";
import { VideFiltres } from "../components/VideFiltres";
import { useColonnesAffichees } from "../hooks/useColonnesAffichees";
import { useDialogueNeuf } from "../hooks/useDialogueNeuf";
import { useEtudes } from "../hooks/useEtudes";
import { useParametresListe, usePageListe } from "../hooks/useParametresListe";
import { useTriTableau } from "../hooks/useTriTableau";
import { libelleIntervenant } from "../lib/intervenants";
import { TYPES_CONTRAT, libelleTypeContrat } from "../lib/libelles";
import type {
  EtudeListe,
  ParamsEtudes,
  TriEtudes,
  TypeContrat,
} from "../types/api";

/** Colonnes triables, telles que le contrat les accepte (`?tri=`) : ce sont aussi les
 *  identifiants des colonnes du tableau. */
const CLES_TRI: readonly TriEtudes[] = [
  "numero",
  "type_contrat",
  "hubspot_deal_id",
  "created_at",
  "updated_at",
];

/** Une date de l'URL n'est envoyée que bien formée (`AAAA-MM-JJ`) : une valeur retouchée à
 *  la main reviendrait en 422. */
const MOTIF_DATE = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/;

function dateUrl(valeur: string | null): string {
  return valeur !== null && MOTIF_DATE.test(valeur) ? valeur : "";
}

/** Paramètres d'URL des filtres sur le JSON d'étude — les noms du contrat. */
const CLES_PERIODES = ["signature_du", "signature_au", "fin_etude_du", "fin_etude_au"] as const;
type ClePeriode = (typeof CLES_PERIODES)[number];

const UNITE = { singulier: "étude", pluriel: "études" };
const AUCUNE: EtudeListe[] = [];

const aide = createDataTableColumnHelper<EtudeListe>();

function CelluleDate({ valeur }: { valeur: string }) {
  return <span className="whitespace-nowrap">{formaterDateHeure(valeur)}</span>;
}

const COLONNES = aide.columns([
  aide.accessor("numero", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Numéro" />,
    meta: { libelle: "Numéro" },
    enableHiding: false,
    cell: ({ row }) => (
      <DataTableCellLink href={`/etudes/${row.original.id}`} className="tabular-nums">
        {row.original.numero}
      </DataTableCellLink>
    ),
  }),
  // Nom de la transaction sans son numéro, repris à chaque synchronisation.
  aide.accessor("titre", {
    header: "Titre",
    enableSorting: false,
    cell: ({ row }) => row.original.titre ?? <span className="text-muted-foreground">—</span>,
  }),
  aide.accessor("type_contrat", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Type" />,
    meta: { libelle: "Type" },
    // Une catégorie, pas un état (R7).
    cell: ({ row }) => <Badge variant="outline">{row.original.type_contrat_libelle}</Badge>,
  }),
  // Ce qui demande d'ouvrir l'étude : rien pour une étude cohérente (§5.1.1).
  aide.accessor("incoherences_ouvertes", {
    id: "incoherences",
    header: "Incohérences",
    enableSorting: false,
    cell: ({ row }) =>
      row.original.incoherences_ouvertes > 0 ? (
        <StatusBadge ton="warning">
          {compte(row.original.incoherences_ouvertes, "ouverte")}
        </StatusBadge>
      ) : null,
  }),
  aide.accessor("hubspot_deal_id", {
    header: ({ column }) => (
      <DataTableColumnHeader column={column} libelle="Transaction HubSpot" />
    ),
    meta: { libelle: "Transaction HubSpot" },
    cell: ({ row }) => <span className="font-mono text-xs">{row.original.hubspot_deal_id}</span>,
  }),
  aide.accessor("created_at", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Créée le" />,
    meta: { libelle: "Créée le" },
    cell: ({ row }) => <CelluleDate valeur={row.original.created_at} />,
  }),
  aide.accessor("updated_at", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Modifiée le" />,
    meta: { libelle: "Modifiée le" },
    cell: ({ row }) => <CelluleDate valeur={row.original.updated_at} />,
  }),
  dataTableActionsColumn<EtudeListe>({
    actions: (etude) =>
      etude.lien_hubspot ? (
        <DataTableRowActions libelle={`Actions pour l'étude ${etude.numero}`}>
          <EntreeMenuExterne href={etude.lien_hubspot}>Ouvrir dans HubSpot</EntreeMenuExterne>
        </DataTableRowActions>
      ) : null,
    toujoursVisibles: true,
  }),
]);

const COLONNES_REGLABLES = [
  "titre",
  "type_contrat",
  "incoherences",
  "hubspot_deal_id",
  "created_at",
  "updated_at",
];
// R8 — d'emblée, ce qui permet de reconnaître l'étude et de savoir s'il faut l'ouvrir.
const VISIBLES_PAR_DEFAUT = ["titre", "type_contrat", "incoherences"];
/** Sur téléphone : le numéro et le titre suffisent à choisir l'étude. */
const GARDEES_MOBILE = ["titre"];

/**
 * Études — page d'accueil de l'admin : retrouver une étude (numéro, nom de la transaction) et
 * l'ouvrir (cahier §5.1, §5.1.1). Recherche et type de contrat en vue ; intervenant et périodes
 * repliés dans « Filtres » (R18). Filtres, tri et page vivent dans l'URL (R4).
 *
 * Le numéro de la ligne mène à la fiche, comme un clic sur la ligne ; le menu « … » ouvre la
 * transaction dans HubSpot. Le filtre de type n'envoie qu'un `type_contrat`, que le contrat
 * accepte répété.
 */
export function EtudesPage() {
  useDocumentTitle("Études | ETIC Docs");
  const liste = useParametresListe(CLES_TRI, { tri: "numero", sens: "desc", limit: 25 });
  const { params } = liste;
  const naviguer = useNavigate();
  const creation = useDialogueNeuf();

  const saisie = {
    type: (params.get("type_contrat") ?? "") as TypeContrat | "",
    recherche: params.get("recherche") ?? "",
    intervenant: params.get("intervenant") ?? "",
    periodes: Object.fromEntries(
      CLES_PERIODES.map((cle) => [cle, dateUrl(params.get(cle))]),
    ) as Record<ClePeriode, string>,
  };

  // Dates et intervenant portent sur le JSON d'étude : dates signées et de fin détenues par
  // HubSpot, intervenant désigné par son identifiant de contact.
  const filtres: ParamsEtudes = {
    recherche: saisie.recherche || undefined,
    type_contrat: saisie.type === "" ? undefined : [saisie.type],
    intervenant: saisie.intervenant || undefined,
    signature_du: saisie.periodes.signature_du || undefined,
    signature_au: saisie.periodes.signature_au || undefined,
    fin_etude_du: saisie.periodes.fin_etude_du || undefined,
    fin_etude_au: saisie.periodes.fin_etude_au || undefined,
    ...liste.requete,
  };
  // Une période compte pour un filtre, qu'elle ait une borne ou deux.
  const filtresReplies = [
    saisie.intervenant,
    saisie.periodes.signature_du || saisie.periodes.signature_au,
    saisie.periodes.fin_etude_du || saisie.periodes.fin_etude_au,
  ].filter(Boolean).length;
  const nombreFiltres = filtresReplies + [saisie.type, saisie.recherche].filter(Boolean).length;
  // Une période inversée venue de l'adresse (lien retouché) ne peut rien trouver : le vide le
  // dit, plutôt que d'accuser des données manquantes. La saisie, elle, la refuse.
  const periodeInversee =
    (saisie.periodes.signature_du !== "" &&
      saisie.periodes.signature_au !== "" &&
      saisie.periodes.signature_du > saisie.periodes.signature_au) ||
    (saisie.periodes.fin_etude_du !== "" &&
      saisie.periodes.fin_etude_au !== "" &&
      saisie.periodes.fin_etude_du > saisie.periodes.fin_etude_au);

  const etudes = useEtudes(filtres);
  const page = usePageListe(liste, etudes, UNITE, { feminin: true });
  const items = etudes.data?.items ?? AUCUNE;

  const prefs = useColumnPrefs({
    cle: "etudes:liste",
    colonnes: COLONNES_REGLABLES,
    visiblesParDefaut: VISIBLES_PAR_DEFAUT,
    fixesEnTete: ["numero"],
  });
  const colonnes = useColonnesAffichees(prefs.optionsTableau, { gardeesMobile: GARDEES_MOBILE });

  const table = useDataTable({
    donnees: items,
    colonnes: COLONNES,
    idLigne: (etude) => String(etude.id),
    ...useTriTableau(liste),
    ...colonnes.options,
  });

  let vide: ReactNode;
  if (nombreFiltres > 0) {
    vide = (
      <VideFiltres
        titre="Aucune étude pour ces filtres"
        description={
          periodeInversee
            ? "Une période de dates finit avant de commencer\xa0: corrigez-la dans « Filtres »."
            : filtresReplies > 0
              ? "Les filtres d'intervenant et de dates ne retiennent que les études qui portent ces informations."
              : "Aucune étude ne correspond à la recherche et aux filtres choisis."
        }
        onReinitialiser={liste.reinitialiserFiltres}
      />
    );
  } else {
    vide = (
      <EmptyState
        titre="Aucune étude enregistrée"
        description="Une étude se crée depuis la carte HubSpot de sa transaction, ou ici."
        action={
          <Button variant="outline" onClick={creation.ouvrir}>
            Créer une étude
          </Button>
        }
      />
    );
  }

  return (
    <PageContainer>
      <PageHeader
        titre="Études"
        actions={
          <Button variant="outline" onClick={creation.ouvrir}>
            Créer une étude
          </Button>
        }
      />

      <div className="flex flex-col gap-4">
        <DataTableToolbar
          recherche={{
            valeur: liste.recherche,
            onValeurChange: liste.saisirRecherche,
            placeholder: "Numéro ou nom de l'étude…",
            libelle: "Rechercher une étude",
          }}
          filtres={
            <>
              <DataTableSelectFilter
                libelle="Type de contrat"
                libelleTous="Tous les types"
                valeur={saisie.type || null}
                onValeurChange={(valeur) => liste.definirFiltre("type_contrat", valeur ?? "")}
                options={TYPES_CONTRAT.map((type) => ({
                  valeur: type,
                  libelle: libelleTypeContrat(type),
                }))}
              />
              <FiltresReplies actifs={filtresReplies}>
                <FiltreIntervenant
                  valeur={saisie.intervenant}
                  onValeurChange={(valeur) => liste.definirFiltre("intervenant", valeur)}
                  rendreOption={(connu) => (
                    <span className="flex w-full justify-between gap-2">
                      {libelleIntervenant(connu)}
                      <span className="text-muted-foreground tabular-nums">
                        {compte(connu.nb_etudes, "étude")}
                      </span>
                    </span>
                  )}
                />
                <Periode
                  libelle="Signée"
                  du={saisie.periodes.signature_du}
                  au={saisie.periodes.signature_au}
                  onDu={(valeur) => liste.definirFiltre("signature_du", valeur)}
                  onAu={(valeur) => liste.definirFiltre("signature_au", valeur)}
                />
                <Periode
                  libelle="Fin d'étude"
                  du={saisie.periodes.fin_etude_du}
                  au={saisie.periodes.fin_etude_au}
                  onDu={(valeur) => liste.definirFiltre("fin_etude_du", valeur)}
                  onAu={(valeur) => liste.definirFiltre("fin_etude_au", valeur)}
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

        <DataTable
          table={table}
          libelle="Études"
          requete={etudes}
          lignesChargement={Math.min(liste.limit, 10)}
          vide={vide}
          unite={UNITE}
          onActiverLigne={(etude) => void naviguer(`/etudes/${etude.id}`)}
        />

        {page.pagination && <DataTablePagination {...page.pagination} />}
      </div>

      {creation.monte && (
        <DialogueCreationEtude
          key={creation.cle}
          ouvert={creation.ouvert}
          onOuvertChange={creation.onOuvertChange}
        />
      )}
    </PageContainer>
  );
}

/**
 * Période d'une date du JSON d'étude, bornes incluses ; une borne seule suffit (« signée
 * depuis le… »). Chaque borne limite l'autre : une période inversée est refusée à la saisie,
 * avec sa raison sous le champ.
 */
function Periode({
  libelle,
  du,
  au,
  onDu,
  onAu,
}: {
  libelle: string;
  du: string;
  au: string;
  onDu: (valeur: string) => void;
  onAu: (valeur: string) => void;
}) {
  const debut = lireDateIso(du);
  const fin = lireDateIso(au);
  // Une saisie illisible ou hors bornes n'est pas envoyée : le champ dit pourquoi.
  const poser =
    (definir: (valeur: string) => void) =>
    (date: Date | undefined, details: DatePickerDetails) => {
      if (!details.invalide) definir(ecrireDateIso(date) ?? "");
    };
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-2 text-sm font-medium">{libelle}</legend>
      <div className="grid grid-cols-2 gap-2">
        <DatePicker
          aria-label={`${libelle} du`}
          placeholder="Du"
          valeur={debut}
          dateMax={fin}
          onValeurChange={poser(onDu)}
        />
        <DatePicker
          aria-label={`${libelle} au`}
          placeholder="Au"
          valeur={fin}
          dateMin={debut}
          onValeurChange={poser(onAu)}
        />
      </div>
    </fieldset>
  );
}
