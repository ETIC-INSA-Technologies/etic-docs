/** Règles de l'écran des paramètres, alignées sur le serveur (ADM-04). */
import { describe, expect, it } from "vitest";
import {
  analyserNombre,
  canalSlackValide,
  delaiValiditeValide,
  signatureRappelValide,
  signatureValiditeValide,
  dureeRecetteValide,
  apercuSecret,
  secretARessaisir,
  cleApiValide,
  cleParametreValide,
  formeCanonique,
  modeleIaValide,
  arrondiAuCentieme,
  nombreAuCentieme,
  pourcentageValide,
  prixJehValide,
} from "./parametres";

describe("validation d'une clé de paramètre", () => {
  it("accepte le snake_case, éventuellement pointé", () => {
    expect(cleParametreValide("seuil.fraicheur_heures")).toBe(true);
    expect(cleParametreValide("pourcentage.frais_gestion_defaut")).toBe(true);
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

describe("pourcentages de frais par défaut (ADM-04, §5.4.4)", () => {
  it("lit une saisie française : virgule décimale, espaces, « % » final", () => {
    expect(analyserNombre("15", true)).toBe(15);
    expect(analyserNombre(" 2,5 ", true)).toBe(2.5);
    expect(analyserNombre("2.5", true)).toBe(2.5);
    expect(analyserNombre("15 %", true)).toBe(15);
    for (const texte of ["", "  ", "quinze", "15 €"]) {
      expect(analyserNombre(texte, true), texte).toBeNull();
    }
  });

  it("accepte de 0 inclus à 100 exclu, comme le serveur", () => {
    expect(pourcentageValide(0)).toBe(true);
    expect(pourcentageValide(15)).toBe(true);
    expect(pourcentageValide(99.99)).toBe(true);
    expect(pourcentageValide(100)).toBe(false);
    expect(pourcentageValide(-1)).toBe(false);
    expect(pourcentageValide(Number.NaN)).toBe(false);
  });

  it("arrondit au centième ce qui part au serveur", () => {
    expect(arrondiAuCentieme(15)).toBe(15);
    expect(arrondiAuCentieme(2.556)).toBe(2.56);
    expect(arrondiAuCentieme(0.1 + 0.2)).toBe(0.3);
  });

  it("affiche la valeur enregistrée à la française, vide si ce n'est pas un nombre", () => {
    expect(nombreAuCentieme(15)).toBe("15");
    expect(nombreAuCentieme(2.5)).toBe("2,5");
    expect(nombreAuCentieme(0)).toBe("0");
    for (const valeur of [null, undefined, "15 %", {}, Number.NaN]) {
      expect(nombreAuCentieme(valeur)).toBe("");
    }
  });
});

describe("durée de recette par défaut (ADM-04, GEN-13)", () => {
  it("accepte un entier de 1 à 52 semaines, comme le serveur", () => {
    expect(analyserNombre(" 2 ")).toBe(2);
    expect(analyserNombre("deux")).toBeNull();
    for (const semaines of [1, 2, 52]) expect(dureeRecetteValide(semaines)).toBe(true);
    for (const semaines of [0, -1, 1.5, 53, Number.NaN]) {
      expect(dureeRecetteValide(semaines), String(semaines)).toBe(false);
    }
  });
});

describe("prix du JEH par défaut (ADM-04, PHA-04)", () => {
  it("accepte de plus de 0 à 5000 €, une fois arrondi au centime, comme le serveur", () => {
    for (const prix of [0.01, 450, 412.5, 5000, 5000.004]) {
      expect(prixJehValide(prix), String(prix)).toBe(true);
    }
    for (const prix of [0, 0.004, -1, 5000.01, Number.NaN]) {
      expect(prixJehValide(prix), String(prix)).toBe(false);
    }
  });

  it("arrondit au centime et affiche à la française", () => {
    expect(arrondiAuCentieme(412.506)).toBe(412.51);
    expect(nombreAuCentieme(412.5)).toBe("412,5");
    expect(nombreAuCentieme("450")).toBe("");
  });
});

describe("délai de validité d'une proposition commerciale (ADM-04)", () => {
  it("accepte un entier de 1 à 365 jours, comme le serveur", () => {
    for (const jours of [1, 30, 365]) expect(delaiValiditeValide(jours)).toBe(true);
    for (const jours of [0, -1, 1.5, 366, Number.NaN]) {
      expect(delaiValiditeValide(jours), String(jours)).toBe(false);
    }
  });
});

describe("signature électronique et alertes Slack", () => {
  it("accepte une validité de 1 à 365 jours et un rappel de 1 à 30 jours", () => {
    for (const jours of [1, 30, 365]) expect(signatureValiditeValide(jours)).toBe(true);
    for (const jours of [0, 1.5, 366, Number.NaN]) {
      expect(signatureValiditeValide(jours), String(jours)).toBe(false);
    }
    for (const jours of [1, 5, 30]) expect(signatureRappelValide(jours)).toBe(true);
    for (const jours of [0, 2.5, 31, Number.NaN]) {
      expect(signatureRappelValide(jours), String(jours)).toBe(false);
    }
  });

  it("n'admet comme canal Slack qu'un identifiant, ou le vide", () => {
    for (const canal of ["", "C0123ABCD", "G0123ABCD"]) expect(canalSlackValide(canal)).toBe(true);
    for (const canal of ["c0123abcd", "C0123", "D0123ABCD", "#general", "C0123 ABCD"]) {
      expect(canalSlackValide(canal), canal).toBe(false);
    }
  });
});

const APERCU = "sk-ant-api03-1FL...ZwAA";

describe("clé API et modèle du fournisseur d'IA (ADM-04)", () => {
  it("ne voit un secret que dans la forme servie par l'API", () => {
    expect(apercuSecret({ secret: true, apercu: APERCU })).toBe(APERCU);
    // Enregistré mais sans aperçu exploitable : rien à montrer, et surtout
    // rien à inventer.
    expect(apercuSecret({ secret: true })).toBeNull();
    for (const valeur of [null, "sk-ant-123", 12, ["secret"], { apercu: APERCU }]) {
      expect(apercuSecret(valeur)).toBeNull();
    }
  });

  it("ne voit un secret à ressaisir que si l'API le dit illisible", () => {
    expect(secretARessaisir({ secret: true, apercu: APERCU, lisible: false })).toBe(true);
    expect(secretARessaisir({ secret: true, apercu: APERCU, lisible: true })).toBe(false);
    expect(secretARessaisir({ secret: true, apercu: APERCU })).toBe(false);
    expect(secretARessaisir({ lisible: false })).toBe(false);
    expect(secretARessaisir(null)).toBe(false);
  });

  it("refuse une clé API tronquée, accepte une clé entière", () => {
    expect(cleApiValide("sk-ant-")).toBe(false);
    expect(cleApiValide(` ${"sk-ant-api03".padEnd(40, "x")} `)).toBe(true);
    expect(cleApiValide("x".repeat(501))).toBe(false);
    expect(cleApiValide(APERCU.padEnd(40, "x"))).toBe(false);
  });

  it("refuse ce que le serveur refuse comme modèle", () => {
    expect(modeleIaValide("claude-opus-5")).toBe(true);
    expect(modeleIaValide("claude.opus_5")).toBe(true);
    for (const modele of ["", "claude opus 5", "-claude", "c".repeat(101)]) {
      expect(modeleIaValide(modele), modele).toBe(false);
    }
  });
});
