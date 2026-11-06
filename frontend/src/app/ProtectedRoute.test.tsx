import { fireEvent, render, screen } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { routes } from "../router";
import { MEMBRE_MANAGE, reponseJson } from "../test/rendu";

describe("barrière de session", () => {
  it("dit que la session n'a pas pu être vérifiée, avec « Réessayer », sans renvoyer à la connexion (NFR-06)", async () => {
    let panne = true;
    vi.stubGlobal(
      "fetch",
      vi.fn((entree: RequestInfo | URL) => {
        const url = String(entree);
        if (url.includes("/auth/me")) {
          return Promise.resolve(
            panne
              ? reponseJson(
                  { error: { code: "internal_error", message: "Le serveur n'a pas répondu." } },
                  500,
                )
              : reponseJson(MEMBRE_MANAGE),
          );
        }
        return Promise.resolve(reponseJson({ items: [], total: 0, limit: 25, offset: 0 }));
      }),
    );
    const router = createMemoryRouter(routes, { initialEntries: ["/etudes"] });
    render(<RouterProvider router={router} />);

    expect(await screen.findByText("Le serveur n'a pas répondu.")).toBeTruthy();
    // Une panne n'est pas une déconnexion : ni écran de connexion, ni code technique.
    expect(screen.queryByTestId("bouton-sso")).toBeNull();
    expect(screen.queryByText(/internal_error/)).toBeNull();

    panne = false;
    fireEvent.click(screen.getByRole("button", { name: "Réessayer" }));
    // La session constatée, l'admin s'ouvre, coquille comprise.
    expect(await screen.findByRole("navigation")).toBeTruthy();
  });
});
