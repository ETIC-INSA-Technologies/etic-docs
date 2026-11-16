/** Lecture des phases et des livrables d'un JSON d'étude : offerte, option, phases de rattachement. */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { EtudeJsonPayload } from "../types/api";
import { CarteElements, TableauPhases } from "./ContenuEtude";

const PAYLOAD = {
  etude: { numero: "0421", hubspot_deal_id: "DEAL-0421", type_contrat: "CE", titre: null },
  phases: [
    { numero: 1, titre: "Réalisation", nb_jeh: 10, prix_jeh: 400, intervenants: [] },
    { numero: 2, titre: "Formation", nb_jeh: 2, prix_jeh: 400, offerte: true, intervenants: [] },
    {
      numero: 3,
      titre: "Maintenance",
      nb_jeh: 4,
      prix_jeh: 400,
      optionnelle: true,
      intervenants: [],
    },
  ],
  livrables: [
    { nom: "Site", phase: 1, id: "0a1b2c3d" },
    { nom: "Guide", phase: null, id: "1a2b3c4d" },
  ],
  elements_client: [{ nom: "Charte graphique", phases: [1, 3] }],
} as unknown as EtudeJsonPayload;

describe("contenu d'une étude", () => {
  it("marque une phase offerte et une phase en option", () => {
    render(<TableauPhases payload={PAYLOAD} nomContact={(id) => id} />);

    expect(screen.getByText("Offerte").closest("tr")?.textContent).toContain("Formation");
    expect(screen.getByText("Option").closest("tr")?.textContent).toContain("Maintenance");
  });

  it("dit la phase de chaque livrable, jamais son identifiant, et les phases d'un élément", () => {
    const { container } = render(<CarteElements payload={PAYLOAD} />);

    expect(screen.getByText("Phase 1")).toBeDefined();
    expect(screen.getByText("Aucune phase de rattachement.")).toBeDefined();
    expect(screen.getByText("Phases 1, 3")).toBeDefined();
    expect(screen.getAllByText(/phase/i)).toHaveLength(3);
    expect(container.textContent).not.toContain("0a1b2c3d");
  });

  it("avertit d'une étude sans élément client ni livrable, pas d'une étude qui en a", () => {
    const vide = { ...PAYLOAD, livrables: [], elements_client: [] } as EtudeJsonPayload;
    const { unmount } = render(<CarteElements payload={vide} />);

    const alertes = screen.getAllByRole("alert").map((alerte) => alerte.textContent);
    expect(alertes).toEqual(["Sans livrable client.", "Sans élément client."]);
    unmount();

    render(<CarteElements payload={PAYLOAD} />);
    expect(screen.queryAllByRole("alert")).toHaveLength(0);
  });
});
