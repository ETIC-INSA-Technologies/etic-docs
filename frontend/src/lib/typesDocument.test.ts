/**
 * Ce que la cible d'un type décide côté écran (MET-04, MET-16) : l'intervenant demandé, les
 * types proposés à la génération pour une étude d'un type de contrat donné, les liens d'avenant.
 */
import { describe, expect, it } from "vitest";
import type { TypeDocument } from "../types/api";
import {
  estTypeIntervenant,
  etatTemplate,
  parentsPossibles,
  templateOuvrable,
  templatesAComparer,
  typesGenerables,
} from "./typesDocument";

function type(modifications: Partial<TypeDocument> & { id: number; code: string }): TypeDocument {
  return {
    code_affiche: modifications.code,
    libelle: "Type",
    famille: "contractuel",
    famille_libelle: "Contractuel",
    role_destinataire: "signataire",
    role_destinataire_libelle: "Signataire",
    template_drive_file_id: "T-TYPE",
    templates_contrat: {},
    generable: true,
    contrats_generables: ["CE", "CC", "BC"],
    archive: false,
    accepte_avenants: false,
    types_parents_ids: [],
    types_avenant_ids: [],
    balises_ids: [],
    nature: null,
    reference: false,
    cible: "etude",
    created_at: "2026-08-15T00:00:00Z",
    updated_at: "2026-08-15T00:00:00Z",
    ...modifications,
  };
}

describe("cible d'un type", () => {
  it("demande l'intervenant selon la cible servie, pas selon la famille", () => {
    expect(estTypeIntervenant(type({ id: 1, code: "RM", cible: "intervenant" }))).toBe(true);
    expect(estTypeIntervenant(type({ id: 2, code: "PVFR", cible: "livrable" }))).toBe(false);
    expect(estTypeIntervenant(type({ id: 3, code: "X", famille: "intervenant" }))).toBe(false);
    expect(estTypeIntervenant(undefined)).toBe(false);
  });

  it("ne lie un avenant qu'à un type de même cible ; un type à créer prend celle de sa famille", () => {
    const rm = type({ id: 1, code: "RM", cible: "intervenant", accepte_avenants: true });
    const ce = type({ id: 2, code: "CE", accepte_avenants: true });

    expect(parentsPossibles({ id: null, famille: "intervenant" }, [rm, ce])).toEqual([rm]);
    expect(parentsPossibles({ id: null, famille: "contractuel" }, [rm, ce])).toEqual([ce]);
  });
});

describe("template selon le contrat", () => {
  const RM = type({
    id: 1,
    code: "RM",
    template_drive_file_id: null,
    templates_contrat: { BC: "T-BC" },
  });
  const CE = type({ id: 2, code: "CE", templates_contrat: { CC: "T-CC" } });

  it("ne propose pour une étude que les types que le serveur dit générables pour son contrat", () => {
    const rm = { ...RM, contrats_generables: ["BC" as const] };

    expect(typesGenerables([rm, CE], "CE")).toEqual([CE]);
    expect(typesGenerables([rm, CE], "BC")).toEqual([rm, CE]);
    expect(typesGenerables([rm, CE])).toEqual([rm, CE]);
  });

  it("lit une seule fois un fichier repris pour plusieurs contrats", () => {
    const repris = type({
      id: 4,
      code: "BC",
      templates_contrat: { CE: "T-TYPE", CC: "T-AUTRE", BC: "T-AUTRE" },
    });

    expect(templatesAComparer(repris)).toEqual([
      { fichier: "T-TYPE", duType: true, contrats: ["CE"] },
      { fichier: "T-AUTRE", duType: false, contrats: ["CC", "BC"] },
    ]);
    expect(templatesAComparer(type({ id: 5, code: "T01", template_drive_file_id: " " }))).toEqual(
      [],
    );
  });
});

describe("état du template dans la liste", () => {
  const drive = (...ids: string[]) =>
    ids.map((id) => ({
      drive_file_id: id,
      nom: id,
      mime_type: "application/vnd.google-apps.document",
      type_libelle: "Google Docs",
      lien_drive: `https://drive.google.com/open?id=${id}`,
    }));
  const sansTemplate = { template_drive_file_id: null };

  it("résume l'état de chacun des templates du type", () => {
    const propre = type({ id: 1, code: "T01", templates_contrat: { BC: "T-BC" } });
    const parContrat = type({
      id: 2,
      code: "T02",
      ...sansTemplate,
      templates_contrat: { BC: "T-BC" },
    });

    expect(etatTemplate(propre, drive("T-TYPE", "T-BC"))).toBe("valide");
    expect(etatTemplate(parContrat, drive("T-BC"))).toBe("par_contrat");
    // Un seul template disparu suffit, qu'il soit le sien ou celui d'un contrat.
    expect(etatTemplate(propre, drive("T-TYPE"))).toBe("introuvable");
    expect(etatTemplate(propre, drive("T-BC"))).toBe("introuvable");
    expect(etatTemplate(parContrat, drive())).toBe("introuvable");
  });

  it("ne tranche pas sans la liste du Drive, et dit quand rien n'est associé", () => {
    const parContrat = type({ id: 2, code: "T02", ...sansTemplate, templates_contrat: { BC: "X" } });

    expect(etatTemplate(parContrat, undefined)).toBe("inconnu");
    expect(etatTemplate(type({ id: 3, code: "T03", ...sansTemplate }), undefined)).toBe("aucun");
    expect(etatTemplate(type({ id: 4, code: "FA", famille: "tresorerie" }), [])).toBe(
      "non_generable",
    );
  });

  it("n'ouvre depuis la liste qu'un template unique, présent dans le Drive", () => {
    const propre = type({ id: 1, code: "T01" });
    // Le même fichier repris pour un contrat reste un seul template.
    const repris = type({ id: 2, code: "T02", templates_contrat: { BC: "T-TYPE" } });
    const parContrat = type({ id: 3, code: "T03", ...sansTemplate, templates_contrat: { BC: "T-BC" } });
    const deux = type({ id: 4, code: "T04", templates_contrat: { BC: "T-BC" } });

    expect(templateOuvrable(propre, drive("T-TYPE"))?.drive_file_id).toBe("T-TYPE");
    expect(templateOuvrable(repris, drive("T-TYPE"))?.drive_file_id).toBe("T-TYPE");
    expect(templateOuvrable(parContrat, drive("T-BC"))?.drive_file_id).toBe("T-BC");
    expect(templateOuvrable(deux, drive("T-TYPE", "T-BC"))).toBeUndefined();
    expect(templateOuvrable(propre, drive())).toBeUndefined();
    expect(templateOuvrable(propre, undefined)).toBeUndefined();
  });
});
