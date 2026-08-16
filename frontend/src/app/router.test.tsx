/**
 * Test de fumée de l'arborescence de routes.
 *
 * Objectif : prouver que le squelette MONTE réellement — providers, data
 * router, contexte d'authentification, gardes — et que les deux invariants
 * structurants tiennent :
 *   • aucun écran métier sans session (AUTH-01) ;
 *   • le lien profond `/etudes/:id` (HUB-05) atteint bien sa page.
 * Un `tsc -b` vert ne dit rien de tout cela.
 */
import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { Outlet, RouterProvider, createMemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { creerQueryClient } from "../lib/queryClient";
import { AuthProvider } from "../auth/AuthProvider";
import { Layout } from "./Layout";
import { ProtectedRoute } from "./ProtectedRoute";
import { AuditPage } from "../pages/AuditPage";
import { DocumentsPage } from "../pages/DocumentsPage";
import { EtudeDetailPage } from "../pages/EtudeDetailPage";
import { LoginPage } from "../pages/LoginPage";
import type { Me } from "../types/api";

function reponseJson(corps: unknown, status = 200): Response {
  return new Response(JSON.stringify(corps), {
    status,
    headers: { "content-type": "application/json" },
  });
}

/**
 * Simule l'API : `me` selon la session voulue, listes vides ailleurs.
 *
 * Les formes de réponse suivent le CONTRAT (ARCHITECTURE.md §8) : le
 * référentiel et les paramètres renvoient un TABLEAU NU, les études, documents
 * et l'audit une enveloppe `Paginated`. Un simulacre uniforme masquerait
 * précisément l'écart que le contrat sert à révéler.
 */
const ROUTES_TABLEAU = ["/types-document", "/parametres"];

function simulerApi(me: Me | null) {
  vi.stubGlobal(
    "fetch",
    vi.fn((entree: RequestInfo | URL) => {
      const url = String(entree);
      if (url.includes("/auth/me")) {
        return Promise.resolve(
          me
            ? reponseJson(me)
            : reponseJson({ error: { code: "unauthenticated", message: "Non authentifié." } }, 401),
        );
      }
      if (ROUTES_TABLEAU.some((chemin) => url.includes(chemin))) {
        return Promise.resolve(reponseJson([]));
      }
      return Promise.resolve(reponseJson({ items: [], total: 0, limit: 25, offset: 0 }));
    }),
  );
}

/** Reproduit l'imbrication réelle du routeur : Root → protégé → Layout → pages. */
function rendreA(chemin: string) {
  const routes = [
    {
      path: "/",
      // Équivalent de `Root`, avec un QueryClient neuf par test pour qu'aucun
      // cache ne fuite d'un cas à l'autre.
      element: (
        <QueryClientProvider client={creerQueryClient()}>
          <AuthProvider>
            <Outlet />
          </AuthProvider>
        </QueryClientProvider>
      ),
      children: [
        { path: "login", element: <LoginPage /> },
        {
          element: <ProtectedRoute />,
          children: [
            {
              element: <Layout />,
              children: [
                { path: "documents", element: <DocumentsPage /> },
                { path: "etudes/:id", element: <EtudeDetailPage /> },
                { path: "audit", element: <AuditPage /> },
              ],
            },
          ],
        },
      ],
    },
  ];
  const router = createMemoryRouter(routes, { initialEntries: [chemin] });
  return render(<RouterProvider router={router} />);
}

// `origine` distingue la session SSO de l'admin d'une requête signée de la
// carte HubSpot (AUTH-03) ; le champ est REQUIS au contrat.
const MEMBRE_MANAGE: Me = {
  membre_id: "m-1",
  email: "tresorier@etic-insa.com",
  permissions: ["eticdocs.read", "eticdocs.manage"],
  is_superadmin: false,
  origine: "admin",
};

const MEMBRE_SANS_DROIT: Me = {
  membre_id: "m-2",
  email: "membre@etic-insa.com",
  permissions: [],
  is_superadmin: false,
  origine: "admin",
};

describe("arborescence de routes", () => {
  it("renvoie vers l'écran SSO quand aucune session n'est ouverte (AUTH-01)", async () => {
    simulerApi(null);
    rendreA("/documents");

    expect(await screen.findByTestId("bouton-sso")).toBeDefined();
    // Aucun écran métier n'a été rendu.
    expect(screen.queryByText("Explorateur de documents")).toBeNull();
  });

  it("rend l'explorateur avec un état vide explicite, jamais un écran blanc (ADM-01, NFR-06)", async () => {
    simulerApi(MEMBRE_MANAGE);
    rendreA("/documents");

    expect(await screen.findByText("Explorateur de documents")).toBeDefined();
    expect(await screen.findByText("Aucun document référencé")).toBeDefined();
  });

  it("sert le lien profond /etudes/:id de la carte HubSpot (HUB-05)", async () => {
    simulerApi(MEMBRE_MANAGE);
    rendreA("/etudes/42");

    expect(await screen.findByText("Fraîcheur de la synchronisation")).toBeDefined();
  });

  it("annonce l'accès refusé plutôt qu'une page vide pour un compte sans droit", async () => {
    simulerApi(MEMBRE_SANS_DROIT);
    rendreA("/audit");

    expect(await screen.findByText("Accès non autorisé")).toBeDefined();
  });

  it("garde la navigation visible sur une page consultée (la frontière n'a pas sauté)", async () => {
    simulerApi(MEMBRE_MANAGE);
    rendreA("/documents");

    await waitFor(() => expect(screen.getByText("Journal d'audit")).toBeDefined());
  });
});
