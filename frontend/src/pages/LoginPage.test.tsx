import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { LoginPage } from "./LoginPage";
import { rendrePage, reponseJson } from "../test/rendu";

/** `/auth/me` sans session (401), ou en panne (500) tant que `panne()` le dit. */
function simulerSession(panne: () => boolean = () => false) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        panne()
          ? reponseJson({ error: { code: "internal_error", message: "Le serveur n'a pas répondu." } }, 500)
          : reponseJson({ error: { code: "unauthenticated", message: "Non authentifié." } }, 401),
      ),
    ),
  );
}

describe("connexion", () => {
  it("dit pourquoi le SSO a échoué, sans jamais en montrer le code", async () => {
    simulerSession();
    rendrePage(<LoginPage />, "/login?erreur=account_disabled", "/login");

    expect(await screen.findByText(/compte ETIC Members est désactivé/)).toBeTruthy();
    expect(screen.queryByText(/account_disabled/)).toBeNull();
    expect(await screen.findByRole("button", { name: "Se connecter avec ETIC Members" })).toBeTruthy();
  });

  it("n'écrit pas un code inconnu de l'URL, seulement un message générique", async () => {
    simulerSession();
    rendrePage(<LoginPage />, "/login?erreur=<script>", "/login");

    expect(await screen.findByText(/La connexion n'a pas abouti/)).toBeTruthy();
    expect(screen.queryByText(/script/)).toBeNull();
  });

  it("distingue une session impossible à vérifier, et la revérifie à la demande", async () => {
    let panne = true;
    simulerSession(() => panne);
    rendrePage(<LoginPage />, "/login", "/login");

    expect(await screen.findByText("Le serveur n'a pas répondu.")).toBeTruthy();
    expect(screen.queryByText(/internal_error/)).toBeNull();

    panne = false;
    fireEvent.click(screen.getByRole("button", { name: "Réessayer" }));
    await screen.findByRole("button", { name: "Se connecter avec ETIC Members" });
    expect(screen.queryByText("Le serveur n'a pas répondu.")).toBeNull();
  });
});
