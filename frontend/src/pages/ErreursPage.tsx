import {
  Button,
  ConfirmDialog,
  DataTable,
  DataTableCellLink,
  DataTableColumnHeader,
  DataTablePagination,
  DataTableRowActions,
  DataTableSelectFilter,
  DataTableToolbar,
  DataTableViewOptions,
  DropdownMenuItem,
  EmptyState,
  ErrorBanner,
  FilteredEmptyState,
  PageContainer,
  PageHeader,
  StatusBadge,
  createDataTableColumnHelper,
  dataTableActionsColumn,
  formaterDateHeure,
  useColumnPrefs,
  useDataTable,
  useDocumentTitle,
  useServerPagination,
  useServerSorting,
} from "@etic-insa/ui";
import { useCallback, useMemo, useState, type ReactNode } from "react";
import { ValeurAbsente } from "../components/ValeurAbsente";
import { CopierErreurs } from "../components/erreurs/CopierErreurs";
import { BadgeNiveau, TiroirErreur } from "../components/erreurs/TiroirErreur";
import { useErreurs, useMarquerErreursTraitees } from "../hooks/useErreurs";
import { idTexte, useParametresListe, useTiroirListe } from "../hooks/useParametresListe";
import { creerContexteCellules } from "../lib/contexteCellules";
import {
  DOMAINES_ERREUR,
  NIVEAUX_ERREUR,
  SERVICES_ERREUR,
  libelleDomaineErreur,
  libelleNiveauErreur,
  libelleServiceErreur,
} from "../lib/libelles";
import type {
  DomaineErreur,
  ErreurJournal,
  NiveauErreur,
  ParamsErreurs,
  ServiceErreur,
  TriErreurs,
} from "../types/api";

/** Colonnes triables, telles que le contrat les accepte (`?tri=`) : ce sont aussi les
 *  identifiants des colonnes du tableau. */
const CLES_TRI: readonly TriErreurs[] = [
  "derniere_occurrence",
  "premiere_occurrence",
  "occurrences",
  "niveau",
  "domaine",
  "service",
];

/** État affiché, tel qu'il vit dans l'URL (`?etat=`) : les ouvertes par défaut. */
type Etat = "" | "traitees" | "toutes";
const TRAITEE_PAR_ETAT: Record<Etat, boolean | undefined> = {
  "": false,
  traitees: true,
  toutes: undefined,
};
const OPTIONS_ETAT = [
  { valeur: "traitees", libelle: "Traitées" },
  { valeur: "toutes", libelle: "Toutes" },
];

const UNITE = { singulier: "erreur", pluriel: "erreurs" };
const AUCUNE: ErreurJournal[] = [];

/** Ouvrir le détail et marquer traitée : les cellules les lisent par le contexte. */
const [FournisseurListe, useContexteListe] = creerContexteCellules<{
  ouvrir: (erreur: ErreurJournal) => void;
  marquer: (erreur: ErreurJournal) => void;
}>("la liste des erreurs");

function TitreLigne({ erreur }: { erreur: ErreurJournal }) {
  const liste = useContexteListe();
  return (
    <DataTableCellLink onClick={() => liste.ouvrir(erreur)}>
      <span className="block max-w-md truncate" title={erreur.message}>
        {erreur.message}
      </span>
    </DataTableCellLink>
  );
}

function ActionsLigne({ erreur }: { erreur: ErreurJournal }) {
  const liste = useContexteListe();
  if (erreur.traitee_le) return null;
  return (
    <DataTableRowActions libelle={`Actions pour « ${erreur.message} »`}>
      <DropdownMenuItem onClick={() => liste.marquer(erreur)}>Marquer traitée</DropdownMenuItem>
    </DataTableRowActions>
  );
}

const aide = createDataTableColumnHelper<ErreurJournal>();

const COLONNES = aide.columns([
  aide.accessor("message", {
    header: "Message",
    enableSorting: false,
    enableHiding: false,
    cell: ({ row }) => <TitreLigne erreur={row.original} />,
  }),
  aide.accessor("niveau", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Gravité" />,
    meta: { libelle: "Gravité" },
    cell: ({ row }) => <BadgeNiveau erreur={row.original} />,
  }),
  aide.accessor("domaine", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Domaine" />,
    meta: { libelle: "Domaine" },
    cell: ({ row }) => <span className="whitespace-nowrap">{row.original.domaine_libelle}</span>,
  }),
  aide.accessor("service", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Service" />,
    meta: { libelle: "Service" },
    cell: ({ row }) =>
      row.original.service_libelle ? (
        <span className="whitespace-nowrap">{row.original.service_libelle}</span>
      ) : (
        <ValeurAbsente />
      ),
  }),
  aide.accessor("occurrences", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Occurrences" />,
    meta: { libelle: "Occurrences", className: "text-right" },
    cell: ({ row }) => <span className="tabular-nums">{row.original.occurrences}</span>,
  }),
  aide.accessor("derniere_occurrence", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Dernière" />,
    meta: { libelle: "Dernière occurrence" },
    cell: ({ row }) => (
      <span className="whitespace-nowrap tabular-nums">
        {formaterDateHeure(row.original.derniere_occurrence)}
      </span>
    ),
  }),
  aide.accessor("premiere_occurrence", {
    header: ({ column }) => <DataTableColumnHeader column={column} libelle="Première" />,
    meta: { libelle: "Première occurrence" },
    cell: ({ row }) => (
      <span className="whitespace-nowrap tabular-nums">
        {formaterDateHeure(row.original.premiere_occurrence)}
      </span>
    ),
  }),
  aide.accessor("traitee_le", {
    header: "État",
    enableSorting: false,
    cell: ({ row }) =>
      row.original.traitee_le ? (
        <StatusBadge ton="success">Traitée</StatusBadge>
      ) : (
        <StatusBadge ton="warning">Ouverte</StatusBadge>
      ),
  }),
  dataTableActionsColumn<ErreurJournal>({
    toujoursVisibles: true,
    actions: (erreur) => <ActionsLigne erreur={erreur} />,
  }),
]);

const COLONNES_REGLABLES = [
  "niveau",
  "domaine",
  "service",
  "occurrences",
  "derniere_occurrence",
  "premiere_occurrence",
  "traitee_le",
];
// R8 — ce qui sert à choisir l'erreur à regarder ; la première occurrence dans « Colonnes ».
const VISIBLES_PAR_DEFAUT = [
  "niveau",
  "domaine",
  "service",
  "occurrences",
  "derniere_occurrence",
  "traitee_le",
];
// Sans les traitées, toutes les lignes sont ouvertes : la colonne État ne dirait rien.
const SANS_ETAT = COLONNES_REGLABLES.filter((colonne) => colonne !== "traitee_le");
// Sur téléphone, le message et sa gravité suffisent à choisir la ligne : le tiroir dit le reste.
const MOBILE = ["niveau"];

/**
 * Journal des erreurs (ADM-07) : tout avertissement ou erreur du serveur, regroupé tant qu'il
 * n'est pas traité, avec deux étiquettes — le domaine qui l'a émis et le service externe en
 * cause — qui servent de filtres. Distinct du journal, réservé aux actions. Une erreur s'ouvre
 * dans un tiroir (`?erreur=`) : contexte et trace de sa dernière occurrence.
 *
 * Aucune suppression : le serveur purge une erreur 90 jours après sa dernière occurrence.
 */
export function ErreursPage() {
  useDocumentTitle("Erreurs | ETIC Docs");
  const liste = useParametresListe(CLES_TRI, {
    tri: "derniere_occurrence",
    sens: "desc",
    limit: 50,
    tiroir: "erreur",
  });
  const { params } = liste;
  const [toutMarquer, setToutMarquer] = useState(false);

  const etatLu = params.get("etat");
  const etat: Etat = etatLu === "traitees" || etatLu === "toutes" ? etatLu : "";
  const saisie = {
    niveau: (params.get("niveau") ?? "") as NiveauErreur | "",
    domaine: (params.get("domaine") ?? "") as DomaineErreur | "",
    service: (params.get("service") ?? "") as ServiceErreur | "",
    recherche: params.get("recherche") ?? "",
  };
  const filtresSecondaires = [saisie.niveau, saisie.service].filter(Boolean).length;
  const nombreFiltres =
    filtresSecondaires + [etat, saisie.domaine, saisie.recherche].filter(Boolean).length;

  const filtres: ParamsErreurs = {
    traitee: TRAITEE_PAR_ETAT[etat],
    niveau: saisie.niveau || undefined,
    domaine: saisie.domaine || undefined,
    service: saisie.service || undefined,
    recherche: saisie.recherche || undefined,
    ...liste.requete,
  };

  const erreurs = useErreurs(filtres);
  // La copie vaut pour toute la liste filtrée, dans son ordre : sans la pagination.
  const { limit: _limit, offset: _offset, ...filtresCopie } = filtres;
  const page = useServerPagination({
    ...liste.pagination,
    requete: erreurs,
    unite: UNITE,
    feminin: true,
  });
  const items = erreurs.data?.items ?? AUCUNE;
  const marquage = useMarquerErreursTraitees();

  // « Tout marquer traité » vaut pour les erreurs ouvertes des filtres affichés.
  const ouvertesAffichees = etat === "" ? (erreurs.data?.total ?? 0) : 0;

  const prefs = useColumnPrefs({
    cle: "erreurs:liste",
    colonnes: COLONNES_REGLABLES,
    visiblesParDefaut: VISIBLES_PAR_DEFAUT,
    disponibles: etat === "" ? SANS_ETAT : COLONNES_REGLABLES,
    fixesEnTete: ["message"],
    mobile: MOBILE,
  });
  const table = useDataTable({
    donnees: items,
    colonnes: COLONNES,
    idLigne: idTexte,
    ...useServerSorting(liste),
    ...prefs.optionsTableau,
  });

  // Erreur ouverte dans le tiroir : celle de la page, ou la dernière ouverte — un tri ou un
  // filtre changé derrière le tiroir ne la fait pas disparaître. Aucune route ne lit une erreur
  // seule : hors de la page, elle est introuvable ici.
  const tiroir = useTiroirListe(liste, erreurs);
  const { ouvrir, id: idOuvert } = tiroir;
  // Une erreur marquée ici l'est aussitôt dans le tiroir, sans attendre la liste relue, et le
  // reste quand la liste des ouvertes, relue, ne la contient plus.
  const [marquee, setMarquee] = useState<ErreurJournal | null>(null);
  const ouverte = marquee !== null && idTexte(marquee) === idOuvert ? marquee : tiroir.element;
  const { mutate: marquerTraitees } = marquage;
  const marquer = useCallback(
    (erreur: ErreurJournal) =>
      marquerTraitees(
        { ids: [erreur.id] },
        { onSuccess: () => setMarquee({ ...erreur, traitee_le: new Date().toISOString() }) },
      ),
    [marquerTraitees],
  );
  const contexteListe = useMemo(() => ({ ouvrir, marquer }), [ouvrir, marquer]);

  const idMarque =
    marquage.variables?.ids?.length === 1 ? String(marquage.variables.ids[0]) : null;
  const marquageOuverte = {
    enCours: marquage.isPending && idMarque === idOuvert,
    erreur: marquage.isError && idMarque === idOuvert ? marquage.error : null,
  };

  let vide: ReactNode;
  if (nombreFiltres > 0) {
    vide = (
      <FilteredEmptyState
        titre="Aucune erreur pour ces filtres"
        onReinitialiser={liste.reinitialiserFiltres}
      />
    );
  } else {
    vide = (
      <EmptyState
        titre="Aucune erreur ouverte"
        description="Avertissements et erreurs du serveur s'affichent ici, regroupés tant qu'ils ne sont pas traités, puis purgés 90 jours après leur dernière occurrence."
      />
    );
  }

  return (
    <PageContainer>
      <PageHeader
        titre="Erreurs"
        className="min-h-9"
        actions={
          <>
            {(erreurs.data?.total ?? 0) > 0 && <CopierErreurs filtres={filtresCopie} />}
            {ouvertesAffichees > 0 && (
              <Button
                variant="outline"
                onClick={() => {
                  marquage.reset();
                  setToutMarquer(true);
                }}
              >
                Tout marquer traité
              </Button>
            )}
          </>
        }
      />

      <div className="flex flex-col gap-4">
        {/* Le refus d'un marquage depuis une ligne ; celui du tiroir s'affiche dans le tiroir,
            celui du marquage en masse dans sa confirmation. */}
        {marquage.isError && !toutMarquer && idMarque !== idOuvert ? (
          <ErrorBanner erreur={marquage.error} />
        ) : null}

        <DataTableToolbar
          recherche={{
            valeur: liste.recherche,
            onValeurChange: liste.saisirRecherche,
            placeholder: "Rechercher un message…",
            libelle: "Rechercher une erreur",
          }}
          filtres={
            <>
              <DataTableSelectFilter
                libelle="État"
                libelleTous="Ouvertes"
                valeur={etat || null}
                onValeurChange={(valeur) => liste.definirFiltre("etat", valeur ?? "")}
                options={OPTIONS_ETAT}
              />
              <DataTableSelectFilter
                libelle="Domaine"
                libelleTous="Tous les domaines"
                valeur={saisie.domaine || null}
                onValeurChange={(valeur) => liste.definirFiltre("domaine", valeur ?? "")}
                options={DOMAINES_ERREUR.map((domaine) => ({
                  valeur: domaine,
                  libelle: libelleDomaineErreur(domaine),
                }))}
              />
            </>
          }
          filtresSecondaires={
            <>
              <DataTableSelectFilter
                libelle="Gravité"
                libelleTous="Toutes les gravités"
                className="w-full"
                valeur={saisie.niveau || null}
                onValeurChange={(valeur) => liste.definirFiltre("niveau", valeur ?? "")}
                options={NIVEAUX_ERREUR.map((niveau) => ({
                  valeur: niveau,
                  libelle: libelleNiveauErreur(niveau),
                }))}
              />
              <DataTableSelectFilter
                libelle="Service"
                libelleTous="Tous les services"
                className="w-full"
                valeur={saisie.service || null}
                onValeurChange={(valeur) => liste.definirFiltre("service", valeur ?? "")}
                options={SERVICES_ERREUR.map((service) => ({
                  valeur: service,
                  libelle: libelleServiceErreur(service),
                }))}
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

        <FournisseurListe value={contexteListe}>
          <DataTable
            table={table}
            libelle="Erreurs"
            requete={erreurs}
            lignesChargement={Math.min(liste.limit, 10)}
            vide={vide}
            unite={UNITE}
            onActiverLigne={ouvrir}
          />
        </FournisseurListe>

        {page.pagination && <DataTablePagination {...page.pagination} />}
      </div>

      <TiroirErreur
        erreur={ouverte}
        ouvert={tiroir.ouvert}
        onOuvertChange={tiroir.onOuvertChange}
        marquage={marquageOuverte}
        onMarquer={marquer}
      />

      <ConfirmDialog
        ouvert={toutMarquer}
        onOuvertChange={setToutMarquer}
        titre="Tout marquer traité"
        description={`${
          ouvertesAffichees === 1
            ? "L'erreur ouverte de la liste sera marquée traitée."
            : `Les ${ouvertesAffichees} erreurs ouvertes de la liste seront marquées traitées.`
        } Une erreur qui se reproduit reviendra comme une nouvelle erreur.`}
        libelleConfirmer="Marquer traité"
        onConfirmer={async () => {
          await marquage.mutateAsync({
            niveau: saisie.niveau || null,
            domaine: saisie.domaine || null,
            service: saisie.service || null,
            recherche: saisie.recherche || null,
          });
        }}
      />
    </PageContainer>
  );
}
