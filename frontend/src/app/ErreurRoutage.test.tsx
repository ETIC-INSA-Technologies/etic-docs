import { fireEvent, render, screen } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ErreurRoutage } from "./ErreurRoutage";

function Plante(): never {
  throw new Error("Failed to fetch dynamically imported module: /assets/Page-x1.js");
}

describe("erreur de routage", () => {
  it("dit que l'application n'a pas pu s'afficher, la cause repliée, avec un retour à l'accueil", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const router = createMemoryRouter(
      [{ path: "/", element: <Plante />, errorElement: <ErreurRoutage /> }],
      { initialEntries: ["/"] },
    );
    render(<RouterProvider router={router} />);

    expect(screen.getByRole("heading", { name: "L'application n'a pas pu s'afficher" })).toBeTruthy();
    // Un vrai lien, qui recharge l'application : les fournisseurs de `Root` n'existent pas ici.
    expect(screen.getByRole("link", { name: "Retour à l'accueil" }).getAttribute("href")).toBe("/");
    // La cause technique n'est pas le titre de l'écran : elle attend qu'on la déplie.
    expect(screen.queryByText(/dynamically imported module/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Détails techniques" }));
    expect(screen.getByText(/dynamically imported module/)).toBeTruthy();
  });
});
