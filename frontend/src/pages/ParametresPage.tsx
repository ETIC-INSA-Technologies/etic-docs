import { useState } from "react";
import { ApiError } from "../api/client";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ErrorState } from "../components/ErrorState";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Input } from "../components/Field";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { Table, Td, Th, Tr } from "../components/Table";
import { useCreerParametre, useEnregistrerParametre, useParametres } from "../hooks/useParametres";
import { formaterDateHeure } from "../lib/format";
import { LONGUEUR_MAX_CLE_PARAMETRE, cleParametreValide, formeCanonique } from "../lib/parametres";
import type { Parametre } from "../types/api";

/**
 * ADM-04 — Paramètres applicatifs persistés, page volontairement extensible :
 * elle rend la table `parametres` telle qu'elle est, sans liste codée en dur,
 * et permet d'y créer une clé. Comme le reste de l'admin, elle est réservée à
 * `eticdocs.manage` par le routeur — il n'en existe aucune variante en lecture.
 */
export function ParametresPage() {
  const parametres = useParametres();
  const [creationOuverte, setCreationOuverte] = useState(false);

  return (
    <>
      <PageHeader
        titre="Paramètres"
        description="Valeurs de configuration modifiables par un administrateur. Une valeur enregistrée ici est relue au redémarrage de l'application."
        actions={
          // Dans l'en-tête et non dans le tableau : c'est quand la table est
          // vide que la création sert le plus.
          <Button variante="primaire" onClick={() => setCreationOuverte(true)}>
            Nouveau paramètre
          </Button>
        }
      />

      <Card>
        <EtatRequete
          chargement={parametres.isPending}
          erreur={parametres.error}
          vide={(parametres.data?.length ?? 0) === 0}
          onReessayer={() => void parametres.refetch()}
          titreVide="Aucun paramètre enregistré"
          // Seul énoncé exact : sans clé en base, chaque traitement applique la
          // valeur de repli écrite dans le code du backend (le statut à
          // l'import retombe par exemple sur le statut initial). Rien ne vient
          // du fichier .env.
          descriptionVide="Tant qu'une clé n'est pas enregistrée, l'application applique la valeur de repli prévue dans son code. Créez une clé pour la remplacer."
          lignesSquelette={4}
        >
          <Table>
            <thead>
              <tr>
                <Th>Clé</Th>
                <Th>Valeur (JSON)</Th>
                <Th>Modifié le</Th>
                <Th />
              </tr>
            </thead>
            <tbody>
              {(parametres.data ?? []).map((parametre) => (
                <LigneParametre key={parametre.cle} parametre={parametre} />
              ))}
            </tbody>
          </Table>
        </EtatRequete>
      </Card>

      {/* TODO(Lot 1 — §15.8) : valeurs par défaut des taux et lieu de configuration non tranchés. */}
      <p className="mt-4 text-xs text-muted">
        Les taux (frais de gestion, éco-participation) ne sont encore lus par aucun traitement : une
        clé créée à leur nom resterait sans effet.
      </p>

      <ModaleParametre
        ouvert={creationOuverte}
        clesExistantes={(parametres.data ?? []).map((parametre) => parametre.cle)}
        onFermer={() => setCreationOuverte(false)}
      />
    </>
  );
}

/** Analyse la saisie d'une valeur : le paramètre est un JSON typé (scalaire ou
 *  objet, DATABASE.md §4.8), on refuse localement ce qui n'est pas parsable
 *  plutôt que d'envoyer une chaîne au hasard que le backend rejetterait. */
function analyserValeur(texte: string): { valeur: unknown; erreur: string | null } {
  try {
    return { valeur: JSON.parse(texte), erreur: null };
  } catch {
    return {
      valeur: undefined,
      erreur: 'JSON invalide (exemples : 12, "texte", true, {"a":1}).',
    };
  }
}

function LigneParametre({ parametre }: { parametre: Parametre }) {
  const enregistrement = useEnregistrerParametre();

  const [texte, setTexte] = useState(() => JSON.stringify(parametre.valeur));
  const { valeur: valeurAnalysee, erreur: erreurLocale } = analyserValeur(texte);
  // Comparaison des VALEURS, pas du texte : `{ "a" : 1 }` enregistré revient
  // `{"a":1}`, et « Enregistrer » ne doit pas rester actif sur une valeur que
  // le serveur vient d'accepter.
  const modifie =
    erreurLocale !== null || formeCanonique(valeurAnalysee) !== formeCanonique(parametre.valeur);

  return (
    <>
      <Tr>
        <Td className="font-mono font-medium text-ink">{parametre.cle}</Td>
        <Td>
          <Input
            value={texte}
            spellCheck={false}
            aria-label={`Valeur de ${parametre.cle}`}
            onChange={(e) => setTexte(e.target.value)}
            className="font-mono"
          />
        </Td>
        <Td className="text-muted">{formaterDateHeure(parametre.updated_at)}</Td>
        <Td>
          <Button
            taille="sm"
            variante="primaire"
            disabled={!modifie || erreurLocale !== null}
            occupe={enregistrement.isPending}
            onClick={() => enregistrement.mutate({ cle: parametre.cle, valeur: valeurAnalysee })}
          >
            Enregistrer
          </Button>
        </Td>
      </Tr>
      {(erreurLocale || enregistrement.error) && (
        <tr>
          <Td className="bg-canvas" />
          <td className="border-b border-line px-4 py-2" colSpan={3}>
            {erreurLocale ? (
              <p role="alert" className="text-sm text-danger">
                {erreurLocale}
              </p>
            ) : (
              <ErreurEnregistrement erreur={enregistrement.error} />
            )}
          </td>
        </tr>
      )}
    </>
  );
}

/**
 * Création d'une clé, par `POST /api/v1/parametres` : le serveur refuse une clé
 * déjà présente (`409`) au lieu de l'écraser comme le ferait `PUT`. Le refus
 * local d'une clé déjà listée n'est qu'un confort ; celle qu'un autre
 * administrateur vient de créer n'est connue que du serveur, dont le refus
 * s'affiche dans la modale.
 */
function ModaleParametre({
  ouvert,
  clesExistantes,
  onFermer,
}: {
  ouvert: boolean;
  clesExistantes: string[];
  onFermer: () => void;
}) {
  const creation = useCreerParametre();
  const [cle, setCle] = useState("");
  const [texte, setTexte] = useState("");

  // Réinitialise la saisie à chaque ouverture : une modale rouverte ne doit
  // pas reproposer le contenu de la précédente.
  const [dejaOuverte, setDejaOuverte] = useState(false);
  if (ouvert !== dejaOuverte) {
    setDejaOuverte(ouvert);
    if (ouvert) {
      setCle("");
      setTexte("");
      creation.reset();
    }
  }

  const cleSaisie = cle.trim();
  let erreurCle: string | null = null;
  if (cleSaisie !== "" && !cleParametreValide(cleSaisie)) {
    erreurCle =
      "Clé invalide : minuscules, chiffres et « _ », segments séparés par des points, " +
      `${LONGUEUR_MAX_CLE_PARAMETRE} caractères au plus.`;
  } else if (clesExistantes.includes(cleSaisie)) {
    erreurCle = "Cette clé existe déjà : modifiez sa valeur dans la liste.";
  }
  const { valeur, erreur: erreurValeur } = analyserValeur(texte);
  const erreurValeurAffichee = texte.trim() === "" ? null : erreurValeur;
  const complet = cleSaisie !== "" && texte.trim() !== "" && !erreurCle && !erreurValeur;

  function creer() {
    creation.mutate({ cle: cleSaisie, valeur }, { onSuccess: onFermer });
  }

  return (
    <Modal
      ouvert={ouvert}
      titre="Nouveau paramètre"
      description="Une clé n'a d'effet que si un traitement de l'application la lit ; la valeur est ensuite modifiable dans la liste."
      onFermer={onFermer}
      actions={
        <>
          <Button variante="secondaire" onClick={onFermer}>
            Annuler
          </Button>
          <Button variante="primaire" disabled={!complet} occupe={creation.isPending} onClick={creer}>
            Créer
          </Button>
        </>
      }
    >
      <div className="grid gap-3">
        <Field
          libelle="Clé"
          indice="Minuscules, chiffres et « _ », segments séparés par des points : documents.statut_import_defaut."
        >
          {(id) => (
            <Input
              id={id}
              value={cle}
              maxLength={LONGUEUR_MAX_CLE_PARAMETRE}
              spellCheck={false}
              autoComplete="off"
              className="font-mono"
              onChange={(e) => setCle(e.target.value)}
            />
          )}
        </Field>
        {erreurCle && (
          <p role="alert" className="text-sm text-danger">
            {erreurCle}
          </p>
        )}

        <Field libelle="Valeur (JSON)" indice='Exemples : 12, "texte", true, {"a":1}.'>
          {(id) => (
            <Input
              id={id}
              value={texte}
              spellCheck={false}
              autoComplete="off"
              className="font-mono"
              onChange={(e) => setTexte(e.target.value)}
            />
          )}
        </Field>
        {erreurValeurAffichee && (
          <p role="alert" className="text-sm text-danger">
            {erreurValeurAffichee}
          </p>
        )}
      </div>

      {creation.error && (
        <div className="mt-3">
          <ErreurEnregistrement erreur={creation.error} />
        </div>
      )}
    </Modal>
  );
}

/** Refus qui appellent une correction de la saisie, pas une nouvelle tentative. */
const STATUTS_SAISIE_REFUSEE: readonly number[] = [400, 409, 422];

/**
 * Refus de saisie du serveur (`400` sur la clé, `409` clé déjà existante, `422`
 * sur la valeur) : le message du serveur dit quoi corriger, on le montre comme
 * un refus de saisie et non comme une panne. Les valeurs admises, quand le
 * serveur les donne, sont listées (`details.valeurs_admises`), tout comme les
 * motifs d'un refus de schéma (`details.errors[].msg`). Tout le reste passe
 * par l'état d'erreur commun.
 */
function ErreurEnregistrement({ erreur }: { erreur: unknown }) {
  if (!(erreur instanceof ApiError) || !STATUTS_SAISIE_REFUSEE.includes(erreur.status)) {
    return <ErrorState erreur={erreur} compact />;
  }
  const admises = valeursAdmises(erreur.details);
  const attendu = erreur.details?.["attendu"];
  const motifs = motifsValidation(erreur.details);
  return (
    <div role="alert" className="rounded-lg border border-danger/30 bg-danger/5 px-4 py-3">
      <p className="text-sm font-semibold text-danger">Saisie refusée</p>
      <p className="mt-1 max-w-prose text-sm text-ink">{erreur.message}</p>
      {motifs.length > 0 && (
        <ul className="mt-1 list-disc pl-5 text-sm text-ink">
          {motifs.map((motif) => (
            <li key={motif}>{motif}</li>
          ))}
        </ul>
      )}
      {admises.length > 0 ? (
        <p className="mt-1 text-sm text-ink">
          Valeurs admises :{" "}
          {admises.map((admise, index) => (
            <span key={admise}>
              {index > 0 && ", "}
              <code className="font-mono">{admise}</code>
            </span>
          ))}
        </p>
      ) : (
        typeof attendu === "string" && <p className="mt-1 text-sm text-ink">Attendu : {attendu}.</p>
      )}
    </div>
  );
}

/** Motifs d'un refus de validation du schéma (`details.errors[].msg`) : seul
 *  `msg` est montré, `loc` et `type` sont des internes du contrat. */
function motifsValidation(details: Record<string, unknown> | null): string[] {
  const erreurs = details?.["errors"];
  if (!Array.isArray(erreurs)) return [];
  const motifs = erreurs
    .map((erreur) => (erreur as { msg?: unknown } | null)?.msg)
    .filter((msg): msg is string => typeof msg === "string" && msg.trim() !== "");
  return [...new Set(motifs)];
}

function valeursAdmises(details: Record<string, unknown> | null): string[] {
  const liste = details?.["valeurs_admises"];
  if (!Array.isArray(liste)) return [];
  return liste
    .filter((element) => ["string", "number", "boolean"].includes(typeof element))
    .map((element) => JSON.stringify(element));
}
