/**
 * Journal — NFR-04, lecture seule. Le détail d'un événement s'ouvre dans un tiroir ; tri par
 * en-tête ; filtres du contrat combinables, portés par l'URL ; l'action se choisit par son
 * libellé.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AuditPage } from "./AuditPage";
import { chercher } from "@etic-insa/ui/test/controles";
import { MEMBRE_MANAGE, rendrePage, reponseJson, simulerApi } from "../test/rendu";

const EVENEMENTS = {
  items: [
    {
      id: 11,
      horodatage: "2026-09-10T08:00:00Z",
      acteur_type: "membre",
      acteur_type_libelle: "Membre",
      acteur_id: "m-1",
      acteur_nom: "Ada Lovelace",
      action: "document.statut",
      action_libelle: "Changement de statut",
      cible_type: "document",
      cible_libelle: "Document",
      cible_id: "42",
      details: { type_code: "CE", etude_numero: "2519", avant: "brouillon", apres: "envoye" },
      correlation_id: "corr-11",
    },
    {
      id: 12,
      horodatage: "2026-09-10T09:00:00Z",
      acteur_type: "systeme",
      acteur_type_libelle: "Système",
      acteur_id: null,
      acteur_nom: null,
      action: "incoherence.levee",
      action_libelle: "Incohérence levée",
      cible_type: "liaison_compte",
      cible_libelle: "Liaison de compte",
      cible_id: "7",
      details: null,
      correlation_id: null,
    },
  ],
  total: 2,
  limit: 50,
  offset: 0,
};

const ACTEURS = [
  { acteur_type: "membre", acteur_id: "m-1", acteur_nom: "Ada Lovelace", acteur_type_libelle: "Membre" },
  { acteur_type: "membre", acteur_id: "m-2", acteur_nom: "Responsable DSI", acteur_type_libelle: "Membre" },
  { acteur_type: "systeme", acteur_id: null, acteur_nom: null, acteur_type_libelle: "Système" },
];

function simuler() {
  return simulerApi(MEMBRE_MANAGE, [
    ["/api/v1/audit/acteurs", () => reponseJson(ACTEURS)],
    ["/api/v1/audit", () => reponseJson(EVENEMENTS)],
  ]);
}

describe("journal", () => {
  it("ouvre le détail d'un événement dans un tiroir, sans aucune action d'écriture", async () => {
    simuler();
    const { router } = rendrePage(<AuditPage />, "/audit");

    const ligne = (await screen.findByText("Changement de statut")).closest("tr")!;
    expect(screen.queryByText(/"apres": "envoye"/)).toBeNull();
    // L'acteur par son nom, la catégorie à défaut (action système).
    expect(within(ligne).getByText("Ada Lovelace")).toBeDefined();
    const ligneSysteme = screen.getByText("Incohérence levée").closest("tr")!;
    expect(within(ligneSysteme).getByText("Système")).toBeDefined();

    fireEvent.click(ligne);
    await waitFor(() => expect(router.state.location.search).toBe("?evenement=11"));
    const tiroir = within(await screen.findByRole("dialog"));
    // Pas de code d'action ; identifiants et contexte, sous « Détails techniques », sont
    // dépliés d'emblée : on ouvre un journal pour dépanner.
    expect(tiroir.queryByText("document.statut")).toBeNull();
    const repli = tiroir.getByRole("button", { name: "Détails techniques" });
    expect(repli.getAttribute("aria-expanded")).toBe("true");
    expect(tiroir.getByText(/"apres": "envoye"/)).toBeDefined();
    expect(tiroir.getByText("m-1")).toBeDefined();
    expect(tiroir.getByText("42")).toBeDefined();
    expect(tiroir.getByText("corr-11")).toBeDefined();
    // Chaque identifiant technique dit ce qu'il est, en infobulle.
    fireEvent.click(tiroir.getByText(/Il ne change pas quand le membre change de nom/));
    expect(
      await screen.findByText(/Identifiant du membre dans ETIC Members/, {
        selector: "[data-slot=toggletip-content]",
      }),
    ).toBeDefined();
    expect(tiroir.getByText(/les événements d'une même opération le partagent/)).toBeDefined();
    expect(tiroir.getByText(/Identifiant interne de l'élément concerné/)).toBeDefined();
    // Lecture seule (NFR-04) : ni modifier ni supprimer.
    expect(
      screen.queryAllByRole("button").filter((b) => /supprimer|modifier/i.test(b.textContent ?? "")),
    ).toEqual([]);
  });

  it("sans contexte enregistré, les détails techniques ne gardent que l'identifiant de la cible", async () => {
    simuler();
    rendrePage(<AuditPage />, "/audit?evenement=12");

    const tiroir = within(await screen.findByRole("dialog"));
    expect(await tiroir.findByText("Liaison de compte")).toBeDefined();
    expect(tiroir.getByText("7")).toBeDefined();
    expect(tiroir.queryByText(/Identifiant de l'auteur/)).toBeNull();
    expect(tiroir.queryByText(/Corrélation/)).toBeNull();
  });

  it("nomme la cible par ce qu'on en connaît et la lie à son écran quand l'admin sait l'ouvrir", async () => {
    simuler();
    rendrePage(<AuditPage />, "/audit");

    const document = await screen.findByRole("link", { name: "Document CE · 2519" });
    expect(document.getAttribute("href")).toBe("/documents?document=42");
    // L'identifiant en base ne s'affiche pas, celui de l'acteur non plus.
    expect(screen.queryByText("42")).toBeNull();
    expect(screen.queryByText("m-1")).toBeNull();
    // Une liaison de compte n'a pas d'écran : nommée, sans lien.
    expect(screen.getByText("Liaison de compte")).toBeDefined();
    expect(screen.queryByRole("link", { name: /Liaison de compte/ })).toBeNull();
  });

  it("trie par en-tête de colonne et le dit au serveur", async () => {
    const simulation = simuler();
    rendrePage(<AuditPage />, "/audit");

    await screen.findByText("Changement de statut");
    // Tri par défaut : date décroissante.
    expect(
      simulation.appels.some((a) => a.url.includes("tri=horodatage") && a.url.includes("sens=desc")),
    ).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: /^Action/ }));
    await waitFor(() =>
      expect(
        simulation.appels.some((a) => a.url.includes("tri=action") && a.url.includes("sens=asc")),
      ).toBe(true),
    );

    // Second clic sur la même colonne : sens inversé.
    fireEvent.click(screen.getByRole("button", { name: /^Action/ }));
    await waitFor(() =>
      expect(
        simulation.appels.some((a) => a.url.includes("tri=action") && a.url.includes("sens=desc")),
      ).toBe(true),
    );
  });

  it("choisit l'action par son libellé et envoie son code exact", async () => {
    const simulation = simuler();
    const { router } = rendrePage(<AuditPage />, "/audit?offset=50");

    await screen.findByText("Changement de statut");
    await chercher(
      screen.getByRole("combobox", { name: "Action" }),
      "édition du json",
      "Édition du JSON d'étude",
    );

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (a) => a.url.includes("action=json.edition") && !a.url.includes("offset=50"),
        ),
      ).toBe(true),
    );
    expect(router.state.location.search).toBe("?action=json.edition");
  });

  it("n'envoie un filtre replié qu'après la pause de frappe, puis ramène en première page", async () => {
    const simulation = simuler();
    rendrePage(<AuditPage />, "/audit?offset=50");

    await screen.findByText("Changement de statut");
    fireEvent.click(screen.getByRole("button", { name: /^Plus de filtres/ }));
    const champ = await screen.findByLabelText(/^Identifiant de la cible/);
    fireEvent.change(champ, { target: { value: "4" } });
    fireEvent.change(champ, { target: { value: "42" } });

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (a) => a.url.includes("cible_id=42") && !a.url.includes("offset=50"),
        ),
      ).toBe(true),
    );
    expect(simulation.appels.filter((a) => a.url.includes("cible_id=")).length).toBe(1);
  });

  it("choisit l'auteur par son nom ou son titre et envoie son identifiant", async () => {
    const simulation = simuler();
    const { router } = rendrePage(<AuditPage />, "/audit");

    await screen.findByText("Changement de statut");
    // Le titre d'un compte fonctionnel est son nom d'annuaire.
    await chercher(screen.getByRole("combobox", { name: "Auteur" }), "dsi", "Responsable DSI");

    await waitFor(() => expect(router.state.location.search).toBe("?acteur=m-2"));
    await waitFor(() =>
      expect(simulation.appels.some((a) => a.url.includes("acteur_id=m-2"))).toBe(true),
    );
  });

  it("choisit les actions automatiques par « Système »", async () => {
    const simulation = simuler();
    const { router } = rendrePage(<AuditPage />, "/audit?acteur=m-1");

    const auteur = screen.getByRole("combobox", { name: "Auteur" });
    // L'auteur de l'URL se nomme par la liste des auteurs.
    await waitFor(() => expect((auteur as HTMLInputElement).value).toBe("Ada Lovelace"));
    await chercher(auteur, "sys", "Système");

    // L'un remplace l'autre : jamais les deux à la fois.
    await waitFor(() => expect(router.state.location.search).toBe("?acteur=systeme"));
    await waitFor(() =>
      expect(
        simulation.appels.some(
          (a) => a.url.includes("acteur_type=systeme") && !a.url.includes("acteur_id="),
        ),
      ).toBe(true),
    );
  });

  it("ne lie pas la cible d'une suppression, qui n'existe plus", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/audit",
        () =>
          reponseJson({
            ...EVENEMENTS,
            items: [
              {
                ...EVENEMENTS.items[0],
                action: "document.suppression",
                action_libelle: "Suppression d'un document",
              },
            ],
          }),
      ],
    ]);
    rendrePage(<AuditPage />, "/audit");

    await screen.findByText("Suppression d'un document");
    expect(screen.getByText("Document CE · 2519")).toBeDefined();
    expect(screen.queryByRole("link", { name: /Document/ })).toBeNull();
  });

  it("garde un filtre tapé quand « Plus de filtres » se referme avant la pause", async () => {
    const simulation = simuler();
    const { router } = rendrePage(<AuditPage />, "/audit");

    await screen.findByText("Changement de statut");
    fireEvent.click(screen.getByRole("button", { name: /^Plus de filtres/ }));
    fireEvent.change(await screen.findByLabelText(/^Corrélation/), {
      target: { value: "corr-11" },
    });
    fireEvent.keyDown(screen.getByLabelText(/^Corrélation/), { key: "Escape" });
    await waitFor(() => expect(screen.queryByLabelText(/^Corrélation/)).toBeNull());

    await waitFor(() => expect(router.state.location.search).toBe("?correlation_id=corr-11"));
    await waitFor(() =>
      expect(simulation.appels.some((a) => a.url.includes("correlation_id=corr-11"))).toBe(true),
    );
  });

  it("garde tous les filtres tapés quand « Plus de filtres » se referme avant la pause", async () => {
    simuler();
    const { router } = rendrePage(<AuditPage />, "/audit");

    await screen.findByText("Changement de statut");
    fireEvent.click(screen.getByRole("button", { name: /^Plus de filtres/ }));
    fireEvent.change(await screen.findByLabelText(/^Corrélation/), {
      target: { value: "corr-11" },
    });
    fireEvent.change(screen.getByLabelText(/^Identifiant de la cible/), {
      target: { value: "42" },
    });
    fireEvent.keyDown(screen.getByLabelText(/^Corrélation/), { key: "Escape" });
    await waitFor(() => expect(screen.queryByLabelText(/^Corrélation/)).toBeNull());

    // Les deux saisies recopiées à la fermeture, dans le même geste : aucune n'efface l'autre.
    await waitFor(() => {
      const params = new URLSearchParams(router.state.location.search);
      expect(params.get("correlation_id")).toBe("corr-11");
      expect(params.get("cible_id")).toBe("42");
    });
  });

  it.each([
    ["absent de la page", "999"],
    ["illisible", "abc"],
  ])("ouvre le tiroir d'un événement %s sur « introuvable », que « Fermer » retire de l'URL", async (_cas, id) => {
    simuler();
    const { router } = rendrePage(<AuditPage />, `/audit?action=document.statut&evenement=${id}`);

    const tiroir = within(await screen.findByRole("dialog"));
    expect(await tiroir.findByText("Événement introuvable")).toBeDefined();
    fireEvent.click(tiroir.getByRole("button", { name: "Fermer" }));

    // Le paramètre du tiroir part ; les filtres restent.
    await waitFor(() => expect(router.state.location.search).toBe("?action=document.statut"));
  });

  it("nomme le type de cible filtré par son libellé", async () => {
    simuler();
    rendrePage(<AuditPage />, "/audit?cible_type=balise");

    fireEvent.click(await screen.findByRole("button", { name: "Plus de filtres (1)" }));
    const filtre = await screen.findByRole("combobox", { name: /Type de cible/ });
    await waitFor(() => expect(filtre.textContent).toContain("Balise"));
  });

  it("distingue le journal filtré vide du journal vide", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/audit", () => reponseJson({ items: [], total: 0, limit: 50, offset: 0 })],
    ]);
    rendrePage(<AuditPage />, "/audit?cible_type=balise");

    expect(await screen.findByText("Aucun événement pour ces filtres")).toBeDefined();
    expect(screen.getByRole("button", { name: "Plus de filtres (1)" })).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Réinitialiser les filtres" }));
    expect(await screen.findByText("Aucun événement")).toBeDefined();
  });
});
