/**
 * Page de dépôt du phasage — AUTH-09, PHA-01.
 *
 * Propriétés que cet écran doit tenir :
 *   • il ne connaît AUCUNE session : pas d'appel à `/auth/me`, pas de
 *     redirection vers le SSO quand le serveur répond 401, aucun lien vers
 *     l'admin — le jeton du lien fait toute l'authentification ;
 *   • il n'affiche RIEN de l'étude, parce que le serveur ne lui en dit rien ;
 *   • le jeton est consommé DÈS QU'IL EST PRÉSENTÉ : un refus du serveur le perd,
 *     et l'écran doit le dire, là où un refus prononcé avant l'envoi le préserve ;
 *   • un fichier manifestement non conforme n'est pas envoyé du tout : le lien
 *     vaut mieux que d'être dépensé pour un refus prévisible ;
 *   • un succès referme le parcours et renvoie vers la carte, sans interroger
 *     l'état de l'analyse en boucle.
 */
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DepotPhasagePage } from "./DepotPhasagePage";
import { ANALYSE, rendrePageNue, reponseErreur, reponseJson, simulerApi } from "../test/rendu";

// Forme d'un jeton émis : 43 caractères URL-safe (`_MOTIF_JETON` du backend). Une valeur d'une
// autre forme n'est pas lue, et la page ne tente aucun dépôt.
const JETON = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789-_AbCdE";
const CHEMIN = `/phasage/depot#jeton=${JETON}`;

function pdf(nom = "phasage.pdf") {
  return new File(["%PDF-1.7 contenu"], nom, { type: "application/pdf" });
}

/** Serveur simulé du dépôt. `me` à `null` : aucune session, comme en vrai. */
function simulerDepot(reponse: (init?: RequestInit) => Response) {
  const corps: FormData[] = [];
  const { appels } = simulerApi(null, [
    [
      "/api/v1/phasage/depot",
      (_url, init) => {
        corps.push(init?.body as FormData);
        return reponse(init);
      },
    ],
  ]);
  return { appels, corps };
}

function choisirFichier(fichier: File) {
  fireEvent.change(screen.getByLabelText(/Phasage technique/), { target: { files: [fichier] } });
}

function deposer() {
  fireEvent.click(screen.getByRole("button", { name: "Déposer et lancer l'analyse" }));
}

describe("page de dépôt du phasage", () => {
  it("ne consulte aucune session et n'ouvre aucune navigation vers l'admin", async () => {
    const { appels } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await screen.findByRole("button", { name: "Déposer et lancer l'analyse" });

    expect(appels.some((appel) => appel.url.includes("/auth/me"))).toBe(false);
    expect(document.querySelectorAll("a")).toHaveLength(0);
  });

  it("dépose le fichier avec le jeton et referme le parcours sur la carte", async () => {
    const { appels, corps } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    choisirFichier(pdf());
    deposer();

    await screen.findByText("Phasage déposé, analyse lancée");

    // Le multipart porte exactement ce que le contrat attend : le jeton et le fichier.
    expect(corps).toHaveLength(1);
    const envoye = corps[0] as FormData;
    expect(envoye.get("jeton")).toBe(JETON);
    expect((envoye.get("fichier") as File).name).toBe("phasage.pdf");
    // Sans contexte saisi, le champ facultatif ne part pas : le dépôt est celui d'avant.
    expect(envoye.has("contexte")).toBe(false);

    // Le nom du document déposé est rendu ; l'identifiant de l'étude, jamais.
    expect(screen.getByText("phasage-technique.pdf")).toBeTruthy();
    expect(screen.queryByText(/0421/)).toBeNull();
    expect(screen.getByText(/carte ETIC Docs de la transaction/)).toBeTruthy();

    // Aucune interrogation en boucle : cette page ne suit pas l'analyse.
    const apresDepot = appels.length;
    await new Promise((resoudre) => setTimeout(resoudre, 20));
    expect(appels.length).toBe(apresDepot);
  });

  it("envoie le contexte facultatif dans la même requête que le fichier", async () => {
    const { corps } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    choisirFichier(pdf());
    fireEvent.change(screen.getByLabelText("Contexte (facultatif)"), {
      target: { value: "  La phase 3 est offerte.  " },
    });
    // Le compteur suit la longueur que le champ borne, blancs compris.
    expect(screen.getByText("27 / 1000 caractères")).toBeTruthy();
    deposer();

    await screen.findByText("Phasage déposé, analyse lancée");
    expect(corps).toHaveLength(1);
    expect((corps[0] as FormData).get("contexte")).toBe("La phase 3 est offerte.");
  });

  it("dit qu'un contexte refusé laisse le lien valable", async () => {
    simulerDepot(() =>
      reponseErreur("validation_error", 422, {
        errors: [{ loc: ["body", "contexte"], type: "too_long", msg: "Trop long." }],
      }),
    );
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    choisirFichier(pdf());
    fireEvent.change(screen.getByLabelText("Contexte (facultatif)"), {
      target: { value: "Contexte." },
    });
    deposer();

    await screen.findByText("Contexte trop long");
    expect(screen.queryByText(/consommé par cette tentative/)).toBeNull();
    expect(screen.getByText(/ce lien est toujours valable/)).toBeTruthy();
  });

  it("n'envoie rien pour un fichier qui n'est pas un PDF, et garde le lien valable", async () => {
    const { corps } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    choisirFichier(new File(["texte"], "phasage.docx", { type: "application/msword" }));
    deposer();

    await screen.findByText("Fichier non conforme");
    expect(screen.getByText(/ce lien est toujours valable/)).toBeTruthy();
    expect(corps).toHaveLength(0);
  });

  it("n'envoie rien pour un fichier dont le contenu n'est pas un PDF", async () => {
    const { corps } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    choisirFichier(new File(["PK\u0003\u0004 archive"], "phasage.pdf", { type: "application/pdf" }));
    deposer();

    await screen.findByText("Fichier non conforme");
    expect(corps).toHaveLength(0);
  });

  it("dit qu'un lien expiré est perdu et où en redemander un", async () => {
    simulerDepot(() => reponseErreur("unauthenticated", 401, { raison: "jeton_depot_expire" }));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    choisirFichier(pdf());
    deposer();

    await screen.findByText("Lien expiré");
    expect(screen.getByText(/consommé par cette tentative/)).toBeTruthy();
    expect(screen.getByText(/rouvrez le dépôt depuis la carte/i)).toBeTruthy();
    // Un 401 ne renvoie PAS vers le SSO : il n'y a pas de session à rouvrir ici.
    expect(screen.queryByText(/connexion/i)).toBeNull();
  });

  it("nomme chaque refus du serveur par sa raison", async () => {
    const cas: [string, number, string][] = [
      ["jeton_depot_deja_utilise", 401, "Lien déjà utilisé"],
      ["jeton_depot_invalide", 401, "Lien non valide"],
      ["jeton_depot_illisible", 401, "Lien illisible"],
      ["format_non_accepte", 400, "Fichier refusé"],
      ["fichier_trop_volumineux", 400, "Fichier trop volumineux"],
      ["contenu_incoherent", 400, "Fichier refusé"],
      ["analyse_deja_ouverte", 409, "Une analyse est déjà en cours"],
      ["type_contrat_sans_phasage", 409, "Étude sans phasage"],
      ["etude_incoherente", 409, "Étude incohérente avec sa transaction"],
    ];

    for (const [raison, statut, titre] of cas) {
      const code = statut === 401 ? "unauthenticated" : statut === 409 ? "conflict" : "invalid_request";
      simulerDepot(() => reponseErreur(code, statut, { raison }));
      const { unmount } = rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

      choisirFichier(pdf());
      deposer();

      await screen.findByText(titre);
      unmount();
    }
  });

  it("distingue un service externe indisponible d'un refus du fichier", async () => {
    simulerDepot(() => reponseErreur("external_service_unavailable", 502, { service: "hubspot" }));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    choisirFichier(pdf());
    deposer();

    await screen.findByText("Service externe indisponible");
    expect(screen.getByText(/consommé par cette tentative/)).toBeTruthy();
  });

  it("n'affirme pas que le lien est perdu quand le serveur n'a pas répondu", async () => {
    simulerApi(null, [
      [
        "/api/v1/phasage/depot",
        () => {
          throw new Error("réseau coupé");
        },
      ],
    ]);
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    choisirFichier(pdf());
    deposer();

    await screen.findByText("Serveur injoignable");
    expect(screen.queryByText(/consommé par cette tentative/)).toBeNull();
  });

  it("retire le jeton de l'adresse dès qu'il est lu, et s'en sert encore au dépôt", async () => {
    const { corps } = simulerDepot(() => reponseJson(ANALYSE));
    const { router } = rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await screen.findByRole("button", { name: "Déposer et lancer l'analyse" });
    await waitFor(() => {
      expect(router.state.location.hash).toBe("");
    });
    // Remplacement, pas navigation : aucune entrée d'historique ne garde le jeton.
    expect(router.state.historyAction).toBe("REPLACE");

    choisirFichier(pdf());
    deposer();
    await screen.findByText("Phasage déposé, analyse lancée");
    expect((corps[0] as FormData).get("jeton")).toBe(JETON);
  });

  it.each([
    ["sa query string", `${CHEMIN}?userId=123&portalId=8632125&userEmail=a%40b.fr`],
    ["un `?` encodé", `${CHEMIN}%3FuserId%3D123%26portalId%3D8632125`],
    ["un fragment encodé en entier", `/phasage/depot#jeton%3D${JETON}%3FuserId%3D123`],
    ["un `&`", `${CHEMIN}&userId=123&portalId=8632125`],
    ["un chemin", `${CHEMIN}/userId/123`],
    ["un fragment mal encodé", `${CHEMIN}%E0%A4%A`],
  ])("lit le jeton en tête du fragment, quoi que HubSpot y accole : %s", async (_cas, chemin) => {
    const { corps } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, chemin, "/phasage/depot");

    choisirFichier(pdf());
    deposer();
    await screen.findByText("Phasage déposé, analyse lancée");
    expect((corps[0] as FormData).get("jeton")).toBe(JETON);
  });

  it.each([
    ["un jeton plus long que la forme émise", `${CHEMIN}x`],
    ["un jeton de la query string accolée au fragment", `/phasage/depot#jeton=?userId=1&jeton=${JETON}`],
    ["un jeton passé en query string : il ne voyage que dans le fragment", `/phasage/depot?jeton=${JETON}`],
  ])("ne lit pas %s, et ne consomme rien", async (_cas, chemin) => {
    const { appels } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, chemin, "/phasage/depot");

    await screen.findByText("Lien de dépôt incomplet");
    expect(appels).toHaveLength(0);
  });

  it("ne tente rien quand l'adresse ne porte pas de jeton", async () => {
    const { appels } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, "/phasage/depot", "/phasage/depot");

    await screen.findByText("Lien de dépôt incomplet");
    expect(screen.queryByRole("button", { name: /Déposer/ })).toBeNull();
    await waitFor(() => {
      expect(appels).toHaveLength(0);
    });
  });
});
