/**
 * Source et format d'une balise du référentiel (ADM-03, §15.15).
 *
 * Les propriétés vérifiées ici sont celles qui décident d'une balise acceptée ou refusée :
 *   • une source se compose de la provenance et de la donnée choisies — propriété du portail
 *     ou entrée du catalogue avec son rang compté à partir de 1 — et se décompose à
 *     l'identique pour rouvrir la balise ;
 *   • les formats proposés sont ceux que la donnée admet, ceux d'un élément s'il y a un rang ;
 *   • le format suit la donnée tant que le membre ne l'a pas choisi ;
 *   • la recherche ignore accents et casse, et trouve une propriété par son nom interne.
 */
import { describe, expect, it } from "vitest";
import {
  composerSource,
  decomposerSource,
  filtrerBalises,
  filtrerProprietes,
  formatApresChangementDeSource,
  formatParDefaut,
  formatsAdmis,
  donneeRepeteTitre,
  nettoyerCle,
  rangValide,
  sansProvenance,
  sourcesDeProvenance,
  type SaisieSource,
} from "./balises";
import type { Balise, FormatBalise, ProprieteHubSpot, SourceBalise } from "../types/api";

function source(modifications: Partial<SourceBalise> & { chemin: string }): SourceBalise {
  return {
    libelle: "Donnée",
    provenance: "transaction",
    origine: "json",
    origine_libelle: "JSON d'étude",
    format_defaut: "texte",
    formats_admis: ["texte"],
    liste: false,
    intervenant: false,
    indexable: false,
    formats_admis_element: [],
    format_defaut_element: null,
    ...modifications,
  };
}

const CATALOGUE: SourceBalise[] = [
  source({ chemin: "dates.signature", format_defaut: "date", formats_admis: ["date", "texte"] }),
  source({
    chemin: "phases",
    provenance: "phasage",
    liste: true,
    indexable: true,
    format_defaut: "liste",
    formats_admis: ["liste"],
    formats_admis_element: ["texte"],
    format_defaut_element: "texte",
  }),
  source({
    chemin: "phases[].prix_phase",
    provenance: "phasage",
    liste: true,
    indexable: true,
    format_defaut: "liste",
    formats_admis: ["liste"],
    formats_admis_element: ["montant", "texte"],
    format_defaut_element: "montant",
  }),
  source({
    chemin: "intervenant.phases",
    provenance: "intervenant",
    liste: true,
    indexable: true,
    format_defaut: "liste",
    formats_admis: ["liste"],
    formats_admis_element: ["texte"],
    format_defaut_element: "texte",
  }),
];

const FORMATS_PROPRIETE: FormatBalise[] = ["texte", "montant", "date"];

function saisie(modifications: Partial<SaisieSource>): SaisieSource {
  return { provenance: null, propriete: null, chemin: null, rang: "", ...modifications };
}

describe("composer et décomposer une source", () => {
  it("compose une propriété du portail sous sa provenance", () => {
    const choix = saisie({ provenance: "client", propriete: "firstname" });
    expect(composerSource(choix)).toBe("hubspot.client.firstname");
  });

  it("ne compose pas un nom interne que le portail n'admettrait pas", () => {
    expect(composerSource(saisie({ provenance: "client", propriete: "First Name" }))).toBeNull();
    expect(composerSource(saisie({ provenance: null, propriete: "firstname" }))).toBeNull();
  });

  it("insère le rang à la place des crochets vides, ou l'ajoute à une liste entière", () => {
    expect(composerSource(saisie({ chemin: "phases[].prix_phase", rang: "2" }))).toBe(
      "phases[2].prix_phase",
    );
    expect(composerSource(saisie({ chemin: "phases", rang: " 3 " }))).toBe("phases[3]");
    expect(composerSource(saisie({ chemin: "intervenant.phases", rang: "1" }))).toBe(
      "intervenant.phases[1]",
    );
  });

  it("laisse la liste entière sans rang, et refuse un rang qui n'est pas un entier ≥ 1", () => {
    expect(composerSource(saisie({ chemin: "phases[].prix_phase" }))).toBe("phases[].prix_phase");
    expect(composerSource(saisie({ chemin: "phases", rang: "0" }))).toBeNull();
    expect(composerSource(saisie({ chemin: "phases", rang: "deux" }))).toBeNull();
    expect(composerSource(saisie({}))).toBeNull();
  });

  it("décompose à l'identique ce qu'elle a composé", () => {
    for (const choix of [
      saisie({ provenance: "transaction", chemin: "dates.signature" }),
      saisie({ provenance: "phasage", chemin: "phases[].prix_phase", rang: "2" }),
      saisie({ provenance: "phasage", chemin: "phases", rang: "3" }),
      saisie({ provenance: "intervenant", chemin: "intervenant.phases", rang: "1" }),
    ]) {
      const source = composerSource(choix);
      expect(source).not.toBeNull();
      expect(
        decomposerSource({ source: source!, provenance: null, propriete_hubspot: null }, CATALOGUE),
      ).toEqual(choix);
    }
  });

  it("reprend la propriété du portail telle que le serveur la décompose", () => {
    const choix = saisie({ provenance: "client", propriete: "firstname" });
    expect(composerSource(choix)).toBe("hubspot.client.firstname");
    expect(
      decomposerSource(
        { source: "hubspot.client.firstname", provenance: "client", propriete_hubspot: "firstname" },
        CATALOGUE,
      ),
    ).toEqual(choix);
  });

  it("garde telle quelle une source que le catalogue ne connaît plus", () => {
    expect(
      decomposerSource(
        { source: "ancien.chemin", provenance: null, propriete_hubspot: null },
        CATALOGUE,
      ),
    ).toEqual(saisie({ chemin: "ancien.chemin" }));
  });

  it("valide un rang vide ou entier positif", () => {
    expect(rangValide("")).toBe(true);
    expect(rangValide("12")).toBe(true);
    expect(rangValide("0")).toBe(false);
    expect(rangValide("-1")).toBe(false);
  });
});

describe("formats", () => {
  it("propose les formats d'une propriété du portail", () => {
    const choix = saisie({ provenance: "client", propriete: "firstname" });
    expect(formatsAdmis(choix, CATALOGUE, FORMATS_PROPRIETE)).toEqual(["texte", "montant", "date"]);
  });

  it("propose ceux de la donnée, dans l'ordre des libellés", () => {
    const choix = saisie({ chemin: "dates.signature" });
    expect(formatsAdmis(choix, CATALOGUE, FORMATS_PROPRIETE)).toEqual(["texte", "date"]);
  });

  it("propose ceux d'un élément quand un rang est donné", () => {
    const liste = saisie({ chemin: "phases[].prix_phase" });
    expect(formatsAdmis(liste, CATALOGUE, FORMATS_PROPRIETE)).toEqual(["liste"]);
    expect(formatsAdmis({ ...liste, rang: "2" }, CATALOGUE, FORMATS_PROPRIETE)).toEqual([
      "texte",
      "montant",
    ]);
  });

  it("ne propose rien tant qu'aucune donnée n'est choisie", () => {
    expect(formatsAdmis(saisie({ provenance: "phasage" }), CATALOGUE, FORMATS_PROPRIETE)).toEqual(
      [],
    );
  });

  it("prend le format conseillé par le portail, ou le défaut du catalogue", () => {
    const date = { format_conseille: "date" } as ProprieteHubSpot;
    expect(formatParDefaut(saisie({ propriete: "closedate" }), CATALOGUE, date)).toBe("date");
    expect(formatParDefaut(saisie({ propriete: "libre" }), CATALOGUE)).toBe("texte");
    expect(formatParDefaut(saisie({ chemin: "dates.signature" }), CATALOGUE)).toBe("date");
    expect(formatParDefaut(saisie({ chemin: "phases[].prix_phase" }), CATALOGUE)).toBe("liste");
    expect(formatParDefaut(saisie({ chemin: "phases[].prix_phase", rang: "1" }), CATALOGUE)).toBe(
      "montant",
    );
  });

  it("suit la donnée tant que le format n'a pas été choisi", () => {
    expect(formatApresChangementDeSource("texte", false, ["texte", "montant", "date"], "date")).toBe(
      "date",
    );
  });

  it("garde un format choisi s'il reste admis, prend le défaut sinon", () => {
    expect(formatApresChangementDeSource("texte", true, ["texte", "date"], "date")).toBe("texte");
    expect(formatApresChangementDeSource("liste", true, ["texte", "montant"], "montant")).toBe(
      "montant",
    );
  });
});

describe("listes et recherche", () => {
  it("retire les accolades d'une clé collée depuis le template", () => {
    expect(nettoyerCle("{{date_signature}}")).toBe("date_signature");
    expect(nettoyerCle("date_signature")).toBe("date_signature");
    expect(nettoyerCle("{{date")).toBe("{{date");
  });

  it("range les données préparées par provenance", () => {
    expect(sourcesDeProvenance(CATALOGUE, "phasage").map((entree) => entree.chemin)).toEqual([
      "phases",
      "phases[].prix_phase",
    ]);
    expect(sourcesDeProvenance(CATALOGUE, null)).toEqual([]);
  });

  it("trouve une propriété par son libellé ou son nom interne", () => {
    const proprietes = [
      { nom: "firstname", libelle: "Prénom" },
      { nom: "lastname", libelle: "Nom" },
    ] as ProprieteHubSpot[];
    expect(filtrerProprietes(proprietes, "prenom").map((p) => p.nom)).toEqual(["firstname"]);
    expect(filtrerProprietes(proprietes, "lastn").map((p) => p.nom)).toEqual(["lastname"]);
  });

  it("filtre les balises par provenance, clé, libellé affiché et nom interne", () => {
    const balises = [
      { cle: "date_signature", provenance: "transaction", propriete_hubspot: null },
      { cle: "prenom_client", provenance: "client", propriete_hubspot: "firstname" },
    ] as Balise[];
    const libelle = (balise: Balise) => (balise.cle === "date_signature" ? "Date de signature" : "Prénom");
    const cles = (filtres: Parameters<typeof filtrerBalises>[1]) =>
      filtrerBalises(balises, filtres, libelle).map((balise) => balise.cle);

    expect(cles({ recherche: "", provenance: "client" })).toEqual(["prenom_client"]);
    expect(cles({ recherche: "signature", provenance: null })).toEqual(["date_signature"]);
    expect(cles({ recherche: "prénom", provenance: null })).toEqual(["prenom_client"]);
    expect(cles({ recherche: "firstname", provenance: null })).toEqual(["prenom_client"]);
  });
});

describe("donnée qui répète le titre de la balise", () => {
  it("reconnaît le libellé complet, sa forme sans provenance, sans casse ni espaces de bord", () => {
    expect(donneeRepeteTitre("Acompte - montant HT", "Acompte - montant HT", "Étude")).toBe(true);
    expect(donneeRepeteTitre("Prénom", "Intervenant - prénom", "Intervenant")).toBe(true);
    expect(donneeRepeteTitre("  PRÉNOM ", "Intervenant - prénom", "Intervenant")).toBe(true);
  });

  it("garde le libellé quand il diffère, ou que le titre est vide", () => {
    expect(donneeRepeteTitre("Montant", "Acompte - montant HT", "Étude")).toBe(false);
    expect(donneeRepeteTitre("", "", "Étude")).toBe(false);
  });
});

describe("libellé d'une donnée sous sa provenance", () => {
  it("retire la provenance que l'écran montre déjà, et seulement elle", () => {
    expect(sansProvenance("Intervenant - prénom et nom", "Intervenant")).toBe("Prénom et nom");
    expect(sansProvenance("Phase de l'intervenant - titre", "Intervenant")).toBe(
      "Phase de l'intervenant - titre",
    );
    expect(sansProvenance("Président - nom", "Bureau")).toBe("Président - nom");
    expect(sansProvenance("Intervenant - nom", "")).toBe("Intervenant - nom");
  });
});
