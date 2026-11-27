import {
  Button,
  ConfirmDialog,
  CopyButton,
  DataTable,
  DataTableBulkActions,
  DataTableColumnHeader,
  DataTablePagination,
  DataTableSelectFilter,
  DataTableToolbar,
  DataTableViewOptions,
  EmptyState,
  EmptyValue,
  ErrorBanner,
  FilteredEmptyState,
  PageContainer,
  PageHeader,
  StatusBadge,
  type RowSelectionState,
  createDataTableColumnHelper,
  dataTableActionsColumn,
  dataTableExpandColumn,
  dataTableSelectionColumn,
  formaterDateHeure,
  useColumnPrefs,
  useDataTable,
  useDocumentTitle,
  useServerPagination,
  useServerSorting,
} from "@etic-insa/ui";
import { CheckIcon } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { CopierErreurs } from "../components/erreurs/CopierErreurs";
import { BadgeNiveau, DetailErreur } from "../components/erreurs/DetailErreur";
import {
  useErreurEnMarquage,
  useErreurs,
  useMarquerErreursTraitees,
} from "../hooks/useErreurs";
import { idTexte, useParametresListe } from "../hooks/useParametresListe";
import { creerContexteCellules } from "../lib/contexteCellules";
import { texteBrutErreur } from "../lib/journalErreurs";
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

/** Marquer traitée : les boutons des lignes le lisent par le contexte. */
const [FournisseurListe, useContexteListe] = creerContexteCellules<{
  marquer: (erreur: ErreurJournal) => void;
  /** Colonnes à l'écran (`useColumnPrefs`) : le détail ne reprend que celles qui sont masquées. */
  visibilite: Readonly<Record<string, boolean>>;
}>("la liste des erreurs");

/** « Marquer traitée » d'une ligne : seule la ligne visée attend la réponse. Il lit lui-même
 *  l'état du marquage, pour que les colonnes n'en dépendent pas. */
function BoutonMarquer({ erreur }: { erreur: ErreurJournal }) {
  const liste = useContexteListe();
  const enCours = useErreurEnMarquage(erreur.id);
  return (
    <Button variant="outline" size="sm" enCours={enCours} onClick={() => liste.marquer(erreur)}>
      Marquer traitée
    </Button>
  );
}

const aide = createDataTableColumnHelper<ErreurJournal>();

// Une erreur déjà traitée ne se coche ni ne se marque : l'action ne vaut que pour les ouvertes.
const ouverte = (erreur: ErreurJournal) => !erreur.traitee_le;

/** Le message n'a pas de borne : un nom de case ou de bouton n'en garde que le début. */
const LONGUEUR_LIBELLE = 60;
const libelleErreur = ({ message, derniere_occurrence }: ErreurJournal) =>
  `l'erreur « ${
    message.length > LONGUEUR_LIBELLE ? `${message.slice(0, LONGUEUR_LIBELLE)}…` : message
  } » du ${formaterDateHeure(derniere_occurrence)}`;

const COLONNE_SELECTION = dataTableSelectionColumn<ErreurJournal>({
  libelleLigne: (erreur) => `Sélectionner ${libelleErreur(erreur)}`,
  libelleTout: "Sélectionner les erreurs de la page",
});

const COLONNES_DONNEES = aide.columns([
  dataTableExpandColumn<ErreurJournal>({
    libelleLigne: (erreur) => `Détail de ${libelleErreur(erreur)}`,
  }),
  aide.accessor("message", {
    header: "Message",
    enableSorting: false,
    enableHiding: false,
    // Une ligne, dans la place que laissent les autres colonnes (`w-full max-w-0`, plancher
    // `min-w-48`) : un message long, surtout sans espace (une URL), élargirait sinon le tableau à
    // sa mesure. Dépliée, la ligne le donne en entier.
    meta: { className: "w-full max-w-0 min-w-48" },
    cell: ({ row }) =>
      row.getIsExpanded() ? (
        // `whitespace-normal` : une cellule de tableau ne passe pas à la ligne d'elle-même.
        <span className="block whitespace-normal [overflow-wrap:anywhere]">
          {row.original.message}
        </span>
      ) : (
        <span className="block truncate" title={row.original.message}>
          {row.original.message}
        </span>
      ),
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
        <EmptyValue />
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
  // Pas de bouton « Détail » : cliquer la ligne la déplie déjà. La copie est à portée sans
  // déplier la ligne.
  dataTableActionsColumn<ErreurJournal>({
    toujoursVisibles: true,
    actions: (erreur) => (
      <>
        <CopyButton valeur={texteBrutErreur(erreur)} libelle="Copier l'erreur" />
        {ouverte(erreur) && <BoutonMarquer erreur={erreur} />}
      </>
    ),
  }),
]);

/** Avec les cases ; la vue des seules traitées, où rien ne se coche, s'en passe. */
const COLONNES = [COLONNE_SELECTION, ...COLONNES_DONNEES];

// Hors du composant : une fonction neuve à chaque rendu redessinerait la ligne dépliée.
const rendreDetail = (erreur: ErreurJournal) => <DetailListe erreur={erreur} />;

/** Le détail lit les colonnes à l'écran dans le contexte de la liste. */
function DetailListe({ erreur }: { erreur: ErreurJournal }) {
  return <DetailErreur erreur={erreur} visibilite={useContexteListe().visibilite} />;
}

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
// Sur téléphone, le message et sa gravité suffisent à choisir la ligne : le détail dit le reste.
const MOBILE = ["niveau"];

/**
 * Journal des erreurs (ADM-07) : tout avertissement ou erreur du serveur, regroupé tant qu'il
 * n'est pas traité, avec deux étiquettes — le domaine qui l'a émis et le service externe en
 * cause — qui servent de filtres. Distinct du journal, réservé aux actions. Une ligne se déplie
 * sur le contexte et la trace de sa dernière occurrence ; les cases cochées se marquent
 * traitées ensemble.
 *
 * Aucune suppression : le serveur purge une erreur 90 jours après sa dernière occurrence.
 */
export function ErreursPage() {
  useDocumentTitle("Erreurs | ETIC Docs");
  const liste = useParametresListe(CLES_TRI, {
    tri: "derniere_occurrence",
    sens: "desc",
    limite: 50,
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
  // Une ligne ou « Tout marquer traité » ; les cases cochées ont le leur, que seul leur bouton
  // attend et qui seul vide la sélection.
  const marquage = useMarquerErreursTraitees();
  const marquageCoches = useMarquerErreursTraitees();

  // La sélection ne garde que des erreurs ouvertes et affichées : une erreur traitée depuis sa
  // ligne, encore affichée parmi « Toutes », n'y reste pas sans case pour la décocher.
  const [selection, setSelection] = useState<RowSelectionState>({});
  const selectionOuverte = useMemo(() => {
    const retenue: RowSelectionState = {};
    for (const erreur of items) {
      if (ouverte(erreur) && selection[idTexte(erreur)]) retenue[idTexte(erreur)] = true;
    }
    return retenue;
  }, [items, selection]);

  // « Tout marquer traité » vaut pour les erreurs ouvertes des filtres affichés.
  const ouvertesAffichees = etat === "" ? (erreurs.data?.total ?? 0) : 0;

  const prefs = useColumnPrefs({
    cle: "erreurs:liste",
    colonnes: COLONNES_REGLABLES,
    visiblesParDefaut: VISIBLES_PAR_DEFAUT,
    disponibles: etat === "" ? SANS_ETAT : COLONNES_REGLABLES,
    fixesEnTete: ["select", "expand", "message"],
    mobile: MOBILE,
  });
  const table = useDataTable({
    donnees: items,
    colonnes: etat === "traitees" ? COLONNES_DONNEES : COLONNES,
    idLigne: idTexte,
    selection: selectionOuverte,
    onSelectionChange: setSelection,
    ligneSelectionnable: ouverte,
    uneSeuleLigneDepliee: true,
    ...useServerSorting(liste),
    ...prefs.optionsTableau,
  });

  const { mutate: marquerTraitees } = marquage;
  // Stable tant que les colonnes à l'écran ne changent pas (préférences, téléphone).
  const { visibiliteColonnes } = prefs.optionsTableau;
  const contexteListe = useMemo(
    () => ({
      marquer: (erreur: ErreurJournal) => marquerTraitees({ ids: [erreur.id] }),
      visibilite: visibiliteColonnes,
    }),
    [marquerTraitees, visibiliteColonnes],
  );
  const marquerCoches = () => {
    const ids = items.filter((erreur) => selectionOuverte[idTexte(erreur)]).map(({ id }) => id);
    marquageCoches.mutate({ ids }, { onSuccess: () => setSelection({}) });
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
        description="Erreurs et avertissements du serveur, à traiter."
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
        {/* Le refus d'un marquage depuis une ligne ou la sélection ; celui du marquage en masse
            s'affiche dans sa confirmation. */}
        <ErrorBanner erreur={marquage.isError && !toutMarquer ? marquage.error : null} />
        <ErrorBanner erreur={marquageCoches.error} />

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
            lignesChargement={Math.min(liste.limite, 10)}
            vide={vide}
            unite={UNITE}
            feminin
            rendreDetail={rendreDetail}
          />
        </FournisseurListe>

        {page.pagination && <DataTablePagination {...page.pagination} />}

        <DataTableBulkActions table={table} unite={UNITE} feminin>
          <Button
            size="sm"
            enCours={marquageCoches.isPending}
            onClick={marquerCoches}
          >
            <CheckIcon data-icon="inline-start" />
            Marquer traitées
          </Button>
        </DataTableBulkActions>
      </div>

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
