import {
  type UseQueryResult,
  queryOptions,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import type { ErreurApi } from "@etic-insa/auth";
import {
  configurerAvenants,
  creerTypeDocument,
  lireBalisesTemplate,
  listerTemplatesDrive,
  listerTypesDocument,
  modifierTypeDocument,
  obtenirDossierTemplates,
  remplacerBalisesType,
  supprimerTypeDocument,
} from "../api/typesDocument";
import { invaliderCles } from "../lib/queryClient";
import { templatesAComparer } from "../lib/typesDocument";
import { clesBalises, clesTypesDocument } from "./cles";
import { invaliderDocuments } from "./useDocuments";
import type {
  AvenantsTypeEcriture,
  Balise,
  BalisesTemplate,
  DossierTemplates,
  TemplateDrive,
  TypeContrat,
  TypeDocument,
  TypeDocumentCreation,
  TypeDocumentMaj,
} from "../types/api";

const nonArchives = (types: TypeDocument[]) => types.filter((type) => !type.archive);

/**
 * Liste NON paginée au contrat : le hook rend un tableau, pas `{ items }`. Une seule lecture du
 * référentiel complet, partagée par tous les écrans ; `nonArchives` n'en garde que les types
 * proposables à la saisie (import, génération).
 */
export function useTypesDocument({ nonArchives: filtrer = false } = {}) {
  return useQuery<TypeDocument[], ErreurApi>({
    queryKey: clesTypesDocument.liste({}),
    queryFn: ({ signal }) => listerTypesDocument({}, signal),
    select: filtrer ? nonArchives : undefined,
  });
}

/**
 * Fraîcheur d'une lecture de template : la fiche du type les lit à son ouverture, et la
 * comparaison ouverte juste après reprend cette lecture ; rouverte plus tard, elle relit le
 * Drive, où le template a pu changer.
 */
const FRAICHEUR_TEMPLATE_MS = 30_000;

/**
 * Balises écrites dans le template d'un type : un appel Google, fait à l'ouverture de la fiche
 * du type et de la comparaison avec un template. Pas de reprise : 409 (pas de template) et 502
 * (Google) se disent tels quels. Aucune écriture ne l'invalide — le texte du template ne change
 * pas avec le type. `typeContrat` : le template retenu pour une étude sous ce contrat (le sien, sinon
 * celui du type) ; absent, celui du type. Options partagées par les deux hooks : mêmes clés,
 * même lecture.
 */
function optionsBalisesTemplate(id: number, typeContrat: TypeContrat | null) {
  return queryOptions<BalisesTemplate, ErreurApi>({
    queryKey: clesTypesDocument.balisesTemplate(id, typeContrat),
    queryFn: ({ signal }) => lireBalisesTemplate(id, typeContrat, signal),
    retry: false,
    staleTime: FRAICHEUR_TEMPLATE_MS,
  });
}

export function useBalisesTemplate(id: number, typeContrat: TypeContrat | null = null) {
  return useQuery(optionsBalisesTemplate(id, typeContrat));
}

/** Ce que les lectures des templates d'un type disent ensemble (`useLecturesTemplates`). */
export interface LecturesTemplates {
  /** Clés écrites dans l'un au moins des templates ; `undefined` tant qu'on ne sait pas. */
  ecrites: Set<string> | undefined;
  /** Une lecture est en cours — la première, ou une relecture demandée. */
  enLecture: boolean;
  /** Une lecture au moins a échoué. */
  echec: boolean;
  /** Instant de la dernière lecture achevée (ms), `null` avant la première. */
  luA: number | null;
  /** Relit chaque template, même lu à l'instant. */
  relire: () => void;
}

/**
 * Les templates du type (le sien, ceux de ses contrats), lus un appel Google par fichier, sous
 * les mêmes clés que `useBalisesTemplate` — une seule lecture pour la fiche et la comparaison.
 * `ecrites` reste `undefined` sans template, ou tant qu'une lecture est en cours ou en erreur
 * (un template disparu compris) : l'écran n'invente alors rien.
 */
export function useLecturesTemplates(type: TypeDocument): LecturesTemplates {
  return useQueries({
    queries: templatesAComparer(type).map((template) =>
      optionsBalisesTemplate(type.id, template.duType ? null : template.contrats[0]),
    ),
    combine: combinerLectures,
  });
}

/** Hors du composant : `combine` ne repasse qu'au changement d'une lecture, et `ecrites` comme
 *  `relire` gardent leur identité d'un rendu à l'autre. */
function combinerLectures(
  lectures: UseQueryResult<BalisesTemplate, ErreurApi>[],
): LecturesTemplates {
  const connues = lectures.length > 0 && lectures.every((lecture) => lecture.data !== undefined);
  const instants = lectures.map((lecture) => lecture.dataUpdatedAt).filter((t) => t > 0);
  return {
    ecrites: connues
      ? new Set(lectures.flatMap((lecture) => lecture.data?.cles ?? []).map((cle) => cle.cle))
      : undefined,
    enLecture: lectures.some((lecture) => lecture.isFetching),
    echec: lectures.some((lecture) => lecture.isError),
    luA: instants.length > 0 ? Math.max(...instants) : null,
    relire: () => lectures.forEach((lecture) => void lecture.refetch()),
  };
}

/**
 * Templates du Drive proposables pour un type. `staleTime` court : un membre qui vient de
 * déposer un template doit le voir en rouvrant l'écran. `retry: false` : la liste est un
 * confort, le reste du formulaire se remplit sans elle, et attendre une reprise ne ferait que
 * retarder l'état dégradé. Aucune écriture du référentiel ne l'invalide.
 */
export function useTemplatesDrive() {
  return useQuery<TemplateDrive[], ErreurApi>({
    queryKey: clesTypesDocument.templates(),
    queryFn: ({ signal }) => listerTemplatesDrive(signal),
    staleTime: 30_000,
    retry: false,
  });
}

/** Lien du dossier Templates du Drive. L'identifiant d'un dossier ne change pas : lu une fois
 *  par session ; sans Google, l'écran se passe du lien plutôt que d'afficher une erreur. */
export function useDossierTemplates() {
  return useQuery<DossierTemplates, ErreurApi>({
    queryKey: clesTypesDocument.dossierTemplates(),
    queryFn: ({ signal }) => obtenirDossierTemplates(signal),
    staleTime: Infinity,
    retry: false,
  });
}

/** Une écriture d'un type change la liste des types — et l'usage des balises que le
 *  référentiel des balises affiche. */
function useInvalidationReferentiel() {
  const queryClient = useQueryClient();
  return () => invaliderCles(queryClient, clesTypesDocument.tout(), clesBalises.tout());
}

/** Un code déjà pris revient en 409 ; des `types_parents_ids` en font un avenant lié. Les
 *  documents sont relus : les avenants qu'ils proposent dépendent de ces liens. */
export function useCreerTypeDocument() {
  const queryClient = useQueryClient();
  const invalider = useInvalidationReferentiel();
  return useMutation<TypeDocument, ErreurApi, TypeDocumentCreation>({
    mutationFn: creerTypeDocument,
    onSuccess: (type) => {
      invalider();
      if (type.types_parents_ids.length > 0) invaliderDocuments(queryClient);
    },
  });
}

/** Inscrit aussitôt le type renvoyé par le serveur dans les listes en cache : un formulaire qui
 *  se compare au type se sait enregistré sans attendre la relecture de la liste. */
function useInscrireType() {
  const queryClient = useQueryClient();
  return (modifie: TypeDocument) =>
    queryClient.setQueriesData<TypeDocument[]>({ queryKey: clesTypesDocument.tout() }, (types) =>
      Array.isArray(types)
        ? types.map((type) => (type.id === modifie.id ? modifie : type))
        : types,
    );
}

/** Modification partielle, archivage compris (`archive: true`). Un template changé fait relire
 *  ceux du type : leur lecture en cache est celle de l'ancien fichier. */
export function useModifierTypeDocument() {
  const queryClient = useQueryClient();
  const invalider = useInvalidationReferentiel();
  const inscrire = useInscrireType();
  return useMutation<TypeDocument, ErreurApi, { id: number; corps: TypeDocumentMaj }>({
    mutationFn: ({ id, corps }) => modifierTypeDocument(id, corps),
    onSuccess: (type, { id, corps }) => {
      inscrire(type);
      invalider();
      if ("template_drive_file_id" in corps || "templates_contrat" in corps) {
        void queryClient.invalidateQueries({ queryKey: clesTypesDocument.balisesTemplates(id) });
      }
    },
  });
}

export function useSupprimerTypeDocument() {
  const invalider = useInvalidationReferentiel();
  return useMutation<null, ErreurApi, number>({
    mutationFn: supprimerTypeDocument,
    onSuccess: invalider,
  });
}

/** Place d'un type parmi les avenants. Les documents sont relus aussi : les avenants qu'ils
 *  proposent (`types_avenant_possibles`) dépendent de ces liens. */
export function useConfigurerAvenants() {
  const queryClient = useQueryClient();
  const invalider = useInvalidationReferentiel();
  const inscrire = useInscrireType();
  return useMutation<TypeDocument, ErreurApi, { id: number; corps: AvenantsTypeEcriture }>({
    mutationFn: ({ id, corps }) => configurerAvenants(id, corps),
    onSuccess: (type) => {
      inscrire(type);
      invalider();
      invaliderDocuments(queryClient);
    },
  });
}

/**
 * Remplacement intégral des balises qu'un type emploie. La sélection enregistrée est inscrite
 * aussitôt dans les listes de types en cache : le geste suivant (« Retirer » juste après « Les
 * ajouter ») part d'elle, et non d'une liste pas encore relue, qui effacerait en silence ce que
 * le premier venait d'ajouter.
 */
export function useRemplacerBalisesType(id: number) {
  const queryClient = useQueryClient();
  const invalider = useInvalidationReferentiel();
  return useMutation<Balise[], ErreurApi, number[]>({
    mutationFn: (baliseIds) => remplacerBalisesType(id, baliseIds),
    onSuccess: (balises) => {
      const balisesIds = balises.map((balise) => balise.id);
      queryClient.setQueriesData<TypeDocument[]>(
        { queryKey: clesTypesDocument.tout() },
        (types) =>
          Array.isArray(types)
            ? types.map((type) => (type.id === id ? { ...type, balises_ids: balisesIds } : type))
            : types,
      );
      invalider();
    },
    // Refusée parce qu'un template l'écrit : ce que l'écran en croyait est périmé, il relit.
    onError: (erreur) => {
      if (erreur.details?.raison === "balises_ecrites_dans_template") {
        void queryClient.invalidateQueries({ queryKey: clesTypesDocument.balisesTemplates(id) });
      }
    },
  });
}
