/**
 * Harnais de rendu des tests d'écran.
 *
 * Monte une page dans son environnement RÉEL — QueryClient neuf, contexte
 * d'authentification, data router — parce que les défauts que ces tests doivent
 * attraper (masquage des actions d'écriture, pagination, rendu d'un refus de
 * validation) vivent tous dans l'interaction entre la page, ses droits et l'URL.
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
import { AuthProvider } from "../auth/AuthProvider";
import { creerQueryClient } from "../lib/queryClient";
import type { Me } from "../types/api";

export const MEMBRE_MANAGE: Me = {
  membre_id: "m-1",
  email: "tresorier@etic-insa.com",
  permissions: ["eticdocs.read", "eticdocs.manage"],
  is_superadmin: false,
  origine: "admin",
};

export const MEMBRE_READ: Me = {
  membre_id: "m-2",
  email: "lecteur@etic-insa.com",
  permissions: ["eticdocs.read"],
  is_superadmin: false,
  origine: "admin",
};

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

export interface SimulationApi {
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
          <QueryClientProvider client={creerQueryClient()}>
            <AuthProvider>
              <Outlet />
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
