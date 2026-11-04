/**
 * Test de fumée de l'arborescence de routes.
 *
 * Objectif : prouver que le squelette MONTE réellement — providers, data
 * router, contexte d'authentification, barrières — et que les invariants
 * structurants tiennent :
 *   • aucun écran métier sans session (AUTH-01) ;
 *   • aucun écran métier sans `eticdocs.manage` : les autres membres voient
 *     leur page de profil, quelle que soit l'URL (AUTH-08) ;
 *   • le lien profond `/etudes/:id` (HUB-05) atteint bien sa page.
 * Un `tsc -b` vert ne dit rien de tout cela.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { routes } from "../router";
import { ETAT_PHASAGE_VIDE, ETUDE, JSON_ETUDE, MEMBRE_MANAGE, reponseJson } from "../test/rendu";
import type { Me } from "../types/api";

/**
 * Simule l'API : `me` selon la session voulue, listes vides ailleurs.
 *
 * Les formes de réponse suivent le CONTRAT (ARCHITECTURE.md §8) : le
 * référentiel et les paramètres renvoient un TABLEAU NU, les études, documents
 * et l'audit une enveloppe `Paginated`. Un simulacre uniforme masquerait
 * précisément l'écart que le contrat sert à révéler.
 */
const ROUTES_TABLEAU = ["/types-document", "/parametres", "/balises", "/prompts-ia"];

function simulerApi(me: Me | null) {
  const appels: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((entree: RequestInfo | URL) => {
      const url = String(entree);
      appels.push(url);
      if (url.includes("/auth/me")) {
        return Promise.resolve(
          me
            ? reponseJson(me)
            : reponseJson({ error: { code: "unauthenticated", message: "Non authentifié." } }, 401),
        );
      }
      // Lien profond de la carte HubSpot : une vraie étude, pour que la page
      // se rende jusqu'au bout plutôt que sur un simulacre de liste.
      if (url.endsWith("/etudes/42/json")) return Promise.resolve(reponseJson(JSON_ETUDE));
      // L'onglet « Phasage technique » lit l'état de l'analyse : une étude sans
      // analyse, ce qui n'est PAS une erreur (ADM-06).
      if (url.includes("/api/v1/phasage")) return Promise.resolve(reponseJson(ETAT_PHASAGE_VIDE));
      if (url.endsWith("/etudes/42")) return Promise.resolve(reponseJson(ETUDE));
      // Catalogue des sources de balises : un objet, servi sous le préfixe d'une liste.
      if (url.includes("/api/v1/correspondance-hubspot")) {
        return Promise.resolve(reponseJson({ entrees: [], avertissements: [] }));
      }
      if (url.includes("/balises/sources")) {
        return Promise.resolve(reponseJson({ provenances: [], sources: [], formats_propriete: [] }));
      }
      if (ROUTES_TABLEAU.some((chemin) => url.includes(chemin))) {
        return Promise.resolve(reponseJson([]));
      }
      return Promise.resolve(reponseJson({ items: [], total: 0, limit: 25, offset: 0 }));
    }),
  );
  return appels;
}

/** Monte les VRAIES routes de l'application (`src/router.tsx`) : Root → protégé →
 *  accès admin → Layout → pages. `Root` crée son QueryClient au montage, donc un
 *  cache neuf par test. */
function rendreA(chemin: string) {
  const router = createMemoryRouter(routes, { initialEntries: [chemin] });
  return render(<RouterProvider router={router} />);
}

const MEMBRE_READ: Me = {
  membre_id: "m-3",
  email: "lecteur@etic-insa.com",
  nom_affichage: "Dominique Lecture",
  permissions: ["eticdocs.read"],
  is_superadmin: false,
};

const MEMBRE_WRITE: Me = {
  membre_id: "m-4",
  email: "charge@etic-insa.com",
  nom_affichage: "Alex Utilisation",
  permissions: ["eticdocs.read", "eticdocs.write"],
  is_superadmin: false,
};

const MEMBRE_SANS_DROIT: Me = {
  membre_id: "m-2",
  email: "membre@etic-insa.com",
  permissions: [],
  is_superadmin: false,
};

describe("arborescence de routes", () => {
  it("renvoie vers l'écran SSO quand aucune session n'est ouverte (AUTH-01)", async () => {
    simulerApi(null);
    rendreA("/documents");

    expect(await screen.findByTestId("bouton-sso")).toBeDefined();
    // Aucun écran métier n'a été rendu.
    expect(screen.queryByText("Explorateur de documents")).toBeNull();
  });

  it("dit pourquoi le SSO a échoué, d'après le seul code de l'URL (AUTH-01)", async () => {
    simulerApi(null);
    rendreA("/login?erreur=account_alumni");

    expect((await screen.findByTestId("erreur-connexion")).textContent).toMatch(
      /anciens membres/,
    );
    expect(screen.getByTestId("bouton-sso")).toBeDefined();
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

    expect(await screen.findByRole("tab", { name: "Contenu de l'étude" })).toBeDefined();
  });

  it("sert la page de dépôt du phasage sans session, hors de l'admin (AUTH-09)", async () => {
    const appels = simulerApi(null);
    // Jeton de la forme émise (43 caractères URL-safe) : la page ne lit pas les autres.
    rendreA(`/phasage/depot#jeton=${"A".repeat(43)}`);

    // Ni redirection vers le SSO, ni navigation : le jeton du lien suffit.
    expect(
      await screen.findByRole("button", { name: "Déposer et lancer l'analyse" }),
    ).toBeDefined();
    expect(screen.queryByTestId("bouton-sso")).toBeNull();
    expect(screen.queryByRole("navigation")).toBeNull();
    // La session n'est même pas constatée : cette page n'en a pas.
    expect(appels.some((url) => url.includes("/auth/me"))).toBe(false);
  });

  it("rend la page de profil à un read, sans navigation ni appel de données (AUTH-08)", async () => {
    const appels = simulerApi(MEMBRE_READ);
    // Le lien profond de la carte : un read qui le suit arrive sur son profil.
    rendreA("/etudes/42");

    expect(await screen.findByText("Dominique Lecture")).toBeDefined();
    expect(screen.getByText("lecture (eticdocs.read)")).toBeDefined();
    expect(screen.getByText(/se consultent depuis la fiche transaction HubSpot/)).toBeDefined();
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(screen.queryByRole("button", { name: "Resynchroniser depuis HubSpot" })).toBeNull();
    // Aucune requête de données : seul le profil de session a été demandé.
    expect(appels.every((url) => url.includes("/auth/me"))).toBe(true);
  });

  it("rend la page de profil à un write, orienté vers la carte (AUTH-08)", async () => {
    const appels = simulerApi(MEMBRE_WRITE);
    rendreA("/etudes/42");

    expect(await screen.findByText("Alex Utilisation")).toBeDefined();
    expect(screen.getByText("utilisation (eticdocs.write)")).toBeDefined();
    expect(screen.getByText(/se créent, se resynchronisent et se consultent/)).toBeDefined();
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(appels.every((url) => url.includes("/auth/me"))).toBe(true);
  });

  it("rend la page de profil à un membre sans droit, qui peut se déconnecter (AUTH-08)", async () => {
    const appels = simulerApi(MEMBRE_SANS_DROIT);
    rendreA("/audit");

    expect(await screen.findByText("Aucun droit ETIC Docs n'est attribué à ce compte.")).toBeDefined();
    expect(screen.queryByText(/fiche transaction HubSpot/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Se déconnecter" }));

    await waitFor(() => expect(appels.some((url) => url.includes("/auth/logout"))).toBe(true));
  });

  it("sert le référentiel des balises, entre les types de documents et les paramètres", async () => {
    simulerApi(MEMBRE_MANAGE);
    rendreA("/balises");

    expect(await screen.findByText("Aucune balise")).toBeDefined();
    const entrees = screen
      .getAllByRole("link")
      .map((lien) => lien.textContent)
      .filter((texte) => ["Types de documents", "Balises", "Paramètres"].includes(texte ?? ""));
    expect(entrees).toEqual(["Types de documents", "Balises", "Paramètres"]);
    expect(screen.getByRole("link", { name: "Balises" }).getAttribute("aria-current")).toBe("page");
  });

  it("range la correspondance HubSpot et les prompts IA en sous-pages des paramètres", async () => {
    simulerApi(MEMBRE_MANAGE);
    rendreA("/correspondance-hubspot");

    // L'ancienne adresse mène à la sous-page ; le menu ne garde que « Paramètres », actif.
    expect(
      await screen.findByRole("heading", { name: "Correspondance HubSpot" }),
    ).toBeDefined();
    const sousPages = within(screen.getByRole("navigation", { name: "Paramètres" }));
    expect(sousPages.getAllByRole("link").map((lien) => lien.textContent)).toEqual([
      "Généraux",
      "Correspondance HubSpot",
      "Prompts IA",
    ]);
    expect(
      sousPages.getByRole("link", { name: "Correspondance HubSpot" }).getAttribute("aria-current"),
    ).toBe("page");
    const menu = within(screen.getByRole("navigation", { name: "Navigation principale" }));
    expect(menu.queryByRole("link", { name: "Correspondance HubSpot" })).toBeNull();
    expect(menu.getByRole("link", { name: "Paramètres" }).getAttribute("aria-current")).toBe(
      "page",
    );

    fireEvent.click(sousPages.getByRole("link", { name: "Prompts IA" }));
    expect(await screen.findByRole("heading", { name: "Prompts IA" })).toBeDefined();
  });

  it("garde la navigation visible sur une page consultée (la frontière n'a pas sauté)", async () => {
    simulerApi(MEMBRE_MANAGE);
    rendreA("/documents");

    await waitFor(() => expect(screen.getByText("Journal d'audit")).toBeDefined());
  });

  it("écrit le lien actif en accent foncé : l'orange seul n'atteint pas 4,5:1 sur son fond", async () => {
    simulerApi(MEMBRE_MANAGE);
    rendreA("/documents");

    const actif = await screen.findByRole("link", { name: "Documents" });
    expect(actif.getAttribute("aria-current")).toBe("page");
    const classes = actif.className.split(/\s+/);
    expect(classes).toContain("text-accent-fort");
    expect(classes).not.toContain("text-accent");
  });
});
