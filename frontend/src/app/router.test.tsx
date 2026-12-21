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

function simulerApi(me: Me | null, erreursOuvertes = 0, incoherencesOuvertes = 0) {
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
      // L'onglet « Analyse » lit l'état de l'analyse : une étude sans
      // analyse, ce qui n'est PAS une erreur (ADM-06).
      // La page de dépôt lit le contexte et les natures que l'étude du lien admet.
      if (url.includes("/api/v1/phasage/depot/contexte")) {
        return Promise.resolve(reponseJson({ contexte: null, natures: ["phasage", "PC", "CE"] }));
      }
      if (url.includes("/api/v1/phasage")) return Promise.resolve(reponseJson(ETAT_PHASAGE_VIDE));
      if (url.endsWith("/etudes/42")) return Promise.resolve(reponseJson(ETUDE));
      // Catalogue des sources de balises : un objet, servi sous le préfixe d'une liste.
      if (url.includes("/api/v1/correspondance-hubspot")) {
        return Promise.resolve(reponseJson({ entrees: [], avertissements: [] }));
      }
      if (url.includes("/balises/sources")) {
        return Promise.resolve(reponseJson({ provenances: [], sources: [], formats_propriete: [] }));
      }
      // Compteur de la navigation : les erreurs ouvertes, lues par leur total, une critique en
      // plus des `erreursOuvertes` dès qu'il y en a ; des avertissements qu'il ne doit pas lire.
      if (url.includes("/api/v1/erreurs")) {
        const niveau = new URL(url, "http://x").searchParams.get("niveau");
        const total =
          niveau === "error"
            ? erreursOuvertes
            : niveau === "critical"
              ? Math.min(erreursOuvertes, 1)
              : 99;
        return Promise.resolve(reponseJson({ items: [], total, limit: 1, offset: 0 }));
      }
      // Compteur de la navigation : les incohérences ouvertes, lues par leur total.
      if (url.includes("/api/v1/incoherences?")) {
        const ouvertes = url.includes("ouvertes_seulement=true");
        return Promise.resolve(
          reponseJson({ items: [], total: ouvertes ? incoherencesOuvertes : 9, limit: 1, offset: 0 }),
        );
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
    expect(screen.queryByRole("heading", { name: "Documents" })).toBeNull();
  });

  it("dit pourquoi le SSO a échoué, d'après le seul code de l'URL (AUTH-01)", async () => {
    simulerApi(null);
    rendreA("/login?erreur=account_alumni");

    expect(await screen.findByText(/anciens membres/)).toBeDefined();
    expect(await screen.findByTestId("bouton-sso")).toBeDefined();
  });

  it("rend l'explorateur avec un état vide explicite, jamais un écran blanc (ADM-01, NFR-06)", async () => {
    simulerApi(MEMBRE_MANAGE);
    rendreA("/documents");

    expect(await screen.findByRole("heading", { name: "Documents", level: 1 })).toBeDefined();
    expect(await screen.findByText("Aucun document référencé")).toBeDefined();
  });

  it("sert le lien profond /etudes/:id de la carte HubSpot (HUB-05)", async () => {
    simulerApi(MEMBRE_MANAGE);
    rendreA("/etudes/42");

    expect(await screen.findByRole("tab", { name: "Aperçu", selected: true })).toBeDefined();
  });

  it("sert chaque onglet de la fiche d'une étude à son adresse", async () => {
    simulerApi(MEMBRE_MANAGE);
    rendreA("/etudes/42/phasage");
    expect(await screen.findByRole("tab", { name: "Analyse", selected: true })).toBeDefined();
  });

  it("sert la génération d'un document d'une étude sur sa propre page", async () => {
    simulerApi(MEMBRE_MANAGE);
    rendreA("/etudes/42/documents/nouveau");
    expect(await screen.findByRole("heading", { name: "Nouveau document" })).toBeDefined();
  });

  it("sert la page de dépôt du phasage sans session, hors de l'admin (AUTH-09)", async () => {
    const appels = simulerApi(null);
    // Jeton de la forme émise (43 caractères URL-safe) : la page ne lit pas les autres.
    rendreA(`/phasage/depot#jeton=${"A".repeat(43)}`);

    // Ni redirection vers le SSO, ni navigation : le jeton du lien suffit.
    expect(
      await screen.findByRole("button", { name: "Déposer le document" }),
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

    expect(
      await screen.findByRole("heading", { name: "Pas d'accès à l'administration" }),
    ).toBeDefined();
    expect(screen.getByText("Dominique Lecture")).toBeDefined();
    expect(screen.getByText("Lecture")).toBeDefined();
    expect(screen.getByText(/se consultent depuis la carte ETIC Docs de la transaction/)).toBeDefined();
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(screen.queryByRole("button", { name: "Resynchroniser depuis HubSpot" })).toBeNull();
    // Aucune requête de données : seul le profil de session a été demandé.
    expect(appels.every((url) => url.includes("/auth/me"))).toBe(true);
  });

  it("rend la page de profil à un write, orienté vers la carte (AUTH-08)", async () => {
    const appels = simulerApi(MEMBRE_WRITE);
    rendreA("/etudes/42");

    expect(await screen.findByText("Alex Utilisation")).toBeDefined();
    expect(screen.getByText("Utilisation")).toBeDefined();
    expect(screen.getByText(/se créent, se synchronisent et se consultent/)).toBeDefined();
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(appels.every((url) => url.includes("/auth/me"))).toBe(true);
  });

  it("rend la page de profil à un membre sans droit, qui peut se déconnecter (AUTH-08)", async () => {
    const appels = simulerApi(MEMBRE_SANS_DROIT);
    rendreA("/audit");

    expect(await screen.findByText("Aucun droit ETIC Docs n'est attribué à ce compte.")).toBeDefined();
    expect(screen.queryByText(/transaction HubSpot/)).toBeNull();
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
    // Un seul titre, celui des paramètres ; l'onglet nomme la sous-page.
    expect(await screen.findByRole("heading", { level: 1, name: "Paramètres" })).toBeDefined();
    const sousPages = within(screen.getByRole("navigation", { name: "Paramètres" }));
    expect(sousPages.getAllByRole("link").map((lien) => lien.textContent)).toEqual([
      "Généraux",
      "Correspondance HubSpot",
      "Analyse IA",
    ]);
    expect(
      sousPages.getByRole("link", { name: "Correspondance HubSpot" }).getAttribute("aria-current"),
    ).toBe("page");
    const menu = within(screen.getByRole("navigation", { name: "Navigation principale" }));
    expect(menu.queryByRole("link", { name: "Correspondance HubSpot" })).toBeNull();
    expect(menu.getByRole("link", { name: "Paramètres" }).getAttribute("aria-current")).toBe(
      "page",
    );

    fireEvent.click(sousPages.getByRole("link", { name: "Analyse IA" }));
    expect(await screen.findByText("Aucun prompt réglable")).toBeDefined();
    expect(
      sousPages.getByRole("link", { name: "Analyse IA" }).getAttribute("aria-current"),
    ).toBe("page");
  });

  it("garde la navigation visible sur une page consultée (la frontière n'a pas sauté)", async () => {
    simulerApi(MEMBRE_MANAGE);
    rendreA("/documents");

    const menu = within(await screen.findByRole("navigation", { name: "Navigation principale" }));
    expect(menu.getByRole("link", { name: "Journal" })).toBeDefined();
    expect(menu.getByRole("link", { name: "Documents" }).getAttribute("aria-current")).toBe("page");
  });

  it("accueille sur les études, dans une navigation en trois sections", async () => {
    simulerApi(MEMBRE_MANAGE);
    rendreA("/");

    const menu = within(await screen.findByRole("navigation", { name: "Navigation principale" }));
    await waitFor(() =>
      expect(menu.getByRole("link", { name: "Études" }).getAttribute("aria-current")).toBe("page"),
    );
    for (const section of ["Travail courant", "Configuration", "Suivi"]) {
      expect(menu.getByText(section)).toBeDefined();
    }
    expect(menu.getAllByRole("link").map((lien) => lien.textContent)).toEqual([
      "Études",
      "Documents",
      "Incohérences",
      "Types de documents",
      "Balises",
      "Paramètres",
      "Journal",
      "Erreurs",
    ]);
  });

  it("compte les erreurs ouvertes, sans les avertissements, dans l'entrée du journal des erreurs", async () => {
    const appels = simulerApi(MEMBRE_MANAGE, 4);
    rendreA("/etudes");

    const menu = within(await screen.findByRole("navigation", { name: "Navigation principale" }));
    // 4 erreurs et 1 critique ; les avertissements ouverts ne comptent pas.
    expect(await menu.findByRole("link", { name: "Erreurs (5)" })).toBeDefined();
    const lectures = appels.filter((url) => url.includes("/erreurs?traitee=false"));
    expect(lectures.every((url) => /niveau=(error|critical)/.test(url))).toBe(true);
  });

  it("compte les incohérences ouvertes dans leur entrée, rien à zéro", async () => {
    simulerApi(MEMBRE_MANAGE, 0, 3);
    rendreA("/etudes");

    const menu = within(await screen.findByRole("navigation", { name: "Navigation principale" }));
    expect(await menu.findByRole("link", { name: "Incohérences (3)" })).toBeDefined();
    expect(menu.getByRole("link", { name: "Erreurs" })).toBeDefined();
  });

  it("rend une adresse inconnue hors de la coquille, avec un retour à l'accueil", async () => {
    simulerApi(MEMBRE_MANAGE);
    rendreA("/adresse-inconnue");

    expect(await screen.findByRole("heading", { name: "Page introuvable" })).toBeDefined();
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(screen.getByRole("link", { name: "Retour à l'accueil" }).getAttribute("href")).toBe("/");
  });

  it("nomme le compte connecté dans la coquille", async () => {
    simulerApi({ ...MEMBRE_MANAGE, nom_affichage: "Camille Trésorière", is_superadmin: true });
    rendreA("/etudes");

    expect(
      await screen.findByRole("button", { name: "Camille Trésorière, menu du compte" }),
    ).toBeDefined();
    expect(screen.getByText("tresorier@etic-insa.com · Super administrateur")).toBeDefined();
  });

  it("change de compte par le choix d'ETIC Members, avec retour sur la page", async () => {
    simulerApi({ ...MEMBRE_MANAGE, nom_affichage: "Camille Trésorière" });
    const partir = vi.spyOn(window.location, "assign").mockImplementation(() => {});
    window.history.replaceState(null, "", "/etudes?q=a");
    rendreA("/etudes");

    fireEvent.click(await screen.findByRole("button", { name: /menu du compte/ }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Changer de compte" }));
    expect(partir).toHaveBeenCalledWith(
      `/api/v1/auth/login?suivant=${encodeURIComponent("/etudes?q=a")}&choisir_compte=true`,
    );
    partir.mockRestore();
    window.history.replaceState(null, "", "/");
  });
});
