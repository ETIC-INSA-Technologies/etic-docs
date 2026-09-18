/** Règles de l'écran des paramètres, alignées sur le serveur (ADM-04). */
import { describe, expect, it } from "vitest";
import { cleParametreValide, formeCanonique } from "./parametres";

describe("validation d'une clé de paramètre", () => {
  it("accepte le snake_case, éventuellement pointé", () => {
    expect(cleParametreValide("documents.statut_import_defaut")).toBe(true);
    expect(cleParametreValide("taux.frais_gestion")).toBe(true);
    expect(cleParametreValide("seuil2")).toBe(true);
  });

  it("refuse ce que le serveur refuse", () => {
    for (const cle of ["", "Taux", "taux-frais", "2taux", "taux.", ".taux", "taux..x", "taux._x"]) {
      expect(cleParametreValide(cle), cle).toBe(false);
    }
  });

  it("borne la longueur à 80 caractères", () => {
    expect(cleParametreValide("a".repeat(80))).toBe(true);
    expect(cleParametreValide("a".repeat(81))).toBe(false);
  });
});

describe("forme canonique d'une valeur JSON", () => {
  it("ignore l'ordre des clés d'objet, à toute profondeur", () => {
    expect(formeCanonique({ b: 1, a: { d: [1, { f: 2, e: 3 }], c: null } })).toBe(
      formeCanonique({ a: { c: null, d: [1, { e: 3, f: 2 }] }, b: 1 }),
    );
  });

  it("garde l'ordre des tableaux et distingue les types", () => {
    expect(formeCanonique([1, 2])).not.toBe(formeCanonique([2, 1]));
    expect(formeCanonique(1)).not.toBe(formeCanonique("1"));
  });
});
