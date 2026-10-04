/** Règles de l'écran des paramètres, alignées sur le serveur (ADM-04). */
import { describe, expect, it } from "vitest";
import {
  analyserMontant,
  apercuSecret,
  secretARessaisir,
  cleApiValide,
  cleParametreValide,
  formeCanonique,
  modeleIaValide,
  montantArrondi,
  montantDepuisValeur,
  montantValide,
} from "./parametres";

describe("validation d'une clé de paramètre", () => {
  it("accepte le snake_case, éventuellement pointé", () => {
    expect(cleParametreValide("seuil.fraicheur_heures")).toBe(true);
    expect(cleParametreValide("montant.frais_gestion_defaut")).toBe(true);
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

describe("montants par défaut : des euros, plus aucun pourcentage (ADM-04, §5.4.4)", () => {
  it("lit une saisie française : virgule décimale, espaces, « € » final", () => {
    expect(analyserMontant("200")).toBe(200);
    expect(analyserMontant(" 5,5 ")).toBe(5.5);
    expect(analyserMontant("5.5")).toBe(5.5);
    expect(analyserMontant("200 €")).toBe(200);
    expect(analyserMontant("1 200")).toBe(1200);
    for (const texte of ["", "   ", "deux cents", "5,5,5"]) {
      expect(analyserMontant(texte), texte).toBeNull();
    }
  });

  it("accepte tout montant positif ou nul, sans borne haute", () => {
    expect(montantValide(0)).toBe(true);
    expect(montantValide(200)).toBe(true);
    // Un montant de frais n'a pas de plafond : c'est une négociation, pas un taux.
    expect(montantValide(50_000)).toBe(true);
    // Refusé par le serveur : des frais négatifs allégeraient le devis.
    expect(montantValide(-1)).toBe(false);
    expect(montantValide(Number.NaN)).toBe(false);
  });

  it("arrondit au centime, sans décimale flottante parasite", () => {
    expect(montantArrondi(200)).toBe(200);
    expect(montantArrondi(5.556)).toBe(5.56);
    expect(montantArrondi(5.554)).toBe(5.55);
    // 0.1 + 0.2 vaut 0.30000000000000004 : c'est 0,30 € qui part au serveur, et
    // « Enregistrer » ne reste donc pas actif sur une valeur déjà enregistrée.
    expect(montantArrondi(0.1 + 0.2)).toBe(0.3);
  });

  it("affiche la valeur enregistrée telle qu'elle se ressaisit", () => {
    // Aucune conversion : 200 enregistré, « 200 » affiché. Le pourcentage que
    // cela représente n'existe plus nulle part (décision du 2026-09-23).
    expect(montantDepuisValeur(200)).toBe("200");
    expect(montantDepuisValeur(5.5)).toBe("5,5");
    expect(montantDepuisValeur(0)).toBe("0");
    // Sans séparateur de milliers : la valeur affichée doit rester saisissable.
    expect(montantDepuisValeur(1200)).toBe("1200");
  });

  it("laisse le champ vide quand la valeur enregistrée n'est pas un nombre", () => {
    for (const valeur of [null, undefined, "200 €", {}, Number.NaN]) {
      expect(montantDepuisValeur(valeur)).toBe("");
    }
  });
});

describe("clé API et modèle du fournisseur d'IA (ADM-04)", () => {
  it("ne voit un secret que dans la forme servie par l'API", () => {
    expect(apercuSecret({ secret: true, apercu: "sk-ant…" })).toBe("sk-ant…");
    // Enregistré mais sans aperçu exploitable : rien à montrer, et surtout
    // rien à inventer.
    expect(apercuSecret({ secret: true })).toBeNull();
    for (const valeur of [null, "sk-ant-123", 12, ["secret"], { apercu: "sk-ant…" }]) {
      expect(apercuSecret(valeur)).toBeNull();
    }
  });

  it("ne voit un secret à ressaisir que si l'API le dit illisible", () => {
    expect(secretARessaisir({ secret: true, apercu: "sk-ant…", lisible: false })).toBe(true);
    expect(secretARessaisir({ secret: true, apercu: "sk-ant…", lisible: true })).toBe(false);
    expect(secretARessaisir({ secret: true, apercu: "sk-ant…" })).toBe(false);
    expect(secretARessaisir({ lisible: false })).toBe(false);
    expect(secretARessaisir(null)).toBe(false);
  });

  it("refuse une clé API tronquée, accepte une clé entière", () => {
    expect(cleApiValide("sk-ant-")).toBe(false);
    expect(cleApiValide(` ${"sk-ant-api03".padEnd(40, "x")} `)).toBe(true);
    expect(cleApiValide("x".repeat(501))).toBe(false);
  });

  it("refuse ce que le serveur refuse comme modèle", () => {
    expect(modeleIaValide("claude-opus-5")).toBe(true);
    expect(modeleIaValide("claude.opus_5")).toBe(true);
    for (const modele of ["", "claude opus 5", "-claude", "c".repeat(101)]) {
      expect(modeleIaValide(modele), modele).toBe(false);
    }
  });
});
