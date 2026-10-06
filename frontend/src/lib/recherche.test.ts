import { describe, expect, it } from "vitest";
import { correspond, correspondance } from "./recherche";

describe("recherche dans une liste", () => {
  it("cherche sans tenir compte des accents ni de la casse", () => {
    expect(correspond("ETUDE", "Numéro d'étude")).toBe(true);
    expect(correspond("etude", "ÉTUDE")).toBe(true);
    expect(correspond("prix", null, undefined, "Montant")).toBe(false);
  });

  it("laisse tout passer quand la recherche est vide", () => {
    const filtre = correspondance("   ");
    expect(filtre("n'importe quoi")).toBe(true);
    expect(filtre()).toBe(true);
  });
});
