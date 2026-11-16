/**
 * Paramètres applicatifs — ADM-04.
 *
 * Critère d'acceptation : « modifier au moins un paramètre persisté ». Le
 * backend était réel et testé ; l'écran, lui, ne l'était pas — et c'est lui que
 * le critère désigne.
 *
 * La page est un seul formulaire : chaque réglage modifié part au même
 * « Enregistrer », et son refus s'affiche sous son champ.
 */
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ParametresPage } from "./ParametresPage";
import type { ReglageParametre } from "../types/api";
import { choisir, optionsDe, valeurAffichee } from "../test/controles";
import {
  MEMBRE_MANAGE,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
} from "../test/rendu";

/** Une clé sans champ propre : elle se règle en JSON, dans « Paramètres avancés ». */
const PARAMETRE = {
  cle: "exemple.seuil",
  valeur: 24,
  updated_at: "2026-09-01T10:00:00Z",
};

/** Avant la route des paramètres, dont l'URL est un préfixe : sans clé, pas de catalogue. */
const SANS_CATALOGUE: [string, () => Response] = [
  "/api/v1/parametres/ia/modeles",
  () => reponseErreur("not_found", 404),
];

/** Une entrée du registre du serveur, telle que `GET /parametres/reglages` la sert. */
function regle(
  cle: string,
  defaut: number | string | null,
  refus: string,
  bornes: ReglageParametre["bornes"] = {},
  entier = false,
): ReglageParametre {
  return {
    cle,
    defaut,
    refus,
    bornes: { minimum: null, minimum_exclu: null, maximum: null, maximum_exclu: null, ...bornes },
    entier,
  };
}

const POURCENTAGE = "Ce pourcentage se règle de 0 à moins de 100 : 15 pour 15 %.";

/** Le registre du serveur (`services/parametres.py::REGLAGES`). */
const REGLAGES: ReglageParametre[] = [
  regle(
    "seuil.fraicheur_heures",
    24,
    "Le seuil de fraîcheur est un nombre d'heures strictement positif (ex. 24).",
    { minimum_exclu: 0 },
  ),
  regle("pourcentage.frais_gestion_defaut", 15, POURCENTAGE, { minimum: 0, maximum_exclu: 100 }),
  regle("pourcentage.eco_participation_defaut", 3, POURCENTAGE, { minimum: 0, maximum_exclu: 100 }),
  regle("pourcentage.acompte_defaut", 30, "De 1 % à 99 %, au centième.", { minimum: 1, maximum: 99 }),
  regle(
    "montant.prix_jeh_defaut",
    450,
    "Le prix du JEH par défaut est un nombre entier d'euros, de 1 à 5000 : 450 pour 450 €.",
    { minimum: 1, maximum: 5000 },
    true,
  ),
  regle(
    "duree_recette_intermediaire_semaines",
    1,
    "La durée de recette est un nombre entier de semaines, de 1 à 52 : 1 pour 1 semaine.",
    { minimum: 1, maximum: 52 },
    true,
  ),
  regle(
    "duree_recette_finale_semaines",
    2,
    "La durée de recette est un nombre entier de semaines, de 1 à 52 : 2 pour 2 semaines.",
    { minimum: 1, maximum: 52 },
    true,
  ),
  regle(
    "delai_validite_proposition_jours",
    30,
    "Le délai de validité est un nombre entier de jours, de 1 à 365 : 30 pour 30 jours.",
    { minimum: 1, maximum: 365 },
    true,
  ),
  regle(
    "retribution.taux_normal_min",
    50,
    "La borne basse du taux de rétribution normal est un pourcentage entier, de 0 à 100 : 50 pour 50 %.",
    { minimum: 0, maximum: 100 },
    true,
  ),
  regle(
    "retribution.taux_normal_max",
    60,
    "La borne haute du taux de rétribution normal est un pourcentage entier, de 0 à 100 : 60 pour 60 %.",
    { minimum: 0, maximum: 100 },
    true,
  ),
  regle("ia.cle_api", null, "La clé API se saisit en entier, telle que le fournisseur l'a délivrée."),
  regle(
    "ia.modele",
    "claude-sonnet-5-5",
    "Le modèle se désigne par son identifiant, sans espace (ex. claude-sonnet-5-5).",
  ),
  regle("ia.effort", "low", "L'effort est l'un des niveaux low, medium, high."),
  regle(
    "signature.adresse_president",
    null,
    "L'adresse de signature du président est une adresse e-mail valide (ex. signature@etic-insa.com), obligatoire quand elle est activée.",
  ),
  regle(
    "signature.validite_jours",
    30,
    "La validité d'une demande de signature est un nombre entier de jours, de 1 à 365 : 30 pour 30 jours.",
    { minimum: 1, maximum: 365 },
    true,
  ),
  regle(
    "signature.rappel_expiration_jours",
    5,
    "Le rappel avant expiration est un nombre entier de jours, de 1 à 30 : 5 pour 5 jours.",
    { minimum: 1, maximum: 30 },
    true,
  ),
  regle(
    "slack.canal_alertes",
    null,
    "L'identifiant d'un canal Slack commence par C ou G, suivi de lettres majuscules et de chiffres (C0123ABCD) — dans Slack, détails du canal, en bas. Vide : aucune alerte.",
  ),
];

/** Le défaut d'une clé du registre. */
const defautDe = (cle: string) => REGLAGES.find((r) => r.cle === cle)?.defaut ?? null;

/** Avant la route des paramètres, dont l'URL est un préfixe. */
const DEFAUTS_SERVIS: [string, () => Response] = [
  "/api/v1/parametres/reglages",
  () => reponseJson(REGLAGES),
];

/** Le « Enregistrer » de la page, unique. */
function boutonEnregistrer() {
  return screen.getByRole<HTMLButtonElement>("button", { name: "Enregistrer" });
}

/** Un bouton inactif reste focalisable : il le dit par `aria-disabled`. */
function inactif(bouton: HTMLElement) {
  return bouton.getAttribute("aria-disabled") === "true" || (bouton as HTMLButtonElement).disabled;
}

/** Rien ne part : la barre d'enregistrement est absente, ou son bouton inactif. */
function rienAEnregistrer() {
  const bouton = screen.queryByRole("button", { name: "Enregistrer" });
  return bouton === null || inactif(bouton);
}

/** Déplie « Paramètres avancés », replié d'office. */
async function ouvrirAvances() {
  const repli = await screen.findByRole("button", { name: /Paramètres avancés/ });
  if (repli.getAttribute("aria-expanded") !== "true") fireEvent.click(repli);
}

/** Le champ JSON d'une clé sans champ propre. */
async function champAvance(cle: string) {
  await ouvrirAvances();
  return screen.findByLabelText(cle);
}

async function boutonNouveauParametre() {
  await ouvrirAvances();
  return screen.findByRole("button", { name: "Nouveau paramètre" });
}

describe("écran des paramètres", () => {
  it("enregistre une valeur modifiée (ADM-04)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE, DEFAUTS_SERVIS,
      ["/api/v1/parametres", (_url, init) => reponseJson(init?.method === "PUT" ? PARAMETRE : [PARAMETRE])],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await champAvance(PARAMETRE.cle);
    fireEvent.change(champ, { target: { value: "48" } });
    fireEvent.click(boutonEnregistrer());

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) => appel.methode === "PUT" && appel.url.includes(PARAMETRE.cle),
        ),
      ).toBe(true),
    );
    // Un seul réglage modifié : un seul envoi.
    expect(simulation.appels.filter((appel) => appel.methode === "PUT")).toHaveLength(1);
  });

  it("refuse localement une valeur qui n'est pas du JSON", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE, DEFAUTS_SERVIS,
      ["/api/v1/parametres", () => reponseJson([PARAMETRE])],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await champAvance(PARAMETRE.cle);
    fireEvent.change(champ, { target: { value: "pas du json" } });

    expect(await screen.findByText(/JSON invalide/)).toBeDefined();
    expect(rienAEnregistrer()).toBe(true);
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });

  it("n'affirme pas que les valeurs par défaut viennent du fichier .env", async () => {
    simulerApi(MEMBRE_MANAGE, [SANS_CATALOGUE, DEFAUTS_SERVIS, ["/api/v1/parametres", () => reponseJson([])]]);
    rendrePage(<ParametresPage />, "/parametres");

    await ouvrirAvances();
    expect(screen.getByText(/Aucun autre paramètre enregistré/)).toBeDefined();
    expect(screen.getByText(/sa valeur par défaut s'applique/)).toBeDefined();
    expect(screen.queryByText(/\.env/)).toBeNull();
    // La création reste accessible quand la liste est vide : c'est là qu'elle sert.
    expect(screen.getByRole("button", { name: "Nouveau paramètre" })).toBeDefined();
  });

  it("range les réglages par domaine, sous un seul « Enregistrer » montré dès qu'un réglage change", async () => {
    simulerApi(MEMBRE_MANAGE, [SANS_CATALOGUE, DEFAUTS_SERVIS, ["/api/v1/parametres", () => reponseJson([])]]);
    rendrePage(<ParametresPage />, "/parametres");

    await screen.findByRole("textbox", { name: "Prix du JEH" });
    expect(screen.getAllByRole("heading", { level: 2 }).map((titre) => titre.textContent)).toEqual([
      "Montants par défaut",
      "Documents générés",
      "Rétribution des intervenants",
      "Signature électronique",
      "Analyse des documents",
      "Slack",
      "Synchronisation avec HubSpot",
    ]);
    // Rien à enregistrer : pas de barre, qui flotterait sans rien dire.
    expect(screen.queryByRole("button", { name: "Enregistrer" })).toBeNull();
    // Les clés sans champ propre sont repliées.
    expect(screen.queryByRole("button", { name: "Nouveau paramètre" })).toBeNull();

    fireEvent.change(screen.getByRole("textbox", { name: "Prix du JEH" }), { target: { value: "500" } });
    expect(screen.getAllByRole("button", { name: "Enregistrer" })).toHaveLength(1);
    expect(inactif(boutonEnregistrer())).toBe(false);
  });

  it("déplie d'office les paramètres avancés quand l'un est à corriger", async () => {
    simulerApi(MEMBRE_MANAGE, [SANS_CATALOGUE, DEFAUTS_SERVIS, ["/api/v1/parametres", () => reponseJson([PARAMETRE])]]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await champAvance(PARAMETRE.cle);
    fireEvent.change(champ, { target: { value: "pas du json" } });
    fireEvent.click(screen.getByRole("button", { name: /Paramètres avancés/ }));
    // Replié, le champ fautif bloquerait l'enregistrement sans se montrer.
    expect(screen.getByLabelText(PARAMETRE.cle)).toBeDefined();
  });

  it("crée une clé depuis l'écran, par la route de création stricte (ADM-04)", async () => {
    const corps: unknown[] = [];
    const simulation = simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE, DEFAUTS_SERVIS,
      [
        "/api/v1/parametres",
        (_url, init) => {
          if (init?.method !== "POST") return reponseJson([PARAMETRE]);
          corps.push(JSON.parse(String(init.body)));
          return reponseJson({ ...PARAMETRE, cle: "seuil.relance_jours", valeur: 0.12 }, 201);
        },
      ],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.click(await boutonNouveauParametre());
    const modale = within(await screen.findByRole("dialog"));
    const creer = modale.getByRole("button", { name: "Créer" });
    expect(inactif(creer)).toBe(true);

    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: " seuil.relance_jours " } });
    fireEvent.change(modale.getByLabelText("Valeur (JSON)"), { target: { value: "0.12" } });
    expect(inactif(creer)).toBe(false);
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
    expect(corps).toEqual([{ cle: "seuil.relance_jours", valeur: 0.12 }]);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    // Rouvert, le dialogue garde de nouveau sa saisie.
    fireEvent.click(screen.getByRole("button", { name: "Nouveau paramètre" }));
    const seconde = within(await screen.findByRole("dialog"));
    fireEvent.change(seconde.getByLabelText("Clé"), { target: { value: "seuil.autre" } });
    fireEvent.click(seconde.getByRole("button", { name: "Annuler" }));
    expect(await seconde.findByText("Abandonner la saisie ?")).toBeDefined();
  });

  it("affiche le refus du serveur quand la clé a été créée entre-temps (409)", async () => {
    let listes = 0;
    simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE, DEFAUTS_SERVIS,
      [
        "/api/v1/parametres",
        (_url, init) => {
          if (init?.method === "POST") {
            return reponseJson(
              {
                error: {
                  code: "conflict",
                  message: "Un paramètre porte déjà cette clé.",
                  details: { cle: "seuil.relance_jours" },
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

    fireEvent.click(await boutonNouveauParametre());
    const modale = within(await screen.findByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: "seuil.relance_jours" } });
    fireEvent.change(modale.getByLabelText("Valeur (JSON)"), { target: { value: "0.12" } });
    const listesAvant = listes;
    fireEvent.click(modale.getByRole("button", { name: "Créer" }));

    expect(await modale.findByText("Un paramètre porte déjà cette clé.")).toBeDefined();
    // Ni code technique, ni « Réessayer », ni fermeture du dialogue.
    expect(modale.queryByText(/conflict/)).toBeNull();
    expect(modale.queryByRole("button", { name: "Réessayer" })).toBeNull();
    expect(screen.getByRole("dialog")).toBeDefined();
    // La liste est relue : la clé créée ailleurs y apparaît.
    await waitFor(() => expect(listes).toBeGreaterThan(listesAvant));
  });

  it("refuse localement une clé que le serveur rejetterait", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE, DEFAUTS_SERVIS,
      ["/api/v1/parametres", () => reponseJson([PARAMETRE])],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.click(await boutonNouveauParametre());
    const modale = within(await screen.findByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: "Taux-Frais" } });
    fireEvent.change(modale.getByLabelText("Valeur (JSON)"), { target: { value: "1" } });

    expect(modale.getByText(/Clé invalide/)).toBeDefined();
    expect(inactif(modale.getByRole("button", { name: "Créer" }))).toBe(true);
    expect(simulation.appels.some((appel) => appel.methode === "POST")).toBe(false);
  });

  it("signale localement une clé déjà listée, sans attendre le refus du serveur", async () => {
    // Confort : le serveur refuserait de toute façon (409), mais la liste
    // affichée suffit à le dire avant l'envoi.
    simulerApi(MEMBRE_MANAGE, [SANS_CATALOGUE, DEFAUTS_SERVIS, ["/api/v1/parametres", () => reponseJson([PARAMETRE])]]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.click(await boutonNouveauParametre());
    const modale = within(await screen.findByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: PARAMETRE.cle } });
    fireEvent.change(modale.getByLabelText("Valeur (JSON)"), { target: { value: "48" } });

    expect(modale.getByText(/Cette clé existe déjà/)).toBeDefined();
    expect(inactif(modale.getByRole("button", { name: "Créer" }))).toBe(true);
  });

  it("ne ferme pas d'un geste distrait le dialogue de création déjà rempli", async () => {
    simulerApi(MEMBRE_MANAGE, [SANS_CATALOGUE, DEFAUTS_SERVIS, ["/api/v1/parametres", () => reponseJson([])]]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.click(await boutonNouveauParametre());
    const modale = within(await screen.findByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: "seuil.relance_jours" } });
    fireEvent.click(modale.getByRole("button", { name: "Annuler" }));

    expect(await modale.findByText("Abandonner la saisie ?")).toBeDefined();
    expect(screen.getByRole("dialog")).toBeDefined();
  });

  it("ne garde pas « Enregistrer » actif sur une valeur équivalente autrement formatée", async () => {
    const objet = { ...PARAMETRE, cle: "exemple.objet", valeur: { a: 2, b: 1 } };
    simulerApi(MEMBRE_MANAGE, [SANS_CATALOGUE, DEFAUTS_SERVIS, ["/api/v1/parametres", () => reponseJson([PARAMETRE, objet])]]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await champAvance(PARAMETRE.cle);
    fireEvent.change(champ, { target: { value: "  24 " } });
    expect(rienAEnregistrer()).toBe(true);
    fireEvent.change(champ, { target: { value: "48" } });
    expect(inactif(boutonEnregistrer())).toBe(false);
    fireEvent.change(champ, { target: { value: "24" } });

    // Espaces ET ordre des clés : PostgreSQL ne conserve ni l'un ni l'autre.
    fireEvent.change(screen.getByLabelText("exemple.objet"), {
      target: { value: '{ "b" : 1, "a" : 2 }' },
    });
    expect(rienAEnregistrer()).toBe(true);
  });

  it("désactive « Enregistrer » une fois la valeur enregistrée, même saisie avec des espaces", async () => {
    let stockee: unknown = PARAMETRE.valeur;
    simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE, DEFAUTS_SERVIS,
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

    const champ = await champAvance(PARAMETRE.cle);
    fireEvent.change(champ, { target: { value: " 48 " } });
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(stockee).toBe(48));
    expect(await screen.findByText("Enregistré")).toBeDefined();
    expect(rienAEnregistrer()).toBe(true);
  });

  it("présente un refus de validation du serveur sous le champ, comme une saisie à corriger", async () => {
    simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE, DEFAUTS_SERVIS,
      [
        "/api/v1/parametres",
        (_url, init) =>
          init?.method === "PUT"
            ? reponseJson(
                {
                  error: {
                    code: "validation_error",
                    message: "Valeur non admise pour ce paramètre.",
                    details: { cle: PARAMETRE.cle, valeurs_admises: ["admin", "hubspot"] },
                  },
                },
                422,
              )
            : reponseJson([PARAMETRE]),
      ],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await champAvance(PARAMETRE.cle);
    fireEvent.change(champ, { target: { value: '"sgne"' } });
    fireEvent.click(boutonEnregistrer());

    expect(await screen.findByText("Valeur non admise pour ce paramètre.")).toBeDefined();
    expect(screen.getByText(/Valeurs admises/).textContent).toBe(
      'Valeurs admises\xa0: "admin", "hubspot"',
    );
    expect(champ.getAttribute("aria-invalid")).toBe("true");
    // Un refus de saisie n'est pas une panne : pas de « Réessayer », pas de code.
    expect(screen.queryByRole("button", { name: "Réessayer" })).toBeNull();
    expect(screen.queryByText(/validation_error/)).toBeNull();
    expect(screen.queryByText("Enregistré")).toBeNull();

    // Corriger la saisie efface le refus qui la visait.
    fireEvent.change(champ, { target: { value: '"admin"' } });
    expect(screen.queryByText("Valeur non admise pour ce paramètre.")).toBeNull();
  });

  it("liste les motifs d'un refus de schéma (details.errors)", async () => {
    simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE, DEFAUTS_SERVIS,
      [
        "/api/v1/parametres",
        (_url, init) =>
          init?.method === "PUT"
            ? reponseErreur("validation_error", 422, {
                errors: [{ loc: ["body", "valeur"], type: "value_error", msg: "Valeur non admise." }],
              })
            : reponseJson([PARAMETRE]),
      ],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await champAvance(PARAMETRE.cle);
    fireEvent.change(champ, { target: { value: '"sgne"' } });
    fireEvent.click(boutonEnregistrer());

    expect(await screen.findByText("Valeur non admise.")).toBeDefined();
    // Les emplacements internes du contrat ne sont pas montrés.
    expect(screen.queryByText(/body/)).toBeNull();
  });

  it("dit une panne du serveur en bandeau, sans code technique", async () => {
    simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE, DEFAUTS_SERVIS,
      [
        "/api/v1/parametres",
        (_url, init) =>
          init?.method === "PUT"
            ? reponseErreur("internal_error", 500)
            : reponseJson([PARAMETRE]),
      ],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(await champAvance(PARAMETRE.cle), { target: { value: "48" } });
    fireEvent.click(boutonEnregistrer());

    expect(await screen.findByText(/Refus : internal_error/)).toBeDefined();
    expect(screen.queryByText(/^internal_error/)).toBeNull();
  });
});

/* -- Réglages à champ propre : frais, prix, durées, signature, Slack, IA (ADM-04, §8.4) -- */

const FRAIS_GESTION = {
  cle: "pourcentage.frais_gestion_defaut",
  valeur: 15,
  updated_at: "2026-09-20T09:00:00Z",
};

/** Ce que l'API renvoie d'un secret : jamais le clair, seulement l'aperçu (NFR-02). */
const APERCU = "sk-ant-api03-1FL...ZwAA";

const CLE_API = {
  cle: "ia.cle_api",
  valeur: { secret: true, apercu: APERCU },
  updated_at: "2026-09-20T09:00:00Z",
};

const MODELE = {
  cle: "ia.modele",
  valeur: "claude-opus-5",
  updated_at: "2026-09-20T09:00:00Z",
};

interface Ecriture {
  cle: string;
  valeur: unknown;
}

/**
 * Serveur simulé : la liste part de `lignes`, et chaque `PUT` y écrit — comme le
 * vrai, qui masque la valeur d'un secret dans sa réponse. `catalogue` : les
 * modèles que le fournisseur proposerait, servis comme le vrai serveur tant
 * qu'une clé est enregistrée ; absent, la liste est indisponible.
 */
function simulerReglages(
  lignes: { cle: string; valeur: unknown; updated_at: string }[],
  catalogue?: { id: string; nom: string }[],
) {
  const ecritures: Ecriture[] = [];
  const simulation = simulerApi(MEMBRE_MANAGE, [
    DEFAUTS_SERVIS,
    catalogue === undefined
      ? SANS_CATALOGUE
      : [
          "/api/v1/parametres/ia/modeles",
          () =>
            lignes.some((ligne) => ligne.cle === CLE_API.cle)
              ? reponseJson(catalogue)
              : reponseErreur("not_found", 404),
        ],
    [
      "/api/v1/parametres",
      (url, init) => {
        if (init?.method !== "PUT") return reponseJson(lignes);
        const cle = decodeURIComponent(url.split("/parametres/")[1] ?? "");
        const valeur = (JSON.parse(String(init.body)) as { valeur: unknown }).valeur;
        ecritures.push({ cle, valeur });
        const index = lignes.findIndex((existante) => existante.cle === cle);
        // Le défaut d'une clé du registre la supprime : la réponse est `null`.
        if (valeur === defautDe(cle)) {
          if (index !== -1) lignes.splice(index, 1);
          return reponseJson(null);
        }
        const servie = cle === CLE_API.cle ? { secret: true, apercu: APERCU } : valeur;
        const ligne = { cle, valeur: servie, updated_at: "2026-09-23T09:00:00Z" };
        if (index === -1) lignes.push(ligne);
        else lignes[index] = ligne;
        return reponseJson(ligne);
      },
    ],
  ]);
  return { simulation, ecritures };
}

describe("frais par défaut en pourcentage (ADM-04, §5.4.4)", () => {
  it("enregistre le pourcentage saisi, tel quel", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByRole("textbox", { name: "Frais de gestion" });
    fireEvent.change(champ, { target: { value: "12,5" } });
    fireEvent.click(boutonEnregistrer());

    // 12,5 saisi, 12.5 enregistré : le serveur en déduit le montant de chaque étude.
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "pourcentage.frais_gestion_defaut", valeur: 12.5 });
  });

  it("enregistre d'un seul geste plusieurs réglages modifiés", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(await screen.findByRole("textbox", { name: "Frais de gestion" }), {
      target: { value: "12" },
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Acompte" }), { target: { value: "40" } });
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(ecritures).toHaveLength(2));
    expect(ecritures).toEqual([
      { cle: "pourcentage.frais_gestion_defaut", valeur: 12 },
      { cle: "pourcentage.acompte_defaut", valeur: 40 },
    ]);
  });

  // Les bornes elles-mêmes sont éprouvées en logique pure (`lib/parametres.test.ts`) : ici, une
  // seule valeur refusée et une seule enregistrée par champ, pour le branchement de la page.
  it("refuse « 100 » avant tout envoi, en langage métier", async () => {
    const { simulation } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByRole("textbox", { name: "Éco-participation" });
    fireEvent.change(champ, { target: { value: "100" } });

    expect(screen.getByText(/de 0 à moins de 100/)).toBeDefined();
    expect(champ.getAttribute("aria-invalid")).toBe("true");
    expect(rienAEnregistrer()).toBe(true);
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });

  it("règle l'acompte et les deux durées de recette, chacun avec son champ propre", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const acompte = await screen.findByRole<HTMLInputElement>("textbox", { name: "Acompte" });
    const intermediaire = screen.getByRole<HTMLInputElement>("textbox", {
      name: "Recette d'un livrable intermédiaire",
    });
    const finale = screen.getByRole<HTMLInputElement>("textbox", { name: "Recette du livrable final" });
    expect([acompte.value, intermediaire.value, finale.value]).toEqual([
      "30",
      "1",
      "2",
    ]);

    fireEvent.change(finale, { target: { value: "1,5" } });
    expect(screen.getByText(/nombre entier de semaines/)).toBeDefined();
    fireEvent.change(finale, { target: { value: "3" } });
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "duree_recette_finale_semaines", valeur: 3 });
  });

  it("monte l'intervalle normal du taux de rétribution borne haute d'abord", async () => {
    // Le serveur juge chaque borne contre l'autre en vigueur : 70 avant 80 croiserait 60.
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const basse = await screen.findByRole<HTMLInputElement>("textbox", { name: "Taux normal, à partir de" });
    const haute = screen.getByRole<HTMLInputElement>("textbox", { name: "Taux normal, jusqu'à" });
    expect([basse.value, haute.value]).toEqual(["50", "60"]);
    fireEvent.change(basse, { target: { value: "70" } });
    fireEvent.change(haute, { target: { value: "80" } });
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(ecritures).toHaveLength(2));
    expect(ecritures).toEqual([
      { cle: "retribution.taux_normal_max", valeur: 80 },
      { cle: "retribution.taux_normal_min", valeur: 70 },
    ]);
  });

  it("descend l'intervalle normal borne basse d'abord", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(await screen.findByRole("textbox", { name: "Taux normal, jusqu'à" }), {
      target: { value: "45" },
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Taux normal, à partir de" }), {
      target: { value: "40" },
    });
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(ecritures).toHaveLength(2));
    expect(ecritures.map((ecriture) => ecriture.cle)).toEqual([
      "retribution.taux_normal_min",
      "retribution.taux_normal_max",
    ]);
  });

  it("juge les bornes contre la valeur appliquée, pas une valeur enregistrée inexploitable", async () => {
    // 150 n'est pas admis : le serveur applique 60, contre lequel 70 croise.
    simulerReglages([
      { cle: "retribution.taux_normal_max", valeur: 150, updated_at: "2026-11-17T09:00:00Z" },
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(await screen.findByRole("textbox", { name: "Taux normal, à partir de" }), {
      target: { value: "70" },
    });

    expect(
      screen.getByText("La borne basse du taux normal ne peut pas dépasser la borne haute."),
    ).toBeDefined();
  });

  it("refuse une borne basse au-dessus de la borne haute, sans rien envoyer", async () => {
    simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(await screen.findByRole("textbox", { name: "Taux normal, à partir de" }), {
      target: { value: "65" },
    });

    expect(
      screen.getByText("La borne basse du taux normal ne peut pas dépasser la borne haute."),
    ).toBeDefined();
    expect(rienAEnregistrer()).toBe(true);
  });

  it("refuse un acompte par défaut sous 1 %", async () => {
    simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(await screen.findByRole("textbox", { name: "Acompte" }), { target: { value: "0,5" } });
    expect(screen.getByText("De 1 % à 99 %, au centième.")).toBeDefined();
    expect(rienAEnregistrer()).toBe(true);
  });

  it("enregistre un acompte par défaut au centième", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(await screen.findByRole("textbox", { name: "Acompte" }), { target: { value: "30,25" } });
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "pourcentage.acompte_defaut", valeur: 30.25 });
  });

  it("règle le délai de validité d'une proposition avec son champ propre", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const delai = await screen.findByRole<HTMLInputElement>("textbox", { name: "Validité d'une proposition" });
    expect(delai.value).toBe("30");

    fireEvent.change(delai, { target: { value: "400" } });
    expect(screen.getByText(/nombre entier de jours/)).toBeDefined();
    fireEvent.change(delai, { target: { value: "45" } });
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "delai_validite_proposition_jours", valeur: 45 });
  });

  it("règle la validité et le rappel d'une demande de signature", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const validite = await screen.findByRole<HTMLInputElement>("textbox", {
      name: "Validité d'une demande de signature",
    });
    const rappel = screen.getByRole<HTMLInputElement>("textbox", { name: "Rappel avant expiration" });
    expect(validite.value).toBe("30");
    expect(rappel.value).toBe("5");

    fireEvent.change(validite, { target: { value: "366" } });
    expect(screen.getByText(/de 1 à 365/)).toBeDefined();
    fireEvent.change(validite, { target: { value: "60" } });
    fireEvent.change(rappel, { target: { value: "31" } });
    expect(screen.getByText(/de 1 à 30/)).toBeDefined();
    fireEvent.change(rappel, { target: { value: "7" } });
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(ecritures).toHaveLength(2));
    expect(ecritures).toEqual([
      { cle: "signature.validite_jours", valeur: 60 },
      { cle: "signature.rappel_expiration_jours", valeur: 7 },
    ]);
  });

  it("règle le canal Slack des alertes, vide pour les couper", async () => {
    const { ecritures } = simulerReglages([
      { cle: "slack.canal_alertes", valeur: "C0123ABCD", updated_at: "2026-09-01T10:00:00Z" },
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const canal = await screen.findByLabelText<HTMLInputElement>("Canal des alertes");
    expect(canal.value).toBe("C0123ABCD");
    expect(rienAEnregistrer()).toBe(true);

    fireEvent.change(canal, { target: { value: "#alertes" } });
    expect(screen.getByText(/commence par C ou G/)).toBeDefined();
    expect(rienAEnregistrer()).toBe(true);

    fireEvent.change(canal, { target: { value: "  g0456efgh " } });
    fireEvent.click(boutonEnregistrer());
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "slack.canal_alertes", valeur: "G0456EFGH" });

    fireEvent.change(canal, { target: { value: "" } });
    await waitFor(() => expect(inactif(boutonEnregistrer())).toBe(false));
    fireEvent.click(boutonEnregistrer());
    await waitFor(() => expect(ecritures).toHaveLength(2));
    expect(ecritures[1]).toEqual({ cle: "slack.canal_alertes", valeur: "" });
  });

  it("règle le prix du JEH par défaut, en euros entiers (PHA-04)", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const prix = await screen.findByRole<HTMLInputElement>("textbox", { name: "Prix du JEH" });
    expect(prix.value).toBe("450");

    fireEvent.change(prix, { target: { value: "412,5" } });
    expect(screen.getByText(/nombre entier d'euros, de 1 à 5000 : 450 pour 450 €/)).toBeDefined();
    expect(inactif(boutonEnregistrer())).toBe(true);
    fireEvent.change(prix, { target: { value: "412" } });
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "montant.prix_jeh_defaut", valeur: 412 });
  });

  it("montre le défaut du serveur quand rien n'est réglé, sans texte qui le dise", async () => {
    const { ecritures } = simulerReglages([FRAIS_GESTION]);
    rendrePage(<ParametresPage />, "/parametres");

    const frais = await screen.findByRole<HTMLInputElement>("textbox", { name: "Frais de gestion" });
    const eco = screen.getByRole<HTMLInputElement>("textbox", { name: "Éco-participation" });
    // Une vraie valeur, pas un texte indicatif qui passerait pour une saisie.
    expect(eco.value).toBe("3");
    expect(eco.placeholder).toBe("");
    expect(frais.value).toBe("15");
    // Ni « Valeur par défaut » ni « Défaut : … » : le défaut ne se lit que dans l'infobulle du ↶.
    expect(screen.queryByText(/par défaut\.|Défaut\s*:|Rétablir/)).toBeNull();

    // La valeur par défaut ressaisie ne part pas : c'est déjà elle qui s'applique.
    fireEvent.change(eco, { target: { value: "4" } });
    fireEvent.change(eco, { target: { value: "3" } });
    expect(rienAEnregistrer()).toBe(true);
    fireEvent.change(eco, { target: { value: "4" } });
    fireEvent.click(boutonEnregistrer());
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "pourcentage.eco_participation_defaut", valeur: 4 });
  });

  it("règle le délai au-delà duquel la synchronisation d'une étude est périmée", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const seuil = await screen.findByRole<HTMLInputElement>("textbox", { name: "Synchronisation périmée après" });
    expect(seuil.value).toBe("24");
    fireEvent.change(seuil, { target: { value: "0" } });
    expect(screen.getByText(/strictement positif/)).toBeDefined();
    // Jugé arrondi au centième, comme il partirait : 0,004 ferait 0.
    fireEvent.change(seuil, { target: { value: "0,004" } });
    expect(screen.getByText(/strictement positif/)).toBeDefined();
    fireEvent.change(seuil, { target: { value: "12,5" } });
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "seuil.fraicheur_heures", valeur: 12.5 });
    // Un réglage à champ propre ne se modifie pas aussi en JSON brut.
    await ouvrirAvances();
    expect(screen.queryByLabelText("seuil.fraicheur_heures")).toBeNull();
  });

  it("ne compte pas un champ vidé comme une modification : il n'efface rien", async () => {
    simulerReglages([FRAIS_GESTION]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(await screen.findByRole("textbox", { name: "Frais de gestion" }), { target: { value: "" } });
    expect(rienAEnregistrer()).toBe(true);
  });

  it("affiche le pourcentage enregistré tel quel, sans proposer de le réécrire", async () => {
    simulerReglages([FRAIS_GESTION]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByRole<HTMLInputElement>("textbox", { name: "Frais de gestion" });
    expect(champ.value).toBe("15");
    expect(rienAEnregistrer()).toBe(true);
    // Un réglage à champ propre ne se modifie pas aussi en JSON brut.
    expect(screen.queryByLabelText(FRAIS_GESTION.cle)).toBeNull();
  });

  it("n'affiche aucune date de modification", async () => {
    simulerReglages([FRAIS_GESTION, CLE_API, MODELE, PARAMETRE]);
    rendrePage(<ParametresPage />, "/parametres");

    expect(await champAvance(PARAMETRE.cle)).toBeDefined();
    expect(screen.queryByText(/Modifiée? le/)).toBeNull();
  });

  it("dit qu'une valeur enregistrée inexploitable est ignorée, plutôt que de la taire", async () => {
    // Écrite hors de l'API — le serveur refuse ce type à l'écriture et l'ignore
    // à la lecture : un champ vide laisserait croire à un réglage absent.
    simulerReglages([{ ...FRAIS_GESTION, valeur: "15 %" }]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByRole<HTMLInputElement>("textbox", { name: "Frais de gestion" });
    expect(champ.value).toBe("");
    expect(screen.getByText(/n'est pas un pourcentage : elle est ignorée/)).toBeDefined();
  });
});

describe("valeurs enregistrées inexploitables", () => {
  it("ne font pas passer la page pour modifiée ni ne bloquent un autre réglage", async () => {
    const { ecritures } = simulerReglages([
      { cle: "signature.validite_jours", valeur: 500, updated_at: "2026-09-01T10:00:00Z" },
      { cle: "signature.adresse_president", valeur: "foo", updated_at: "2026-09-01T10:00:00Z" },
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const validite = await screen.findByRole<HTMLInputElement>("textbox", {
      name: "Validité d'une demande de signature",
    });
    expect(validite.value).toBe("");
    expect(screen.getByText(/n'est pas un délai admis/)).toBeDefined();
    expect(screen.getByText(/La valeur enregistrée est inexploitable/)).toBeDefined();
    expect(rienAEnregistrer()).toBe(true);

    fireEvent.change(screen.getByRole("textbox", { name: "Frais de gestion" }), { target: { value: "12" } });
    fireEvent.click(boutonEnregistrer());
    await waitFor(() => expect(ecritures).toHaveLength(1));
    // Seul le réglage touché part : l'adresse inexploitable n'est pas réécrite en silence.
    expect(ecritures[0]).toEqual({ cle: "pourcentage.frais_gestion_defaut", valeur: 12 });
  });
});

describe("clé API du fournisseur d'IA : écriture seule (ADM-04, NFR-02)", () => {
  it("affiche l'aperçu, jamais la clé, et ne préremplit pas le champ", async () => {
    simulerReglages([CLE_API, MODELE]);
    rendrePage(<ParametresPage />, "/parametres");

    expect(await screen.findByText("Clé enregistrée")).toBeDefined();
    expect(screen.getByText(APERCU)).toBeDefined();

    const champ = await screen.findByLabelText<HTMLInputElement>("Remplacer la clé API");
    // Le champ part vide : il ne porte ni la clé (que l'API ne rend pas) ni son
    // aperçu (que le serveur refuserait en 422).
    expect(champ.value).toBe("");
    expect(champ.type).toBe("password");
    // Ni champ JSON : un aperçu réécrit en JSON effacerait la clé.
    expect(screen.queryByLabelText(CLE_API.cle)).toBeNull();
    expect(rienAEnregistrer()).toBe(true);
  });

  it("montre une clé chiffrée avec une autre clé serveur comme à ressaisir", async () => {
    simulerReglages([
      { ...CLE_API, valeur: { secret: true, apercu: APERCU, lisible: false } },
      MODELE,
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    expect(await screen.findByText("Clé à ressaisir")).toBeDefined();
    expect(screen.queryByText("Clé enregistrée")).toBeNull();
    expect(screen.getByLabelText("Remplacer la clé API")).toBeDefined();
  });

  it("envoie la clé saisie comme une chaîne, puis vide le champ", async () => {
    const { ecritures } = simulerReglages([CLE_API, MODELE]);
    rendrePage(<ParametresPage />, "/parametres");

    const clef = `sk-ant-api03-${"x".repeat(30)}`;
    const champ = await screen.findByLabelText<HTMLInputElement>("Remplacer la clé API");
    fireEvent.change(champ, { target: { value: ` ${clef} ` } });
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "ia.cle_api", valeur: clef });
    // Rien ne reste à l'écran de la clé qui vient d'être envoyée.
    await waitFor(() => expect(champ.value).toBe(""));
  });

  it("refuse une clé manifestement tronquée", async () => {
    const { simulation } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    expect(await screen.findByText("Aucune clé enregistrée")).toBeDefined();
    fireEvent.change(screen.getByLabelText("Clé API"), { target: { value: "sk-ant" } });

    expect(screen.getByText(/se saisit en entier/)).toBeDefined();
    expect(rienAEnregistrer()).toBe(true);
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });
});

const CATALOGUE = [
  { id: "claude-opus-5-5", nom: "Claude Opus 5.5" },
  { id: "claude-opus-5", nom: "Claude Opus 5" },
];

describe("modèle du fournisseur d'IA, choisi dans la liste du fournisseur (ADM-04)", () => {
  it("propose les modèles de la clé et enregistre celui qui est choisi", async () => {
    const { ecritures } = simulerReglages([CLE_API, MODELE], CATALOGUE);
    rendrePage(<ParametresPage />, "/parametres");

    const liste = await screen.findByRole("combobox", { name: "Modèle" });
    await waitFor(() => expect(inactif(liste)).toBe(false));
    expect(valeurAffichee(liste)).toBe("Claude Opus 5");
    expect(await optionsDe(liste)).toEqual(["Claude Opus 5.5", "Claude Opus 5"]);

    expect(rienAEnregistrer()).toBe(true);
    await choisir(liste, "Claude Opus 5.5");
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "ia.modele", valeur: "claude-opus-5-5" });
  });

  it("ne relit la liste chez le fournisseur qu'au changement de clé", async () => {
    const { simulation, ecritures } = simulerReglages([CLE_API, MODELE], CATALOGUE);
    rendrePage(<ParametresPage />, "/parametres");
    const lectures = () =>
      simulation.appels.filter((appel) => appel.url.endsWith("/parametres/ia/modeles")).length;

    // La liste est lue dès l'ouverture de l'écran : son modèle enregistré s'affiche.
    await waitFor(() =>
      expect(valeurAffichee(screen.getByRole("combobox", { name: "Modèle" }))).toBe(
        "Claude Opus 5",
      ),
    );
    fireEvent.change(screen.getByRole("textbox", { name: "Frais de gestion" }), { target: { value: "12" } });
    fireEvent.click(boutonEnregistrer());
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(lectures()).toBe(1);

    fireEvent.change(screen.getByLabelText("Remplacer la clé API"), {
      target: { value: `sk-ant-api03-${"y".repeat(30)}` },
    });
    fireEvent.click(boutonEnregistrer());
    await waitFor(() => expect(lectures()).toBe(2));
  });

  it("garde dans la liste un identifiant saisi avant l'enregistrement de la clé", async () => {
    const { ecritures } = simulerReglages([], CATALOGUE);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(await screen.findByRole("textbox", { name: "Modèle" }), {
      target: { value: "claude-sonnet-5" },
    });
    fireEvent.change(screen.getByLabelText("Clé API"), {
      target: { value: `sk-ant-api03-${"z".repeat(30)}` },
    });
    fireEvent.click(boutonEnregistrer());

    // La clé part avant le modèle, que le fournisseur liste ensuite pour elle.
    await waitFor(() => expect(ecritures).toHaveLength(2));
    expect(ecritures.map((ecriture) => ecriture.cle)).toEqual(["ia.cle_api", "ia.modele"]);
    const liste = await screen.findByRole("combobox", { name: "Modèle" });
    await waitFor(() => expect(inactif(liste)).toBe(false));
    // Ce qui est enregistré est ce que la liste montre.
    expect(valeurAffichee(liste)).toBe("claude-sonnet-5 (indisponible)");
  });

  it("garde à l'écran un modèle enregistré que le fournisseur ne propose plus", async () => {
    simulerReglages([CLE_API, { ...MODELE, valeur: "claude-opus-4-1" }], CATALOGUE);
    rendrePage(<ParametresPage />, "/parametres");

    const liste = await screen.findByRole("combobox", { name: "Modèle" });
    await waitFor(() => expect(inactif(liste)).toBe(false));
    expect(valeurAffichee(liste)).toBe("claude-opus-4-1 (indisponible)");
    expect(await optionsDe(liste)).toContain("claude-opus-4-1 (indisponible)");
  });

  it("sans réglage, présélectionne le modèle par défaut, qui s'applique sans rien enregistrer", async () => {
    simulerReglages([CLE_API], [
      ...CATALOGUE,
      { id: "claude-sonnet-5-5", nom: "Claude Sonnet 5.5" },
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const liste = await screen.findByRole("combobox", { name: "Modèle" });
    await waitFor(() => expect(inactif(liste)).toBe(false));
    expect(valeurAffichee(liste)).toBe("Claude Sonnet 5.5");
    expect(screen.queryByRole("button", { name: /du champ Modèle/ })).toBeNull();
    expect(rienAEnregistrer()).toBe(true);

    // Un autre modèle : le ↶ le dit par le nom de la liste.
    await choisir(liste, "Claude Opus 5");
    fireEvent.click(
      screen.getByRole("button", {
        name: "Rétablir la valeur par défaut (Claude Sonnet 5.5) du champ Modèle",
      }),
    );
    expect(valeurAffichee(liste)).toBe("Claude Sonnet 5.5");
    expect(rienAEnregistrer()).toBe(true);
  });
});

describe("modèle du fournisseur d'IA, saisi quand la liste est indisponible (ADM-04)", () => {
  it("ne demande pas la liste au fournisseur tant qu'aucune clé n'est enregistrée", async () => {
    const { simulation } = simulerReglages([], CATALOGUE);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByRole<HTMLInputElement>("textbox", { name: "Modèle" });
    // Sans réglage, le champ montre le modèle par défaut, celui qui s'applique.
    expect(champ.value).toBe("claude-sonnet-5-5");
    expect(rienAEnregistrer()).toBe(true);
    expect(simulation.appels.some((appel) => appel.url.endsWith("/parametres/ia/modeles"))).toBe(
      false,
    );
  });

  it("enregistre un identifiant de modèle", async () => {
    const { ecritures } = simulerReglages([MODELE]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByRole<HTMLInputElement>("textbox", { name: "Modèle" });
    expect(champ.value).toBe("claude-opus-5");
    fireEvent.change(champ, { target: { value: "claude-sonnet-5" } });
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "ia.modele", valeur: "claude-sonnet-5" });
  });

  it("dit qu'une valeur enregistrée inexploitable laisse le modèle par défaut", async () => {
    simulerReglages([{ ...MODELE, valeur: 42 }]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByRole<HTMLInputElement>("textbox", { name: "Modèle" });
    expect(champ.value).toBe("");
    expect(screen.getByText(/n'est pas un modèle/)).toBeDefined();
  });

  it("refuse un modèle qui n'est pas un identifiant, sans attendre le serveur", async () => {
    const { simulation } = simulerReglages([MODELE]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(await screen.findByRole("textbox", { name: "Modèle" }), {
      target: { value: "le dernier Claude" },
    });

    expect(screen.getByText(/sans espace/)).toBeDefined();
    expect(rienAEnregistrer()).toBe(true);
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });
});

describe("création d'une clé : les réglages à champ propre en sont exclus", () => {
  it("renvoie vers le champ dédié plutôt que de créer la clé en JSON brut", async () => {
    simulerReglages([MODELE]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.click(await boutonNouveauParametre());
    const modale = within(await screen.findByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Clé"), {
      target: { value: "pourcentage.frais_gestion_defaut" },
    });
    fireEvent.change(modale.getByLabelText("Valeur (JSON)"), { target: { value: "0.05" } });

    expect(modale.getByText(/son propre champ/)).toBeDefined();
    expect(inactif(modale.getByRole("button", { name: "Créer" }))).toBe(true);
  });
});

const EFFORT = {
  cle: "ia.effort",
  valeur: "low",
  updated_at: "2026-10-27T09:00:00Z",
};

describe("effort du fournisseur d'IA, choisi dans une liste fermée (ADM-04)", () => {
  it("montre l'effort enregistré et enregistre celui qui est choisi", async () => {
    const { ecritures } = simulerReglages([EFFORT]);
    rendrePage(<ParametresPage />, "/parametres");

    const liste = await screen.findByRole("combobox", { name: "Effort" });
    expect(valeurAffichee(liste)).toBe("Faible — le plus rapide");
    expect(await optionsDe(liste)).toEqual([
      "Faible — le plus rapide",
      "Moyen",
      "Élevé — le plus lent",
    ]);

    expect(rienAEnregistrer()).toBe(true);
    await choisir(liste, "Moyen");
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "ia.effort", valeur: "medium" });
  });

  it("sans réglage, présélectionne le défaut, qui s'applique sans rien enregistrer", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const liste = await screen.findByRole("combobox", { name: "Effort" });
    expect(valeurAffichee(liste)).toBe("Faible — le plus rapide");
    expect(rienAEnregistrer()).toBe(true);

    await choisir(liste, "Élevé — le plus lent");
    // Le ↶ dit le défaut par son libellé, sans sa précision.
    expect(
      screen.getByRole("button", { name: "Rétablir la valeur par défaut (Faible) du champ Effort" }),
    ).toBeDefined();
    fireEvent.click(boutonEnregistrer());
    await waitFor(() => expect(ecritures).toEqual([{ cle: "ia.effort", valeur: "high" }]));
  });

  it("dit qu'un effort enregistré hors de la liste est ignoré", async () => {
    simulerReglages([{ ...EFFORT, valeur: "max" }]);
    rendrePage(<ParametresPage />, "/parametres");

    expect(await screen.findByText(/n'est pas un effort admis/)).toBeDefined();
  });
});

describe("adresse de signature du président (SIG-02)", () => {
  it("sans réglage, rien à enregistrer ni à saisir ; activée, une adresse est exigée puis enregistrée", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const interrupteur = await screen.findByRole("switch", { name: /Adresse de signature fixe/ });
    expect(rienAEnregistrer()).toBe(true);
    // Désactivée : le champ de l'adresse n'est pas proposé.
    expect(screen.queryByLabelText("Adresse de signature")).toBeNull();

    fireEvent.click(interrupteur);
    expect(await screen.findByText(/Saisissez l.adresse à laquelle envoyer/)).toBeDefined();
    expect(rienAEnregistrer()).toBe(true);

    fireEvent.change(screen.getByLabelText("Adresse de signature"), {
      target: { value: " signature@etic-insa.com " },
    });
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({
      cle: "signature.adresse_president",
      valeur: { active: true, email: "signature@etic-insa.com" },
    });
  });

  it("désactivée, masque le champ et garde la dernière adresse valable", async () => {
    const { ecritures } = simulerReglages([
      {
        cle: "signature.adresse_president",
        valeur: { active: true, email: "signature@etic-insa.com" },
        updated_at: "2026-10-31T09:00:00Z",
      },
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const interrupteur = await screen.findByRole("switch", { name: /Adresse de signature fixe/ });
    expect(interrupteur.getAttribute("aria-checked")).toBe("true");
    const champ = screen.getByLabelText<HTMLInputElement>("Adresse de signature");
    expect(champ.value).toBe("signature@etic-insa.com");
    // Une saisie fautive, puis masquée en désactivant, ne bloque pas l'enregistrement.
    fireEvent.change(champ, { target: { value: "signature@" } });

    fireEvent.click(interrupteur);
    await waitFor(() => expect(screen.queryByLabelText("Adresse de signature")).toBeNull());
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.click(boutonEnregistrer());

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({
      cle: "signature.adresse_president",
      valeur: { active: false, email: "signature@etic-insa.com" },
    });
  });
});

describe("navigation retenue tant qu'un réglage n'est pas enregistré", () => {
  it("retient la navigation d'un réglage modifié, puis la relâche une fois enregistré", async () => {
    const { ecritures } = simulerReglages([]);
    const { router } = rendrePage(<ParametresPage />, "/parametres");

    const prix = await screen.findByRole<HTMLInputElement>("textbox", { name: "Prix du JEH" });
    fireEvent.change(prix, { target: { value: "412" } });
    await act(() => router.navigate("/ailleurs"));

    const dialogue = within(await screen.findByRole("alertdialog"));
    expect(dialogue.getByText(/ne sont pas enregistrés/)).toBeDefined();
    fireEvent.click(dialogue.getByRole("button", { name: "Rester sur la page" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(router.state.location.pathname).toBe("/parametres");
    expect(prix.value).toBe("412");

    // Fermer l'onglet ou recharger : le navigateur demande aussi.
    const fermeture = new Event("beforeunload", { cancelable: true });
    globalThis.dispatchEvent(fermeture);
    expect(fermeture.defaultPrevented).toBe(true);

    fireEvent.click(boutonEnregistrer());
    await waitFor(() => expect(ecritures).toHaveLength(1));
    // Enregistré : plus rien à perdre.
    await waitFor(() => {
      const apres = new Event("beforeunload", { cancelable: true });
      globalThis.dispatchEvent(apres);
      expect(apres.defaultPrevented).toBe(false);
    });
    await act(() => router.navigate("/ailleurs"));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(router.state.location.pathname).toBe("/ailleurs");
  });

  it("laisse partir quand l'administrateur le confirme, et retient une clé API saisie", async () => {
    simulerReglages([]);
    const { router } = rendrePage(<ParametresPage />, "/parametres");

    const cle = await screen.findByLabelText("Clé API");
    fireEvent.change(cle, { target: { value: "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789" } });
    await act(() => router.navigate("/ailleurs"));

    const dialogue = within(await screen.findByRole("alertdialog"));
    fireEvent.click(dialogue.getByRole("button", { name: /Quitter/ }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/ailleurs"));
  });

  it("rétablit d'un geste ce qui est enregistré", async () => {
    simulerReglages([FRAIS_GESTION]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByRole<HTMLInputElement>("textbox", { name: "Frais de gestion" });
    fireEvent.change(champ, { target: { value: "20" } });
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));

    expect(champ.value).toBe("15");
    expect(rienAEnregistrer()).toBe(true);
  });
});

/** Le ↶ général de la barre d'enregistrement, s'il est offert (masqué, il est caché). */
function retourGeneral() {
  return screen.queryByRole("button", { name: "Rétablir toutes les valeurs par défaut" });
}

describe("registre servi par le serveur", () => {
  it("garde modifiable, en JSON, une clé du registre que la page ne présente pas", async () => {
    const nouvelle = regle("essai.nouveau_reglage", 7, "Refusé.", { minimum: 1 });
    simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE,
      ["/api/v1/parametres/reglages", () => reponseJson([...REGLAGES, nouvelle])],
      [
        "/api/v1/parametres",
        () =>
          reponseJson([{ cle: nouvelle.cle, valeur: 9, updated_at: "2026-11-08T09:00:00Z" }]),
      ],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await champAvance(nouvelle.cle);
    expect((champ as HTMLInputElement).value).toBe("9");
  });

  it("reste utilisable quand le registre servi n'a pas une clé que la page présente", async () => {
    simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE,
      [
        "/api/v1/parametres/reglages",
        () => reponseJson(REGLAGES.filter((r) => r.cle !== "ia.effort")),
      ],
      ["/api/v1/parametres", () => reponseJson([])],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    expect(await screen.findByRole("textbox", { name: "Prix du JEH" })).toBeDefined();
    // Sans règle, pas de défaut : ni présélection ni ↶ pour l'effort.
    expect(screen.queryByRole("button", { name: /du champ Effort/ })).toBeNull();
  });
});

describe("retour aux valeurs enregistrées et aux valeurs par défaut", () => {
  const RETOUR_FRAIS = "Rétablir la valeur par défaut (15\xa0%) du champ Frais de gestion";

  it("le ↶ d'un champ est invisible au défaut, apparaît dès qu'on s'en écarte, et le rétablit", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByRole<HTMLInputElement>("textbox", { name: "Frais de gestion" });
    expect(screen.queryByRole("button", { name: RETOUR_FRAIS })).toBeNull();

    fireEvent.change(champ, { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: RETOUR_FRAIS }));

    expect(champ.value).toBe("15");
    await waitFor(() => expect(document.activeElement).toBe(champ));
    expect(screen.queryByRole("button", { name: RETOUR_FRAIS })).toBeNull();
    // Le défaut rétabli quand rien n'est réglé : rien à enregistrer.
    expect(rienAEnregistrer()).toBe(true);
    expect(ecritures).toHaveLength(0);
  });

  it("le ↶ reste à côté d'une valeur enregistrée qui s'écarte du défaut", async () => {
    simulerReglages([{ ...FRAIS_GESTION, valeur: 12 }]);
    rendrePage(<ParametresPage />, "/parametres");

    expect(await screen.findByRole("button", { name: RETOUR_FRAIS })).toBeDefined();
  });

  it("dit un défaut de 1 au singulier", async () => {
    simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(
      await screen.findByRole("textbox", { name: "Recette d'un livrable intermédiaire" }),
      { target: { value: "3" } },
    );
    expect(
      screen.getByRole("button", {
        name: "Rétablir la valeur par défaut (1\xa0semaine) du champ Recette d'un livrable intermédiaire",
      }),
    ).toBeDefined();
  });

  it("« Annuler » revient à la valeur enregistrée, pas au défaut", async () => {
    simulerReglages([{ ...FRAIS_GESTION, valeur: 12 }]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByRole<HTMLInputElement>("textbox", { name: "Frais de gestion" });
    fireEvent.change(champ, { target: { value: "20" } });
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));

    expect(champ.value).toBe("12");
  });

  it("le ↶ général remplit le formulaire des défauts, sans rien enregistrer avant « Enregistrer »", async () => {
    const { simulation, ecritures } = simulerReglages([
      { ...FRAIS_GESTION, valeur: 12 },
      { ...EFFORT, valeur: "high" },
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByRole<HTMLInputElement>("textbox", { name: "Frais de gestion" });
    // Offert au repos : ce qui est enregistré s'écarte des défauts.
    const general = retourGeneral();
    expect(general).not.toBeNull();
    fireEvent.click(general!);

    expect(champ.value).toBe("15");
    expect(valeurAffichee(screen.getByRole("combobox", { name: "Effort" }))).toBe(
      "Faible — le plus rapide",
    );
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
    await waitFor(() => expect(document.activeElement).toBe(boutonEnregistrer()));
    expect(retourGeneral()).toBeNull();

    fireEvent.click(boutonEnregistrer());
    await waitFor(() => expect(ecritures).toHaveLength(2));
    expect(ecritures).toEqual([
      { cle: "pourcentage.frais_gestion_defaut", valeur: 15 },
      { cle: "ia.effort", valeur: "low" },
    ]);
    // Le serveur a supprimé les deux clés : la page est au repos, au défaut, sans ↶ à offrir.
    await waitFor(() => expect(rienAEnregistrer()).toBe(true));
    expect(champ.value).toBe("15");
    expect(retourGeneral()).toBeNull();
  });

  it("le ↶ général n'est pas offert quand seule la saisie s'écarte des défauts", async () => {
    simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(await screen.findByRole("textbox", { name: "Frais de gestion" }), {
      target: { value: "12" },
    });
    // « Annuler » y revient déjà.
    expect(screen.getByRole("button", { name: "Annuler" })).toBeDefined();
    expect(retourGeneral()).toBeNull();
  });
});
