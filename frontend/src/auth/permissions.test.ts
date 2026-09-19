import { describe, expect, it } from "vitest";
import {
  PERMISSION_MANAGE,
  PERMISSION_READ,
  PERMISSION_WRITE,
  hasPermission,
  libellePermission,
  peutAdministrer,
  type PorteurDePermissions,
} from "./permissions";

function principal(
  permissions: string[],
  is_superadmin = false,
): PorteurDePermissions {
  return { permissions, is_superadmin };
}

describe("hasPermission (AUTH-02)", () => {
  it("accorde une permission présente dans la liste", () => {
    expect(hasPermission(principal([PERMISSION_READ]), PERMISSION_READ)).toBe(true);
  });

  it("refuse une permission absente — un lecteur n'administre pas", () => {
    expect(hasPermission(principal([PERMISSION_READ]), PERMISSION_MANAGE)).toBe(false);
  });

  it("refuse tout à un membre sans droit ETIC Docs (cas normal, pas une anomalie)", () => {
    expect(hasPermission(principal([]), PERMISSION_READ)).toBe(false);
    expect(hasPermission(principal([]), PERMISSION_MANAGE)).toBe(false);
  });

  it("refuse tout quand la liste de permissions est absente (elle est optionnelle au contrat)", () => {
    // `MeOut.permissions` n'est pas dans le `required` de l'OpenAPI : une
    // réponse sans le champ doit valoir « aucun droit », jamais « tous ».
    expect(hasPermission({ is_superadmin: false }, PERMISSION_READ)).toBe(false);
    expect(hasPermission({ is_superadmin: true }, PERMISSION_MANAGE)).toBe(true);
  });

  it("refuse tout en l'absence de session", () => {
    expect(hasPermission(null, PERMISSION_READ)).toBe(false);
    expect(hasPermission(undefined, PERMISSION_MANAGE)).toBe(false);
  });

  it("accorde tout à un superadministrateur via son drapeau", () => {
    expect(hasPermission(principal([], true), PERMISSION_MANAGE)).toBe(true);
    expect(hasPermission(principal([], true), "eticdocs.quoi.que.ce.soit")).toBe(true);
  });

  it("ne reconnaît AUCUN wildcard : `*` n'est pas une permission", () => {
    // ARCHITECTURE.md §5.1 : les permissions d'un superadministrateur arrivent
    // déjà développées, le wildcard n'apparaît jamais. L'accepter reviendrait à
    // inventer une règle que le serveur n'applique pas.
    expect(hasPermission(principal(["*"]), PERMISSION_MANAGE)).toBe(false);
  });

  it("distingue des codes de préfixe voisin", () => {
    expect(hasPermission(principal(["eticdocs.read.all"]), PERMISSION_READ)).toBe(false);
    expect(hasPermission(principal(["eticmembers.read"]), PERMISSION_READ)).toBe(false);
  });
});

describe("peutAdministrer (AUTH-08)", () => {
  it("ouvre l'admin à un manage", () => {
    expect(peutAdministrer(principal([PERMISSION_READ, PERMISSION_MANAGE]))).toBe(true);
  });

  it("la ferme à un read — lire n'est pas administrer", () => {
    expect(peutAdministrer(principal([PERMISSION_READ]))).toBe(false);
  });

  it("la ferme à un write — utiliser la carte n'est pas administrer", () => {
    expect(peutAdministrer(principal([PERMISSION_READ, PERMISSION_WRITE]))).toBe(false);
  });

  it("la ferme à un membre sans droit et à une session absente", () => {
    expect(peutAdministrer(principal([]))).toBe(false);
    expect(peutAdministrer(null)).toBe(false);
  });

  it("l'ouvre à un superadministrateur, même sans codes développés", () => {
    expect(peutAdministrer(principal([], true))).toBe(true);
  });
});

describe("libellePermission", () => {
  it("nomme les trois niveaux et rend tel quel un code inconnu", () => {
    expect(libellePermission(PERMISSION_READ)).toBe("lecture (eticdocs.read)");
    expect(libellePermission(PERMISSION_WRITE)).toBe("utilisation (eticdocs.write)");
    expect(libellePermission(PERMISSION_MANAGE)).toBe("administration (eticdocs.manage)");
    expect(libellePermission("eticdocs.inconnu")).toBe("eticdocs.inconnu");
  });
});
