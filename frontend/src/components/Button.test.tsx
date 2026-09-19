/**
 * Contraste du bouton principal. Le blanc sur l'orange d'accent plafonne à
 * 2,6:1, sous le seuil de 4,5:1 exigé pour du texte : le bouton plein porte un
 * texte encre (6,9:1). jsdom ne calcule pas les couleurs — on vérifie donc les
 * jetons appliqués, les ratios étant documentés dans `src/index.css`.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Badge } from "./Badge";
import { Button } from "./Button";

describe("contraste des éléments à l'accent", () => {
  it("le bouton principal écrit en encre sur l'accent, jamais en blanc", () => {
    render(<Button variante="primaire">Enregistrer</Button>);
    const classes = screen.getByRole("button", { name: "Enregistrer" }).className.split(/\s+/);

    expect(classes).toContain("bg-accent");
    expect(classes).toContain("text-ink");
    expect(classes).not.toContain("text-white");
  });

  it("le badge d'accent écrit dans la variante foncée de l'accent", () => {
    render(<Badge ton="accent">HubSpot</Badge>);
    const classes = screen.getByText("HubSpot").className.split(/\s+/);

    expect(classes).toContain("text-accent-fort");
    expect(classes).not.toContain("text-accent");
  });
});
