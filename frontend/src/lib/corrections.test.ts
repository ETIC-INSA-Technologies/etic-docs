// Lecture en texte des champs de nombres de l'admin ; le modèle commun a ses tests dans la carte
// (`hubspot-card/src/app/cards/commun/corrections.test.ts`).
import { describe, expect, it } from "vitest";
import { entierSaisi, erreursPhase, montantSaisi, phaseDuLivrable, sommeJeh } from "./corrections";

describe("lecture des nombres de l'admin", () => {
  it("lit un entier positif ou nul, vide en `null`, illisible en `NaN`", () => {
    expect(entierSaisi(" 4 ")).toBe(4);
    expect(entierSaisi("")).toBeNull();
    expect(entierSaisi("2.5")).toBeNaN();
    expect(entierSaisi("-1")).toBeNaN();
  });

  it("lit un montant à la virgule, arrondi au centime", () => {
    expect(montantSaisi("12,5")).toBe(12.5);
    expect(montantSaisi("480.555")).toBe(480.56);
    expect(montantSaisi(" ")).toBeNull();
    expect(montantSaisi("douze")).toBeNaN();
  });

  it("additionne les cases de répartition, `null` si l'une est illisible", () => {
    expect(sommeJeh(["2", "", "3"])).toBe(5);
    expect(sommeJeh(["2", "x"])).toBeNull();
  });

  it("lit la phase d'un livrable, `null` pour « Aucune »", () => {
    const livrable = {
      cle: "l",
      id: null,
      nom: "Site",
      format: "",
      fonctionnalites: "",
      utilisation: "",
      ressources: "",
      limites: "",
    };
    expect(phaseDuLivrable({ ...livrable, phase: "2" })).toBe(2);
    expect(phaseDuLivrable({ ...livrable, phase: "" })).toBeNull();
  });

  it("admet un prix saisi à la virgule", () => {
    const phase = {
      cle: "p",
      origine: 1,
      numero: 1,
      titre: "Cadrage",
      description: "",
      statut: "facturee" as const,
      nbJeh: "4",
      prixJeh: "450,50",
      prixJehDepart: "",
      semaineDebut: "1",
      semaineFin: "2",
      repartition: {},
    };
    expect(erreursPhase(phase)).toEqual([]);
    expect(erreursPhase({ ...phase, prixJeh: "abc" })).toHaveLength(1);
    // Comme le serveur : la borne s'apprécie une fois le prix arrondi au centime.
    expect(erreursPhase({ ...phase, prixJeh: "5000,004" })).toEqual([]);
    expect(erreursPhase({ ...phase, prixJeh: "5000,01" })).toHaveLength(1);
  });
});
