/**
 * Présentation de ce qu'une analyse de phasage rend.
 *
 * Le serveur rédige l'élément d'un manque, sa raison et les valeurs d'un écart ; l'admin
 * n'en garde que le classement des manques (bloquants d'abord, tels que servis), leur compte
 * et la couleur d'un état.
 */
import { describe, expect, it } from "vitest";
import type { ManquePhasage } from "../types/api";
import { compteManques, separerManques, tonEtatAnalyse } from "./phasage";

function manque(modifications: Partial<ManquePhasage>): ManquePhasage {
  return {
    champ: "phases[1].nb_jeh",
    element_libelle: "Phase 2 — nombre de JEH",
    raison: "Pas de JEH.",
    bloquant: true,
    cible: { type: "phase", rang: 1 },
    ...modifications,
  };
}

describe("manques", () => {
  it("sépare les bloquants des facultatifs, dans l'ordre servi", () => {
    const { bloquants, facultatifs } = separerManques([
      manque({ champ: "a" }),
      manque({ champ: "b", bloquant: false }),
      manque({ champ: "c" }),
      manque({ champ: "d", bloquant: false }),
    ]);

    expect(bloquants.map((m) => m.champ)).toEqual(["a", "c"]);
    expect(facultatifs.map((m) => m.champ)).toEqual(["b", "d"]);
  });

  it("compte ce qu'il faut pour appliquer et ce qui est facultatif", () => {
    expect(compteManques(2, 3)).toBe("2 pour appliquer · 3 facultatifs");
    expect(compteManques(0, 1)).toBe("1 facultatif");
    expect(compteManques(1, 0)).toBe("1 pour appliquer");
  });
});

describe("présentation d'un état", () => {
  it("donne un ton à chaque état", () => {
    // Les tons de R7 : un état, une couleur, partout.
    expect(tonEtatAnalyse("prete")).toBe("info");
    expect(tonEtatAnalyse("en_attente")).toBe("warning");
    expect(tonEtatAnalyse("appliquee")).toBe("success");
    expect(tonEtatAnalyse("abandonnee")).toBe("neutral");
    expect(tonEtatAnalyse("echouee")).toBe("destructive");
  });
});
