/**
 * Harnais de rendu des tests d'écran.
 *
 * Monte une page dans son environnement RÉEL — QueryClient neuf, contexte
 * d'authentification, data router — parce que les défauts que ces tests doivent
 * attraper (pagination, rendu d'un refus de validation) vivent tous dans
 * l'interaction entre la page, sa session et l'URL.
 *
 * Les pages y sont rendues SANS la barrière `AccesAdmin` : l'accès lui-même est
 * couvert par `app/router.test.tsx`, et une page ne connaît qu'un `manage`.
 * Rendre le composant nu en passant des props laisserait passer exactement ceux
 * que l'audit a trouvés.
 *
 * L'API est simulée au niveau de `fetch`, jamais en remplaçant un hook : c'est
 * le vrai client HTTP, le vrai contrat et les vraies formes de réponse qui sont
 * traversés.
 */
import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { Outlet, RouterProvider, createMemoryRouter } from "react-router-dom";
import type { ReactElement } from "react";
import { vi } from "vitest";
import { AuthProvider } from "@etic-insa/auth";
import { ErrorBannerProvider, LienProvider } from "@etic-insa/ui";
import { PREFIXE_AUTH } from "../api/client";
import { LienRouteur } from "../app/LienRouteur";
import { decrireErreurDocs } from "../lib/erreurs";
import { creerQueryClient } from "../lib/queryClient";
import type { AnalysePhasage, EtatPhasage, Etude, EtudeJson, Me, TypeDocument } from "../types/api";

export const MEMBRE_MANAGE: Me = {
  membre_id: "m-1",
  email: "tresorier@etic-insa.com",
  permissions: ["eticdocs.read", "eticdocs.manage"],
  is_superadmin: false,
};

/** Étude et JSON d'étude cohérents, pour les tests qui rendent la page d'une étude.
 *  `satisfies` les confronte au contrat généré : un champ ajouté ou renommé côté API
 *  casse la compilation ici au lieu de laisser les tests tourner sur une forme périmée. */
export const ETUDE = {
  id: 42,
  numero: "0421",
  hubspot_deal_id: "DEAL-0421",
  type_contrat: "CE",
  titre: "Site vitrine",
  convention_cadre_id: null,
  created_at: "2026-09-01T10:00:00Z",
  updated_at: "2026-09-01T10:00:00Z",
  type_contrat_libelle: "Convention d'étude",
  lien_hubspot: "https://app.hubspot.com/contacts/1000001/record/0-3/DEAL-0421",
} satisfies Etude;

export const JSON_ETUDE = {
  etude_id: 42,
  schema_version: 7,
  payload: {
    schema_version: 7,
    etude: {
      numero: "0421",
      hubspot_deal_id: "DEAL-0421",
      type_contrat: "CE",
      titre: "Site vitrine",
    },
    // Champs optionnels à `null`, comme le serveur les renvoie : un `model_dump`
    // Pydantic sérialise TOUS les champs, pas seulement ceux qui sont renseignés.
    synthese: { description: "Refonte du site", objectifs: null, limites: null },
    transaction: {
      montant: null,
      montant_total_sans_frais: null,
      montant_frais_gestion: null,
      montant_eco_participation: null,
    },
    dates: { signature: null, fin_etude: null },
    phases: [],
    livrables: [],
    elements_client: [],
    totaux: { prix_total: 0, nb_jeh_total: 0, nb_jeh_factures: 0, jeh_par_intervenant: [] },
    personnes: { intervenants: [], clients: [] },
    // Blocs alimentés par l'application d'une analyse de phasage (PHA-06) : vides
    // tant qu'aucune ne l'a été, ce qui est l'état normal d'une étude neuve.
    phasage: { analyse_id: null, applique_le: null, fichier: null },
    sync: { synchronise_le: "2026-09-01T10:00:00Z" },
  },
  fraicheur: {
    sync_at: "2026-09-01T10:00:00Z",
    age_secondes: 120,
    perimee: false,
    seuil_secondes: 86400,
  },
  updated_at: "2026-09-01T10:00:00Z",
} satisfies EtudeJson;

/**
 * Analyse de phasage neuve, telle que le serveur la rend au sortir d'un dépôt
 * (PHA-03). Les tests en dérivent leurs variantes (`{ ...ANALYSE, etat: "prete" }`) :
 * `satisfies` confronte la forme au contrat, un champ renommé côté API casse la
 * compilation ici plutôt que de laisser un test tourner sur une forme périmée.
 */
export const ANALYSE = {
  id: 7,
  etude_id: 42,
  etat: "en_cours",
  etat_libelle: "Analyse en cours",
  fichier: "phasage-technique.pdf",
  lien_drive: "https://drive.google.com/open?id=drive-phasage",
  source: "phasage",
  source_libelle: "Phasage technique",
  document_id: null,
  resultat: null,
  manques: [],
  ecarts: [],
  issues: [],
  prix_jeh_defaut: null,
  erreur: null,
  contexte: null,
  repartition: null,
  modele: null,
  nb_appels_ia: 0,
  duree_analyse_s: null,
  applique_le: null,
  avertissement: null,
  created_at: "2026-09-20T09:00:00Z",
  updated_at: "2026-09-20T09:00:00Z",
  apercu: null,
} satisfies AnalysePhasage;

/** Étude qui attend un phasage et n'en a jamais reçu : le cas de départ, et NON
 *  une erreur (`analyse: null`). */
export const ETAT_PHASAGE_VIDE = {
  analyse: null,
  phasage_attendu: true,
  // Celles d'une étude CE : ni BC, ni CC.
  natures: ["phasage", "PC", "CE"],
  depot_possible: true,
  documents_analysables: [],
} satisfies EtatPhasage;

/** Un type de document générable (CE, modifié à volonté) : la fabrique commune des tests. */
export function typeDocument(
  modifications: Partial<TypeDocument> & { id: number; code: string },
): TypeDocument {
  return {
    code_affiche: modifications.code,
    libelle: "Convention d'étude",
    famille: "contractuel",
    famille_libelle: "Contractuel",
    role_destinataire: "signataire",
    role_destinataire_libelle: "Signataire des documents légaux",
    template_drive_file_id: "DRIVE-DOC-CE",
    generable: true,
    contrats_generables: modifications.generable === false ? [] : ["CE", "CC", "BC"],
    archive: false,
    accepte_avenants: false,
    types_parents_ids: [],
    types_avenant_ids: [],
    balises_ids: [],
    nature: null,
    reference: false,
    cible: modifications.famille === "intervenant" ? "intervenant" : "etude",
    templates_contrat: {},
    created_at: "2026-08-15T00:00:00Z",
    updated_at: "2026-08-15T00:00:00Z",
    ...modifications,
  };
}

export function reponseJson(corps: unknown, status = 200): Response {
  return new Response(JSON.stringify(corps), {
    status,
    headers: { "content-type": "application/json" },
  });
}

/** Enveloppe d'erreur du backend (`ARCHITECTURE.md` §3.3), forme exacte. */
export function reponseErreur(
  code: string,
  status: number,
  details: Record<string, unknown> = {},
): Response {
  return reponseJson({ error: { code, message: `Refus : ${code}.`, details } }, status);
}

interface SimulationApi {
  /** Toutes les requêtes émises, dans l'ordre — URL et méthode. */
  appels: { url: string; methode: string }[];
}

/**
 * Simule l'API. `routes` associe un fragment d'URL à une réponse ; la première
 * correspondance gagne, et tout le reste retombe sur une liste vide.
 */
export function simulerApi(
  me: Me | null,
  routes: [string, (url: string, init?: RequestInit) => Response][] = [],
): SimulationApi {
  const simulation: SimulationApi = { appels: [] };
  vi.stubGlobal(
    "fetch",
    vi.fn((entree: RequestInfo | URL, init?: RequestInit) => {
      const url = String(entree);
      simulation.appels.push({ url, methode: init?.method ?? "GET" });
      if (url.includes("/auth/me")) {
        return Promise.resolve(
          me
            ? reponseJson(me)
            : reponseErreur("unauthenticated", 401),
        );
      }
      for (const [fragment, reponse] of routes) {
        if (url.includes(fragment)) return Promise.resolve(reponse(url, init));
      }
      return Promise.resolve(reponseJson({ items: [], total: 0, limit: 25, offset: 0 }));
    }),
  );
  return simulation;
}

/**
 * Le client de requêtes de l'application, sa politique de nouvelle tentative comprise, mais
 * sans le délai d'une seconde qui la précède : un test qui simule une panne n'attend pas une
 * vraie seconde (attente réelle, qui échouait sous charge), il attend l'état d'échec.
 */
function clientDeTest() {
  const client = creerQueryClient();
  const defauts = client.getDefaultOptions();
  client.setDefaultOptions({ ...defauts, queries: { ...defauts.queries, retryDelay: 0 } });
  return client;
}

/**
 * Rend une page à l'intérieur des providers, sur l'URL demandée.
 *
 * `motif` est le patron de route : il doit être donné dès que la page lit un
 * paramètre d'URL (`/etudes/:id`), sinon `useParams` ne rend rien et la page
 * s'affiche vide pour une mauvaise raison.
 */
export function rendrePage(element: ReactElement, chemin = "/", motif = "*") {
  const router = createMemoryRouter(
    [
      {
        path: "/",
        element: (
          <QueryClientProvider client={clientDeTest()}>
            <AuthProvider prefixe={PREFIXE_AUTH}>
              {/* Comme `Root` : les liens d'@etic-insa/ui naviguent par le routeur, et les
                  bandeaux d'erreur taisent le code machine. */}
              <ErrorBannerProvider masquerCode decrire={decrireErreurDocs}>
                <LienProvider lien={LienRouteur}>
                  <Outlet />
                </LienProvider>
              </ErrorBannerProvider>
            </AuthProvider>
          </QueryClientProvider>
        ),
        children: [{ path: motif, element }],
      },
    ],
    { initialEntries: [chemin] },
  );
  return { ...render(<RouterProvider router={router} />), router };
}

/**
 * Rend une page HORS de tout contexte d'identité — le client de requêtes, et
 * rien d'autre.
 *
 * Réservé à la page de dépôt du phasage (AUTH-09), qui vit sous `RacineDepot` :
 * la monter avec `AuthProvider` ferait passer les tests à côté de ce qu'elle a
 * de particulier, à savoir qu'elle n'appelle jamais `GET /auth/me` et qu'un 401
 * n'y déclenche aucune redirection vers le SSO.
 */
export function rendrePageNue(element: ReactElement, chemin = "/", motif = "*") {
  const router = createMemoryRouter(
    [
      {
        path: "/",
        element: (
          <QueryClientProvider client={clientDeTest()}>
            <ErrorBannerProvider masquerCode decrire={decrireErreurDocs}>
              <Outlet />
            </ErrorBannerProvider>
          </QueryClientProvider>
        ),
        children: [{ path: motif, element }],
      },
    ],
    { initialEntries: [chemin] },
  );
  return { ...render(<RouterProvider router={router} />), router };
}
