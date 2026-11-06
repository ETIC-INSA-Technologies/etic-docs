import { ErreurApi } from "@etic-insa/auth";
import { describe, expect, it } from "vitest";
import { decrireErreurDocs } from "./erreurs";

describe("decrireErreurDocs", () => {
  it("garde le message, le code et le détail d'un refus", () => {
    const refus = new ErreurApi(422, "validation_error", "Refusé.", { errors: [] });
    expect(decrireErreurDocs(refus)).toEqual({
      message: "Refusé.",
      code: "validation_error",
      detail: { errors: [] },
    });
  });

  it("ne garde que le message d'un service externe indisponible", () => {
    const panne = new ErreurApi(502, "external_service_unavailable", "HubSpot est indisponible.", {
      service: "hubspot",
      raison: "network_error",
    });
    const decrite = decrireErreurDocs(panne);
    expect(decrite.message).toBe("HubSpot est indisponible.");
    expect(decrite.detail).toBeUndefined();
  });
});
