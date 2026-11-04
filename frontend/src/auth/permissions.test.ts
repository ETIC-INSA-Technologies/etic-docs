import { describe, expect, it } from "vitest";
import {
  PERMISSION_MANAGE,
  PERMISSION_READ,
  PERMISSION_WRITE,
  libellePermission,
} from "./permissions";

describe("libellePermission", () => {
  it("nomme chaque droit d'ETIC Docs, code compris", () => {
    expect(libellePermission(PERMISSION_READ)).toBe("lecture (eticdocs.read)");
    expect(libellePermission(PERMISSION_WRITE)).toBe("utilisation (eticdocs.write)");
    expect(libellePermission(PERMISSION_MANAGE)).toBe("administration (eticdocs.manage)");
    expect(libellePermission("eticdocs.inconnu")).toBe("eticdocs.inconnu");
  });
});
