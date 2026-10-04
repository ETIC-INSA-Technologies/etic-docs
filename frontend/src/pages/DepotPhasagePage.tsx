import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { ApiError, CODE_RESEAU } from "../api/client";
import { Button } from "../components/Button";
import { Card, CardBody, CardHeader } from "../components/Card";
import { Field } from "../components/Field";
import { useDeposerAvecJeton } from "../hooks/usePhasage";
import { refusPhasageLocal } from "../lib/phasage";

/**
 * AUTH-09 — page de dépôt du phasage technique.
 *
 * ⚠️ SEULE PAGE DU FRONT SANS SESSION. Le lien signé, à usage unique et de
 * courte durée, porte à lui seul l'authentification : elle est montée HORS de
 * l'arbre protégé (voir `router.tsx`), sans `AuthProvider`, et n'appelle donc
 * jamais `GET /auth/me` — un 401 y ramènerait l'utilisateur vers le SSO, qu'il
 * n'a aucune raison de voir ici.
 *
 * Elle n'affiche RIEN de l'étude — ni son identifiant, ni son titre, ni son
 * numéro — et n'ouvre aucune navigation vers le reste de l'admin. Ce n'est pas
 * une omission d'interface : le backend ne lui sert rien d'autre que l'analyse
 * qu'elle vient d'ouvrir, et le titulaire du lien n'est pas forcément un
 * administrateur.
 *
 * Le jeton voyage dans le FRAGMENT de l'URL (`/phasage/depot#jeton=…`) : un
 * fragment n'est jamais envoyé au serveur, il n'entre donc dans aucun journal
 * d'accès. La page le lit une fois, puis le retire de l'adresse (remplacement
 * de l'entrée d'historique) : ni l'historique ni une copie de la barre
 * d'adresse ne le gardent.
 *
 * Le jeton est **consommé dès qu'il est présenté**. Un dépôt refusé ensuite ne
 * le rend pas : d'où la distinction, tenue partout dans cet écran, entre un
 * refus PRONONCÉ ICI (le lien reste utilisable) et un refus venu du serveur (le
 * lien est perdu, il faut en redemander un depuis la carte). C'est la principale
 * source de confusion possible de ce parcours.
 */
export function DepotPhasagePage() {
  const { hash, pathname, search } = useLocation();
  const navigate = useNavigate();
  // Lu au premier rendu seulement : une fois retiré de l'adresse, il vit ici.
  const [jeton] = useState(() => jetonDuFragment(hash));

  useEffect(() => {
    if (hash !== "") navigate({ pathname, search, hash: "" }, { replace: true });
  }, [hash, pathname, search, navigate]);

  return (
    <main className="mx-auto min-h-screen max-w-2xl px-4 py-10">
      <div className="mb-6 flex items-center gap-2">
        <span className="size-2.5 rounded-full bg-accent" aria-hidden="true" />
        <span className="text-sm font-semibold text-ink">ETIC Docs</span>
      </div>

      {jeton === "" ? <LienIncomplet /> : <Formulaire jeton={jeton} />}
    </main>
  );
}

/** Jeton porté par le fragment `#jeton=…`, ou chaîne vide. */
function jetonDuFragment(hash: string): string {
  return new URLSearchParams(hash.replace(/^#/, "")).get("jeton") ?? "";
}

/** Page atteinte sans jeton : aucune requête n'est tentée — il n'y a rien à
 *  présenter au serveur, et un appel à vide n'apprendrait rien à personne. */
function LienIncomplet() {
  return (
    <Card>
      <CardHeader titre="Lien de dépôt incomplet" />
      <CardBody>
        <p className="max-w-prose text-sm text-ink">
          Cette page s'ouvre depuis la carte ETIC Docs d'une transaction HubSpot, par un lien
          qui lui est propre. L'adresse utilisée ne porte pas ce lien : elle a sans doute été
          recopiée partiellement, ou enregistrée en favori.
        </p>
        <p className="mt-2 max-w-prose text-sm text-muted">
          Retournez sur la transaction dans HubSpot et rouvrez le dépôt depuis la carte.
        </p>
      </CardBody>
    </Card>
  );
}

function Formulaire({ jeton }: { jeton: string }) {
  const depot = useDeposerAvecJeton();
  const [fichier, setFichier] = useState<File | null>(null);
  // Refus prononcé AVANT l'envoi : le lien n'a pas été présenté, il sert encore.
  const [refusLocal, setRefusLocal] = useState<string | null>(null);

  if (depot.isSuccess) return <Depose nomFichier={depot.data.fichier} etat={depot.data.etat_libelle} />;

  async function envoyer() {
    if (!fichier) return;
    const refus = await refusPhasageLocal(fichier);
    setRefusLocal(refus);
    if (refus) return;
    const formulaire = new FormData();
    formulaire.append("jeton", jeton);
    formulaire.append("fichier", fichier);
    depot.mutate(formulaire);
  }

  return (
    <Card>
      <CardHeader
        titre="Dépôt du phasage technique"
        description="Le document est rangé dans le dossier de l'étude et analysé pour en extraire les phases, les livrables et la répartition des JEH."
      />
      <CardBody className="space-y-4">
        <Field
          libelle="Phasage technique"
          indice="Un fichier PDF, de 20 Mo au plus. Le contenu est stocké sur le Drive partagé, jamais en base."
        >
          {(id) => (
            <input
              id={id}
              type="file"
              // Confort seulement : le serveur refuse tout ce qui n'est pas un PDF.
              accept=".pdf,application/pdf"
              disabled={depot.isPending}
              className="w-full text-sm text-ink file:mr-3 file:rounded-md file:border file:border-line file:bg-canvas file:px-3 file:py-1.5 file:text-sm file:text-ink"
              onChange={(e) => {
                setFichier(e.target.files?.[0] ?? null);
                setRefusLocal(null);
              }}
            />
          )}
        </Field>

        {/* Le lien à usage unique est la seule chose que l'utilisateur risque de
            perdre : le dire AVANT le dépôt vaut mieux que de l'expliquer après. */}
        <p className="max-w-prose text-xs text-muted">
          Ce lien ne sert qu'une fois et reste valable quinze minutes. Une fois le dépôt
          envoyé, il ne pourra plus servir — même si le fichier est refusé.
        </p>

        {refusLocal && <RefusLocal message={refusLocal} />}
        {depot.error && <RefusServeur erreur={depot.error} />}

        <div>
          <Button
            variante="primaire"
            disabled={fichier === null}
            occupe={depot.isPending}
            onClick={() => void envoyer()}
          >
            Déposer et lancer l'analyse
          </Button>
        </div>
      </CardBody>
    </Card>
  );
}

/** Refus prononcé avant l'envoi : ce qu'il faut corriger, et le rappel que rien
 *  n'est perdu — le lien n'a pas été présenté au serveur. */
function RefusLocal({ message }: { message: string }) {
  return (
    <div role="alert" className="rounded-lg border border-warn/30 bg-warn/5 px-4 py-3">
      <p className="text-sm font-semibold text-warn">Fichier non conforme</p>
      <p className="mt-1 max-w-prose text-sm text-ink">{message}</p>
      <p className="mt-2 max-w-prose text-xs text-muted">
        Rien n'a été envoyé : ce lien est toujours valable, choisissez un autre fichier.
      </p>
    </div>
  );
}

/** Conduite à tenir pour chaque refus du serveur, branchée sur `details.raison`.
 *  Le message, lui, est celui que le serveur a rédigé : il n'est pas réécrit ici. */
const CONDUITES: Record<string, { titre: string; conduite: string }> = {
  jeton_depot_expire: {
    titre: "Lien expiré",
    conduite:
      "Un lien de dépôt reste valable quinze minutes. Retournez sur la transaction dans HubSpot et rouvrez le dépôt depuis la carte pour en obtenir un nouveau.",
  },
  jeton_depot_invalide: {
    titre: "Lien non valide",
    conduite:
      "Ce lien n'est pas reconnu : il a expiré depuis longtemps, ou il a été modifié en le recopiant. Rouvrez le dépôt depuis la carte de la transaction.",
  },
  jeton_depot_illisible: {
    titre: "Lien illisible",
    conduite:
      "L'adresse ne porte pas un lien de dépôt exploitable. Rouvrez le dépôt depuis la carte de la transaction.",
  },
  jeton_depot_deja_utilise: {
    titre: "Lien déjà utilisé",
    conduite:
      "Chaque lien ne sert qu'une fois, y compris lorsque le dépôt qui l'a consommé n'a pas abouti. Demandez-en un nouveau depuis la carte de la transaction.",
  },
  format_non_accepte: {
    titre: "Fichier refusé",
    conduite:
      "Choisissez le PDF du phasage technique, puis demandez un nouveau lien depuis la carte de la transaction.",
  },
  contenu_incoherent: {
    titre: "Fichier refusé",
    conduite:
      "Réexportez le document en PDF, puis demandez un nouveau lien depuis la carte de la transaction.",
  },
  fichier_trop_volumineux: {
    titre: "Fichier trop volumineux",
    conduite:
      "Allégez le document, puis demandez un nouveau lien depuis la carte de la transaction.",
  },
  analyse_deja_ouverte: {
    titre: "Une analyse est déjà en cours",
    conduite:
      "Suivez-la depuis la carte ETIC Docs de la transaction : c'est là que s'abandonne une analyse ouverte ou que se reprend une analyse de zéro avec un autre document.",
  },
  type_contrat_sans_phasage: {
    titre: "Étude sans phasage",
    conduite:
      "Cette étude n'attend pas de phasage technique. Vérifiez la transaction sur laquelle le lien a été ouvert.",
  },
  etude_incoherente: {
    titre: "Étude incohérente avec sa transaction",
    conduite:
      "Corrigez la transaction dans HubSpot — la carte ETIC Docs nomme l'écart —, puis demandez un nouveau lien pour redéposer le document.",
  },
};

const CONDUITE_SERVICE_EXTERNE = {
  titre: "Service externe indisponible",
  conduite:
    "Rien n'a été enregistré. Demandez un nouveau lien depuis la carte de la transaction et réessayez dans quelques instants.",
};

const CONDUITE_GENERIQUE = {
  titre: "Dépôt refusé",
  conduite: "Demandez un nouveau lien depuis la carte de la transaction pour réessayer.",
};

function conduite(erreur: unknown): { titre: string; conduite: string; consomme: boolean } {
  if (!(erreur instanceof ApiError)) {
    return { ...CONDUITE_GENERIQUE, consomme: true };
  }
  // Le serveur n'a peut-être jamais reçu la requête : affirmer que le lien est
  // perdu serait aussi trompeur que de le dire intact.
  if (erreur.code === CODE_RESEAU) {
    return {
      titre: "Serveur injoignable",
      conduite:
        "La connexion a échoué. Vérifiez votre réseau : si le dépôt a atteint le serveur, le lien a été consommé et il faut en demander un nouveau depuis la carte.",
      consomme: false,
    };
  }
  if (erreur.estServiceExterneIndisponible) {
    return { ...CONDUITE_SERVICE_EXTERNE, consomme: true };
  }
  const raison = erreur.details?.["raison"];
  const connue = typeof raison === "string" ? CONDUITES[raison] : undefined;
  return { ...(connue ?? CONDUITE_GENERIQUE), consomme: true };
}

/**
 * Refus venu du serveur. Trois choses, dans cet ordre : ce qui s'est passé (le
 * message du serveur, déjà rédigé), que le lien est perdu, et comment en
 * obtenir un autre.
 */
function RefusServeur({ erreur }: { erreur: unknown }) {
  const { titre, conduite: suite, consomme } = conduite(erreur);
  const message =
    erreur instanceof ApiError ? erreur.message : "Le dépôt n'a pas abouti.";

  return (
    <div role="alert" className="rounded-lg border border-danger/30 bg-danger/5 px-4 py-3">
      <p className="text-sm font-semibold text-danger">{titre}</p>
      <p className="mt-1 max-w-prose text-sm text-ink">{message}</p>
      {consomme && (
        <p className="mt-2 max-w-prose text-sm text-ink">
          Ce lien de dépôt a été consommé par cette tentative et ne peut plus servir.
        </p>
      )}
      <p className="mt-2 max-w-prose text-sm text-muted">{suite}</p>
    </div>
  );
}

/**
 * Dépôt accepté : le parcours se referme ici.
 *
 * L'analyse tourne en arrière-plan et son état vit sur la carte — cette page
 * n'interroge rien en boucle : elle ne sait plus rien de l'étude une fois le
 * jeton consommé, et son titulaire n'a aucune autre action à y faire.
 */
function Depose({ nomFichier, etat }: { nomFichier: string; etat: string }) {
  return (
    <Card>
      <CardHeader titre="Phasage déposé, analyse lancée" />
      <CardBody>
        <div role="status">
          <p className="max-w-prose text-sm text-ink">
            <span className="font-medium">{nomFichier}</span> a été déposé dans le dossier de
            l'étude. L'analyse a commencé : {etat.toLocaleLowerCase("fr-FR")}.
          </p>
          <p className="mt-2 max-w-prose text-sm text-ink">
            Elle aboutit en général en moins de deux minutes. Suivez-la, consultez l'aperçu et
            confirmez-le depuis la carte ETIC Docs de la transaction, dans HubSpot.
          </p>
        </div>
        <p className="mt-3 max-w-prose text-xs text-muted">
          Vous pouvez fermer cet onglet : le lien de dépôt a joué son rôle et ne sert plus.
        </p>
      </CardBody>
    </Card>
  );
}
