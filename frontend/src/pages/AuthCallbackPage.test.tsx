/**
 * Atterrissage après le SSO (AUTH-01).
 *
 * Le backend ne renvoie ici qu'en cas d'échec (`?error=<code>`) : une connexion
 * réussie est redirigée directement vers le chemin demandé au login (`suivant`).
 * La page ne lit donc aucun chemin de retour dans l'URL.
 */
import { render, screen } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AuthContext, type AuthContextValeur } from "../auth/context";
import type { Me } from "../types/api";
import { AuthCallbackPage } from "./AuthCallbackPage";

const ME: Me = {
  membre_id: "membre-1",
  email: "clara.dupont@etic-insa.com",
  nom_affichage: "Clara Dupont",
  permissions: ["eticdocs.manage"],
  is_superadmin: false,
  origine: "admin",
};

function rendre(url: string, me: Me | null) {
  const auth: AuthContextValeur = {
    me,
    chargement: false,
    erreur: null,
    isSuperadmin: false,
    peutAdministrer: me !== null,
    logout: vi.fn(),
    rafraichir: vi.fn(),
  };
  const routeur = createMemoryRouter(
    [
      { path: "/auth/callback", element: <AuthCallbackPage /> },
      { path: "/documents", element: <p>page documents</p> },
      { path: "/login", element: <p>page connexion</p> },
      { path: "*", element: <p>autre page</p> },
    ],
    { initialEntries: [url] },
  );
  render(
    <AuthContext value={auth}>
      <RouterProvider router={routeur} />
    </AuthContext>,
  );
  return auth;
}

describe("AuthCallbackPage", () => {
  it("affiche l'échec transmis par le backend, sans rafraîchir la session", () => {
    const auth = rendre("/auth/callback?error=unauthenticated", null);

    expect(screen.getByText("Connexion interrompue")).toBeTruthy();
    expect(screen.getByText("unauthenticated")).toBeTruthy();
    expect(auth.rafraichir).not.toHaveBeenCalled();
  });

  it("ouvre les documents une fois la session constatée, quoi que dise l'URL", async () => {
    const auth = rendre("/auth/callback?retour=/ailleurs", ME);

    expect(await screen.findByText("page documents")).toBeTruthy();
    // La session est déjà demandée au chargement de l'application : pas une 2ᵉ fois ici.
    expect(auth.rafraichir).not.toHaveBeenCalled();
  });

  it("renvoie vers la connexion si aucune session n'est ouverte", async () => {
    rendre("/auth/callback", null);

    expect(await screen.findByText("page connexion")).toBeTruthy();
  });
});
