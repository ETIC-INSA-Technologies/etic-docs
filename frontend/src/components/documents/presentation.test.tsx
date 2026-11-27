import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Document, SignatureDocument } from "../../types/api";
import { CelluleStatutDocument } from "./BadgeStatutDocument";
import { avancementSignature } from "./presentation";

function signature(statut: string, signataires: string[] = [], libelle = ""): SignatureDocument {
  return {
    statut,
    statut_libelle: libelle,
    signataires: signataires.map((s) => ({ statut: s })),
    actions: [],
  } as unknown as SignatureDocument;
}

describe("avancementSignature", () => {
  it("compte les signataires d'un envoi en cours", () => {
    expect(avancementSignature(signature("envoye", ["signe", "envoye"]))).toEqual({
      visuel: "1/2",
      accessible: "Signature en cours, 1 signataire sur 2",
    });
  });

  it("ne dit rien sans signataire, sans envoi ou pour un document signé", () => {
    expect(avancementSignature(signature("envoye"))).toBeNull();
    expect(avancementSignature(signature("brouillon"))).toBeNull();
    expect(avancementSignature(signature("signe", ["signe"]))).toBeNull();
    expect(avancementSignature(null)).toBeNull();
  });

  it("dit l'issue d'un envoi qui n'a pas abouti", () => {
    const texte = "Signature : refusé";
    expect(avancementSignature(signature("refuse", [], "Refusé"))).toEqual({
      visuel: texte,
      accessible: texte,
    });
  });
});

describe("CelluleStatutDocument", () => {
  const base = { statut: "envoye", statut_libelle: "Envoyé" } as const;

  it("porte l'avancement avec un nom accessible complet", () => {
    const document = { ...base, signature: signature("envoye", ["signe", "envoye"]) };
    render(<CelluleStatutDocument document={document as unknown as Document} />);
    expect(screen.getByText("Envoyé")).toBeTruthy();
    expect(screen.getByText("Signature en cours, 1 signataire sur 2")).toBeTruthy();
    expect(screen.getByText("1/2").getAttribute("aria-hidden")).toBe("true");
  });

  it("n'ajoute rien au badge sans signataire", () => {
    const document = { ...base, signature: signature("envoye") };
    const { container } = render(
      <CelluleStatutDocument document={document as unknown as Document} />,
    );
    expect(container.textContent).toBe("Envoyé");
  });
});
