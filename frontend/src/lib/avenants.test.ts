import { describe, expect, it } from "vitest";
import type { Document } from "../types/api";
import { ordonnerAvecAvenants } from "./avenants";

function document(id: number, surcharge: Partial<Document> = {}): Document {
  return {
    id,
    etude_id: 7,
    type_document_id: 1,
    type_code: "CE",
    drive_file_id: `drive-${id}`,
    nom_fichier: `document-${id}`,
    nom_standard: "0421 - CE - Convention d'étude",
    statut: "signe",
    statut_libelle: "Signé",
    origine: "importe",
    origine_libelle: "Importé",
    transitions_possibles: [],
    supprimable: false,
    motif_non_supprimable: "Un document signé ne se supprime pas : corrigez-le par un avenant.",
    lien_drive: null,
    created_at: "2026-09-01T10:00:00Z",
    updated_at: "2026-09-01T10:00:00Z",
    ...surcharge,
  };
}

const avenant = (id: number, parent: number, rang: number) =>
  document(id, { type_code: "AV", document_parent_id: parent, rang_avenant: rang });

describe("ordonnerAvecAvenants", () => {
  it("range les avenants sous leur document, dans l'ordre de leur rang servi", () => {
    const lignes = ordonnerAvecAvenants([avenant(3, 1, 2), document(1), avenant(2, 1, 1)]);

    expect(lignes.map(({ document: d, rang }) => [d.id, rang])).toEqual([
      [1, null],
      [2, "AV1"],
      [3, "AV2"],
    ]);
  });

  it("affiche le code servi, et range la rupture, sans rang, après les avenants", () => {
    const ceav = (id: number, rang: number) =>
      document(id, {
        type_code: "CEAV",
        type_code_affiche: "CE AV",
        document_parent_id: 1,
        rang_avenant: rang,
      });
    const rupture = document(4, {
      type_code: "CERU",
      type_code_affiche: "CE RU",
      document_parent_id: 1,
      rang_avenant: null,
    });

    const lignes = ordonnerAvecAvenants([rupture, ceav(3, 2), document(1), ceav(2, 1)]);

    expect(lignes.map(({ document: d, rang }) => [d.id, rang])).toEqual([
      [1, null],
      [2, "CE AV1"],
      [3, "CE AV2"],
      [4, "CE RU"],
    ]);
  });

  it("laisse à sa place, sans rang, un avenant dont le document n'est pas listé", () => {
    const lignes = ordonnerAvecAvenants([document(1), avenant(5, 99, 1), document(4)]);

    expect(lignes.map(({ document: d, rang }) => [d.id, rang])).toEqual([
      [1, null],
      [5, null],
      [4, null],
    ]);
  });
});
