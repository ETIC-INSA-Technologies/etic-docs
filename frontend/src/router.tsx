import { Navigate, type RouteObject } from "react-router-dom";
import { AccesAdmin } from "./app/AccesAdmin";
import { ErreurRoutage } from "./app/ErreurRoutage";
import { Layout } from "./app/Layout";
import { ProtectedRoute } from "./app/ProtectedRoute";
import { ErreurDepot, RacineDepot } from "./app/RacineDepot";
import { Root } from "./app/Root";
import { AuditPage } from "./pages/AuditPage";
import { BalisesPage } from "./pages/BalisesPage";
import { CorrespondanceHubSpotPage } from "./pages/CorrespondanceHubSpotPage";
import { DepotPhasagePage } from "./pages/DepotPhasagePage";
import { DocumentsPage } from "./pages/DocumentsPage";
import { ErreursPage } from "./pages/ErreursPage";
import { EtudeDetailPage } from "./pages/EtudeDetailPage";
import { EtudesPage } from "./pages/EtudesPage";
import { IncoherencesPage } from "./pages/IncoherencesPage";
import { LoginPage } from "./pages/LoginPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { ParametresOnglets } from "./pages/ParametresOnglets";
import { ParametresPage } from "./pages/ParametresPage";
import { PromptsIaPage } from "./pages/PromptsIaPage";
import { TypeDocumentPage } from "./pages/TypeDocumentPage";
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
  /* -- Page de dépôt du phasage (AUTH-09) : hors de l'arbre de session --------
   *
   * Chemin CONTRACTUEL : le backend compose le lien de dépôt
   * (`ADMIN_BASE_URL/phasage/depot#jeton=…`) et la carte l'ouvre dans une fenêtre
   * HubSpot. Le renommer casse le parcours de dépôt — et l'exception d'iframe de
   * `nginx.conf` comme `permittedUrls.iframe` de la carte, qui le nomment.
   *
   * Montée sous `RacineDepot` et NON sous `Root` : le jeton du lien fait toute
   * l'authentification, la page n'a pas de session, et l'`AuthProvider` de
   * `Root` renverrait son titulaire vers le SSO (AUTH-08 — ce n'est pas un écran
   * de l'admin). Elle n'a donc ni `ProtectedRoute`, ni `Layout`, ni navigation.
   */
  {
    path: "/phasage/depot",
    element: <RacineDepot />,
    errorElement: <ErreurDepot />,
    children: [{ index: true, element: <DepotPhasagePage /> }],
  },
  {
    path: "/",
    element: <Root />,
    errorElement: <ErreurRoutage />,
    children: [
      /* -- Public : accessible sans session (AUTH-01). Un échec du SSO y revient
       *    avec `?erreur=<code>` (le retour du SSO, lui, est `/api/v1/auth/callback`,
       *    servi par le backend). -- */
      { path: "login", element: <LoginPage /> },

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
                  { path: "types-document/:id", element: <TypeDocumentPage /> },
                  { path: "balises", element: <BalisesPage /> },
                  {
                    path: "parametres",
                    element: <ParametresOnglets />,
                    children: [
                      { index: true, element: <ParametresPage /> },
                      { path: "correspondance-hubspot", element: <CorrespondanceHubSpotPage /> },
                      { path: "prompts-ia", element: <PromptsIaPage /> },
                    ],
                  },
                  // Ancienne adresse de la correspondance, avant qu'elle rejoigne les paramètres.
                  {
                    path: "correspondance-hubspot",
                    element: <Navigate to="/parametres/correspondance-hubspot" replace />,
                  },
                  { path: "audit", element: <AuditPage /> },
                  { path: "erreurs", element: <ErreursPage /> },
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
