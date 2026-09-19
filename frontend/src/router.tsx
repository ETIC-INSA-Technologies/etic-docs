import { Navigate, type RouteObject } from "react-router-dom";
import { AccesAdmin } from "./app/AccesAdmin";
import { ErreurRoutage } from "./app/ErreurRoutage";
import { Layout } from "./app/Layout";
import { ProtectedRoute } from "./app/ProtectedRoute";
import { Root } from "./app/Root";
import { AuditPage } from "./pages/AuditPage";
import { AuthCallbackPage } from "./pages/AuthCallbackPage";
import { DocumentsPage } from "./pages/DocumentsPage";
import { EtudeDetailPage } from "./pages/EtudeDetailPage";
import { EtudesPage } from "./pages/EtudesPage";
import { IncoherencesPage } from "./pages/IncoherencesPage";
import { LoginPage } from "./pages/LoginPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { ParametresPage } from "./pages/ParametresPage";
import { TypesDocumentPage } from "./pages/TypesDocumentPage";

/**
 * Arbre de routes de l'admin, monté par `main.tsx` dans un DATA ROUTER
 * (`createBrowserRouter`, et non `<BrowserRouter>`) et réutilisé tel quel par le
 * test de l'arborescence — une route ajoutée ici y est donc couverte.
 * Ce n'est pas un détail de style : `useBlocker` (retenue d'une navigation qui
 * quitterait un formulaire modifié, cf. `useBlocageNavigation`) n'existe que
 * dans le data router. Voir ARCHITECTURE.md §8.
 *
 * Arborescence imposée par le contrat :
 *   Root (providers) → routes publiques → ProtectedRoute → AccesAdmin →
 *   Layout → PageBoundary (dans le Layout) → pages.
 *
 * `AccesAdmin` rend la page de profil à tout membre sans `eticdocs.manage`
 * (AUTH-08) : aucune page ci-dessous n'a donc de variante lecture seule.
 */
export const routes: RouteObject[] = [
  {
    path: "/",
    element: <Root />,
    errorElement: <ErreurRoutage />,
    children: [
      /* -- Public : accessible sans session (AUTH-01) -- */
      { path: "login", element: <LoginPage /> },
      { path: "auth/callback", element: <AuthCallbackPage /> },

      /* -- Protégé : aucun écran métier sans session SSO valide -- */
      {
        element: <ProtectedRoute />,
        children: [
          {
            /* -- Réservé à `eticdocs.manage`, profil pour les autres (AUTH-08) -- */
            element: <AccesAdmin />,
            children: [
              {
                element: <Layout />,
                children: [
                  { index: true, element: <Navigate to="/documents" replace /> },
                  { path: "documents", element: <DocumentsPage /> },
                  { path: "etudes", element: <EtudesPage /> },
                  // HUB-05 — cible du lien profond de la carte HubSpot
                  // (`ADMIN_BASE_URL/etudes/{id}`). Chemin CONTRACTUEL : le
                  // renommer casse la carte. Voir ARCHITECTURE.md §9.
                  { path: "etudes/:id", element: <EtudeDetailPage /> },
                  { path: "incoherences", element: <IncoherencesPage /> },
                  { path: "types-document", element: <TypesDocumentPage /> },
                  { path: "parametres", element: <ParametresPage /> },
                  { path: "audit", element: <AuditPage /> },
                  { path: "*", element: <NotFoundPage /> },
                ],
              },
            ],
          },
        ],
      },
    ],
  },
];
