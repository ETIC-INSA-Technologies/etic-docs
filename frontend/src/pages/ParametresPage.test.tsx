/**
 * Paramètres applicatifs — ADM-04.
 *
 * Critère d'acceptation : « modifier au moins un paramètre persisté ». Le
 * backend était réel et testé ; l'écran, lui, ne l'était pas — et c'est lui que
 * le critère désigne.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ParametresPage } from "./ParametresPage";
import {
  MEMBRE_MANAGE,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
} from "../test/rendu";

const PARAMETRE = {
  cle: "documents.statut_import_defaut",
  valeur: "brouillon",
  updated_at: "2026-09-01T10:00:00Z",
};

describe("écran des paramètres", () => {
  it("enregistre une valeur modifiée (ADM-04)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/parametres", (_url, init) => reponseJson(init?.method === "PUT" ? PARAMETRE : [PARAMETRE])],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`);
    fireEvent.change(champ, { target: { value: '"signe"' } });
    fireEvent.click(screen.getByRole("button", { name: /enregistrer/i }));

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) => appel.methode === "PUT" && appel.url.includes(PARAMETRE.cle),
        ),
      ).toBe(true),
    );
  });

  it("refuse localement une valeur qui n'est pas du JSON", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/parametres", () => reponseJson([PARAMETRE])],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`);
    fireEvent.change(champ, { target: { value: "pas du json" } });

    expect(await screen.findByText(/JSON invalide/)).toBeDefined();
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });

  it("n'affirme pas que les valeurs par défaut viennent du fichier .env", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/parametres", () => reponseJson([])]]);
    rendrePage(<ParametresPage />, "/parametres");

    expect(await screen.findByText("Aucun paramètre enregistré")).toBeDefined();
    expect(screen.getByText(/valeur de repli prévue dans son code/)).toBeDefined();
    expect(screen.queryByText(/\.env/)).toBeNull();
    // La création reste accessible quand la table est vide : c'est là qu'elle sert.
    expect(screen.getByRole("button", { name: "Nouveau paramètre" })).toBeDefined();
  });

  it("crée une clé depuis l'écran, par la route de création stricte (ADM-04)", async () => {
    const corps: unknown[] = [];
    const simulation = simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/parametres",
        (_url, init) => {
          if (init?.method !== "POST") return reponseJson([PARAMETRE]);
          corps.push(JSON.parse(String(init.body)));
          return reponseJson({ ...PARAMETRE, cle: "taux.frais_gestion", valeur: 0.12 }, 201);
        },
      ],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau paramètre" }));
    const modale = within(screen.getByRole("dialog"));
    const creer = modale.getByRole("button", { name: "Créer" }) as HTMLButtonElement;
    expect(creer.disabled).toBe(true);

    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: " taux.frais_gestion " } });
    fireEvent.change(modale.getByLabelText("Valeur (JSON)"), { target: { value: "0.12" } });
    expect(creer.disabled).toBe(false);
    fireEvent.click(creer);

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) => appel.methode === "POST" && appel.url.endsWith("/api/v1/parametres"),
        ),
      ).toBe(true),
    );
    // `POST` refuse une clé existante (409) là où `PUT` l'écraserait : la
    // création ne passe jamais par `PUT`.
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
    expect(corps).toEqual([{ cle: "taux.frais_gestion", valeur: 0.12 }]);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("affiche le refus du serveur quand la clé a été créée entre-temps (409)", async () => {
    let listes = 0;
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/parametres",
        (_url, init) => {
          if (init?.method === "POST") {
            return reponseJson(
              {
                error: {
                  code: "conflict",
                  message: "Un paramètre porte déjà cette clé.",
                  details: { cle: "taux.frais_gestion" },
                },
              },
              409,
            );
          }
          listes += 1;
          return reponseJson([PARAMETRE]);
        },
      ],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau paramètre" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: "taux.frais_gestion" } });
    fireEvent.change(modale.getByLabelText("Valeur (JSON)"), { target: { value: "0.12" } });
    const listesAvant = listes;
    fireEvent.click(modale.getByRole("button", { name: "Créer" }));

    expect(await modale.findByText("Un paramètre porte déjà cette clé.")).toBeDefined();
    expect(modale.getByText("Saisie refusée")).toBeDefined();
    // Un conflit n'est pas une panne : ni « Réessayer », ni fermeture de la modale.
    expect(modale.queryByRole("button", { name: "Réessayer" })).toBeNull();
    expect(screen.getByRole("dialog")).toBeDefined();
    // La liste est relue : la clé créée ailleurs y apparaît.
    await waitFor(() => expect(listes).toBeGreaterThan(listesAvant));
  });

  it("refuse localement une clé que le serveur rejetterait", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/parametres", () => reponseJson([PARAMETRE])],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau paramètre" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: "Taux-Frais" } });
    fireEvent.change(modale.getByLabelText("Valeur (JSON)"), { target: { value: "1" } });

    expect(modale.getByText(/Clé invalide/)).toBeDefined();
    expect((modale.getByRole("button", { name: "Créer" }) as HTMLButtonElement).disabled).toBe(true);
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });

  it("signale localement une clé déjà listée, sans attendre le refus du serveur", async () => {
    // Confort : le serveur refuserait de toute façon (409), mais la liste
    // affichée suffit à le dire avant l'envoi.
    simulerApi(MEMBRE_MANAGE, [["/api/v1/parametres", () => reponseJson([PARAMETRE])]]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau paramètre" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: PARAMETRE.cle } });
    fireEvent.change(modale.getByLabelText("Valeur (JSON)"), { target: { value: '"signe"' } });

    expect(modale.getByText(/Cette clé existe déjà/)).toBeDefined();
    expect((modale.getByRole("button", { name: "Créer" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("ne garde pas « Enregistrer » actif sur une valeur équivalente autrement formatée", async () => {
    const objet = { ...PARAMETRE, cle: "exemple.objet", valeur: { a: 2, b: 1 } };
    simulerApi(MEMBRE_MANAGE, [["/api/v1/parametres", () => reponseJson([PARAMETRE, objet])]]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`);
    const [boutonScalaire, boutonObjet] = screen.getAllByRole("button", {
      name: "Enregistrer",
    }) as HTMLButtonElement[];

    fireEvent.change(champ, { target: { value: '  "brouillon" ' } });
    expect(boutonScalaire.disabled).toBe(true);
    fireEvent.change(champ, { target: { value: '"signe"' } });
    expect(boutonScalaire.disabled).toBe(false);

    // Espaces ET ordre des clés : PostgreSQL ne conserve ni l'un ni l'autre.
    fireEvent.change(screen.getByLabelText("Valeur de exemple.objet"), {
      target: { value: '{ "b" : 1, "a" : 2 }' },
    });
    expect(boutonObjet.disabled).toBe(true);
  });

  it("désactive « Enregistrer » une fois la valeur enregistrée, même saisie avec des espaces", async () => {
    let stockee: unknown = PARAMETRE.valeur;
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/parametres",
        (_url, init) => {
          if (init?.method === "PUT") {
            stockee = (JSON.parse(String(init.body)) as { valeur: unknown }).valeur;
            return reponseJson({ ...PARAMETRE, valeur: stockee });
          }
          return reponseJson([{ ...PARAMETRE, valeur: stockee }]);
        },
      ],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`);
    const bouton = screen.getByRole("button", { name: "Enregistrer" }) as HTMLButtonElement;
    fireEvent.change(champ, { target: { value: ' "signe" ' } });
    fireEvent.click(bouton);

    await waitFor(() => expect(stockee).toBe("signe"));
    // Attendre la fin de l'enregistrement : un bouton « occupé » est désactivé
    // pour une autre raison.
    await waitFor(() => expect(bouton.getAttribute("aria-busy")).toBeNull());
    expect(bouton.disabled).toBe(true);
  });

  it("présente un refus de validation du serveur comme une saisie à corriger", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/parametres",
        (_url, init) =>
          init?.method === "PUT"
            ? reponseJson(
                {
                  error: {
                    code: "validation_error",
                    message: "Statut inconnu pour ce paramètre.",
                    details: { cle: PARAMETRE.cle, valeurs_admises: ["brouillon", "signe"] },
                  },
                },
                422,
              )
            : reponseJson([PARAMETRE]),
      ],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`);
    fireEvent.change(champ, { target: { value: '"sgne"' } });
    fireEvent.click(screen.getByRole("button", { name: /enregistrer/i }));

    expect(await screen.findByText("Saisie refusée")).toBeDefined();
    expect(screen.getByText("Statut inconnu pour ce paramètre.")).toBeDefined();
    expect(screen.getByText(/Valeurs admises/).textContent).toBe(
      'Valeurs admises : "brouillon", "signe"',
    );
    // Un refus de saisie n'est pas une panne : pas de « Réessayer ».
    expect(screen.queryByRole("button", { name: "Réessayer" })).toBeNull();
  });

  it("liste les motifs d'un refus de schéma (details.errors)", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/parametres",
        (_url, init) =>
          init?.method === "PUT"
            ? reponseErreur("validation_error", 422, {
                errors: [{ loc: ["body", "valeur"], type: "value_error", msg: "Statut inconnu." }],
              })
            : reponseJson([PARAMETRE]),
      ],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`);
    fireEvent.change(champ, { target: { value: '"sgne"' } });
    fireEvent.click(screen.getByRole("button", { name: /enregistrer/i }));

    expect(await screen.findByText("Statut inconnu.")).toBeDefined();
    expect(screen.getByText("Saisie refusée")).toBeDefined();
    // Les emplacements internes du contrat ne sont pas montrés.
    expect(screen.queryByText(/body/)).toBeNull();
  });
});
