/**
 * Configuration d'une balise : source choisie dans le catalogue, format qu'elle admet
 * (ADM-03, §8.3).
 *
 * Les propriétés vérifiées ici sont celles qui décident d'un document généré ou refusé :
 *   • une source se compose du chemin du catalogue et, pour une liste, d'un rang compté
 *     à partir de 1 — et se décompose à l'identique pour être réaffichée ;
 *   • les formats proposés sont ceux que la source admet, jamais les quatre au hasard ;
 *   • une balise sans source est « à configurer », et rien ne le cache ;
 *   • « Enregistrer » ne reste pas actif sur une liste que le serveur vient d'enregistrer.
 */
import { describe, expect, it } from "vitest";
import {
  clesAConfigurer,
  composerSource,
  corpsBalises,
  decomposerSource,
  formatApresChangementDeSource,
  formatsAdmis,
  grouperSources,
  memesBalises,
  saisieDepuisBalise,
  saisieVide,
  sourcesProposables,
} from "./balises";
import type { SaisieBalise } from "./balises";
import type { Balise, FormatBalise, SourceBalise } from "../types/api";

function source(modifications: Partial<SourceBalise> & { chemin: string }): SourceBalise {
  return {
    libelle: "Donnée",
    origine: "hubspot",
    origine_libelle: "HubSpot",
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

/** Catalogue réduit, aux quatre formes que le serveur sert : champ simple, champ à deux
 *  formats, liste entière et projection d'un champ de liste. */
const CATALOGUE: SourceBalise[] = [
  source({ chemin: "client.nom", libelle: "Nom du client" }),
  source({
    chemin: "dates.signature",
    libelle: "Date de signature",
    format_defaut: "date",
    formats_admis: ["texte", "date"],
  }),
  source({
    chemin: "phases",
    libelle: "Phases de l'étude",
    origine: "phasage",
    origine_libelle: "Phasage technique",
    format_defaut: "liste",
    formats_admis: ["liste"],
    liste: true,
    indexable: true,
    formats_admis_element: ["texte"],
    format_defaut_element: "texte",
  }),
  source({
    chemin: "phases[].titre",
    libelle: "Titre de la phase (toutes les lignes)",
    origine: "phasage",
    origine_libelle: "Phasage technique",
    format_defaut: "liste",
    formats_admis: ["liste"],
    liste: true,
    indexable: true,
    formats_admis_element: ["texte"],
    format_defaut_element: "texte",
  }),
  source({
    chemin: "phases[].prix_phase",
    libelle: "Prix de la phase (toutes les lignes)",
    origine: "phasage",
    origine_libelle: "Phasage technique",
    format_defaut: "liste",
    formats_admis: ["liste"],
    liste: true,
    indexable: true,
    formats_admis_element: ["montant"],
    format_defaut_element: "montant",
  }),
  source({
    chemin: "intervenant.nom",
    libelle: "Nom de l'intervenant",
    intervenant: true,
  }),
];

function saisie(modifications: Partial<SaisieBalise> = {}): SaisieBalise {
  return { ...saisieVide(), ...modifications };
}

function enregistree(modifications: Partial<Balise> & { cle: string; ordre: number }): Balise {
  const format: FormatBalise = modifications.format ?? "texte";
  return {
    id: modifications.ordre + 1,
    type_document_id: 1,
    description: null,
    source: null,
    created_at: "2026-08-15T00:00:00Z",
    format_libelle: format === "texte" ? "Texte" : format,
    ...modifications,
    format,
  };
}

describe("composition d'une source", () => {
  it("rend le chemin du catalogue tel quel quand aucun rang n'est demandé", () => {
    expect(composerSource(saisie({ chemin: "client.nom" }))).toBe("client.nom");
    expect(composerSource(saisie({ chemin: "phases" }))).toBe("phases");
  });

  it("insère le rang dans la projection, et l'ajoute à une liste entière", () => {
    // L'index est positionnel et compte à partir de 1 : `phases[1]` est la première phase.
    expect(composerSource(saisie({ chemin: "phases[].titre", rang: "2" }))).toBe(
      "phases[2].titre",
    );
    expect(composerSource(saisie({ chemin: "phases", rang: "1" }))).toBe("phases[1]");
  });

  it("rend `null` sans source : la balise reste à configurer", () => {
    expect(composerSource(saisie())).toBeNull();
  });

  it("se décompose à l'identique pour être réaffichée", () => {
    expect(decomposerSource("phases[2].titre", CATALOGUE)).toEqual({
      chemin: "phases[].titre",
      rang: "2",
    });
    expect(decomposerSource("phases[1]", CATALOGUE)).toEqual({ chemin: "phases", rang: "1" });
    expect(decomposerSource("client.nom", CATALOGUE)).toEqual({ chemin: "client.nom", rang: "" });
    expect(decomposerSource(null, CATALOGUE)).toEqual({ chemin: "", rang: "" });
  });

  it("garde un chemin inconnu du catalogue plutôt que de le faire disparaître", () => {
    // Écrit par un autre client, ou par un catalogue plus récent : il doit rester visible
    // pour être corrigé.
    expect(decomposerSource("inventaire.stock", CATALOGUE)).toEqual({
      chemin: "inventaire.stock",
      rang: "",
    });
  });
});

describe("formats proposés", () => {
  it("se limitent à ceux que la source admet", () => {
    expect(formatsAdmis(saisie({ chemin: "client.nom" }), CATALOGUE)).toEqual(["texte"]);
    expect(formatsAdmis(saisie({ chemin: "dates.signature" }), CATALOGUE)).toEqual([
      "texte",
      "date",
    ]);
    expect(formatsAdmis(saisie({ chemin: "phases" }), CATALOGUE)).toEqual(["liste"]);
  });

  it("s'ouvrent aux quatre formats sans source", () => {
    expect(formatsAdmis(saisie(), CATALOGUE)).toHaveLength(4);
  });

  it("sont ceux d'un élément quand un rang le désigne", () => {
    // `phases[].prix_phase` est une liste, mais `phases[2].prix_phase` est un montant.
    expect(formatsAdmis(saisie({ chemin: "phases[].prix_phase", rang: "2" }), CATALOGUE)).toEqual(
      ["montant"],
    );
    expect(formatsAdmis(saisie({ chemin: "phases", rang: "1" }), CATALOGUE)).toEqual(["texte"]);
  });

  it("passent au format d'un élément dès que le rang est saisi", () => {
    expect(
      formatApresChangementDeSource(
        saisie({ chemin: "phases[].prix_phase", rang: "2", format: "liste" }),
        CATALOGUE,
      ),
    ).toBe("montant");
    // Le rang effacé, la liste entière revient.
    expect(
      formatApresChangementDeSource(
        saisie({ chemin: "phases[].prix_phase", format: "montant" }),
        CATALOGUE,
      ),
    ).toBe("liste");
  });

  it("retient le format de la source quand celui en place ne convient plus", () => {
    expect(
      formatApresChangementDeSource(saisie({ chemin: "phases", format: "texte" }), CATALOGUE),
    ).toBe("liste");
  });

  it("ne change pas un format déjà choisi que la nouvelle source admet", () => {
    expect(
      formatApresChangementDeSource(
        saisie({ chemin: "dates.signature", format: "texte" }),
        CATALOGUE,
      ),
    ).toBe("texte");
  });
});

describe("sources proposables", () => {
  it("écartent les données d'intervenant pour un type qui n'en désigne aucun", () => {
    const chemins = sourcesProposables(CATALOGUE, { documentIntervenant: false }).map(
      (entree) => entree.chemin,
    );
    expect(chemins).not.toContain("intervenant.nom");
    expect(chemins).toContain("client.nom");
  });

  it("les proposent pour un document intervenant", () => {
    expect(
      sourcesProposables(CATALOGUE, { documentIntervenant: true }).map((entree) => entree.chemin),
    ).toContain("intervenant.nom");
  });

  it("regroupe par provenance, dans l'ordre du catalogue", () => {
    const groupes = grouperSources(CATALOGUE);
    expect(groupes.map((groupe) => groupe.libelle)).toEqual(["HubSpot", "Phasage technique"]);
    expect(groupes[0]?.elements.map((entree) => entree.chemin)).toEqual([
      "client.nom",
      "dates.signature",
      "intervenant.nom",
    ]);
  });
});

describe("corps du remplacement", () => {
  it("rogne, numérote dans l'ordre d'affichage et porte source et format", () => {
    expect(
      corpsBalises([
        saisie({ cle: " client_nom ", description: " Nom du client ", chemin: "client.nom" }),
        saisie({ cle: "phase_1", chemin: "phases[].titre", rang: "1", format: "texte" }),
      ]),
    ).toEqual([
      {
        cle: "client_nom",
        description: "Nom du client",
        source: "client.nom",
        format: "texte",
        ordre: 0,
      },
      { cle: "phase_1", description: null, source: "phases[1].titre", format: "texte", ordre: 1 },
    ]);
  });

  it("ignore une ligne sans clé plutôt que de la refuser", () => {
    expect(corpsBalises([saisie(), saisie({ cle: "a" })])).toHaveLength(1);
  });

  it("ne dédoublonne pas : c'est le serveur qui nomme la clé fautive", () => {
    // Dédoublonner ici ferait disparaître une balise sans que personne le voie.
    expect(corpsBalises([saisie({ cle: "a" }), saisie({ cle: "a" })])).toHaveLength(2);
  });
});

describe("balises à configurer", () => {
  it("nomme les balises sans source, les seules qui empêchent la génération", () => {
    expect(
      clesAConfigurer([
        saisie({ cle: "client_nom", chemin: "client.nom" }),
        saisie({ cle: "signature" }),
      ]),
    ).toEqual(["signature"]);
  });
});

describe("comparaison d'une saisie aux balises enregistrées", () => {
  const serveur = [
    enregistree({ cle: "client_nom", description: "Nom du client", source: "client.nom", ordre: 0 }),
    enregistree({ cle: "signature", source: "dates.signature", format: "date", ordre: 1 }),
  ];

  it("reconnaît la liste que le serveur vient d'enregistrer, espaces compris", () => {
    const saisies = serveur.map((balise) => saisieDepuisBalise(balise, CATALOGUE));
    expect(memesBalises(saisies, serveur)).toBe(true);
    expect(
      memesBalises(
        [{ ...saisies[0]!, description: " Nom du client " }, saisies[1]!],
        serveur,
      ),
    ).toBe(true);
  });

  it("voit une source, un format, une clé ou un ordre différents", () => {
    const saisies = serveur.map((balise) => saisieDepuisBalise(balise, CATALOGUE));
    expect(memesBalises([{ ...saisies[0]!, chemin: "" }, saisies[1]!], serveur)).toBe(false);
    expect(memesBalises([saisies[0]!, { ...saisies[1]!, format: "texte" }], serveur)).toBe(false);
    expect(memesBalises([saisies[0]!, { ...saisies[1]!, cle: "autre" }], serveur)).toBe(false);
    expect(memesBalises([saisies[1]!, saisies[0]!], serveur)).toBe(false);
    expect(memesBalises([saisies[0]!], serveur)).toBe(false);
  });

  it("ne compte que l'ordre relatif, pas les valeurs d'`ordre`", () => {
    // Une liste écrite par un autre client peut présenter des trous.
    const desordre = [
      enregistree({ cle: "b", ordre: 7 }),
      enregistree({ cle: "a", ordre: 3 }),
    ];
    expect(
      memesBalises([saisie({ cle: "a" }), saisie({ cle: "b" })], desordre),
    ).toBe(true);
  });
});
