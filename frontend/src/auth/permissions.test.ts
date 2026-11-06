import { describe, expect, it } from "vitest";
import {
  PERMISSION_MANAGE,
  PERMISSION_READ,
  PERMISSION_WRITE,
  libellePermission,
} from "./permissions";

describe("libellePermission", () => {
  it("nomme chaque droit d'ETIC Docs, sans son code", () => {
    expect(libellePermission(PERMISSION_READ)).toBe("Lecture");
    expect(libellePermission(PERMISSION_WRITE)).toBe("Utilisation");
    expect(libellePermission(PERMISSION_MANAGE)).toBe("Administration");
    expect(libellePermission("eticdocs.inconnu")).toBe("eticdocs.inconnu");
  });
});
