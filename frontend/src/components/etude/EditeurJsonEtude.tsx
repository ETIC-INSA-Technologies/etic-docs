import { useMemo, useState } from "react";
import { ErreurApi } from "@etic-insa/auth";
import { useBlocageNavigation } from "../../hooks/useBlocageNavigation";
import { useEnregistrerEtudeJson, useSimulerEtudeJson } from "../../hooks/useEtudes";
import { erreursChamps } from "../../lib/erreurs";
import type { EtudeJson } from "../../types/api";
import { Button } from "../Button";
import { Card, CardBody, CardHeader } from "../Card";
import { ErrorState } from "../ErrorState";
import { Textarea } from "../Field";
import { BarreConfirmationJson } from "./BarreConfirmationJson";

/* -- Édition libre et confirmation (ADM-05, MET-07, MET-17) --------------- */

/**
 * Chemins des feuilles qui diffèrent entre deux valeurs JSON
 * (`etude.type_contrat`, `phases.0.titre`). Comparaison structurelle : une
 * égalité de référence court-circuite la descente, ce que le partage de
 * structure de react-query rend fréquent.
 */
function cheminsDivergents(a: unknown, b: unknown, prefixe = ""): string[] {
  if (Object.is(a, b)) return [];

  const estObjet = (valeur: unknown) => valeur !== null && typeof valeur === "object";
  if (!estObjet(a) || !estObjet(b) || Array.isArray(a) !== Array.isArray(b)) {
    // Feuille, ou changement de forme : on s'arrête là plutôt que d'énumérer
    // tout un sous-arbre remplacé. `?? null` : le serveur renvoie CHAQUE champ
    // optionnel à `null`, donc supprimer une ligne `"objectifs": null` n'est pas
    // une modification — sans cette normalisation, l'éditeur la signalerait comme
    // une saisie refusée.
    return JSON.stringify(a ?? null) === JSON.stringify(b ?? null)
      ? []
      : [prefixe || "(racine)"];
  }

  const objetA = a as Record<string, unknown>;
  const objetB = b as Record<string, unknown>;
  return [...new Set([...Object.keys(objetA), ...Object.keys(objetB)])].flatMap((cle) =>
    cheminsDivergents(objetA[cle], objetB[cle], prefixe ? `${prefixe}.${cle}` : cle),
  );
}

/** Le `409` du verrou optimiste : le JSON a été écrit depuis le début de la saisie. */
function estJsonModifieEntreTemps(erreur: unknown): boolean {
  return (
    erreur instanceof ErreurApi &&
    erreur.code === "conflict" &&
    erreur.details?.["raison"] === "json_modifie_entre_temps"
  );
}

/** Onglet « JSON d'étude » : édition libre, simulée puis confirmée (MET-17). */
export function EditeurJsonEtude({
  id,
  json,
  onRecharger,
}: {
  id: string;
  json: EtudeJson;
  onRecharger: () => void;
}) {
  const simulation = useSimulerEtudeJson(id);
  const enregistrement = useEnregistrerEtudeJson(id);

  const texteInitial = useMemo(() => JSON.stringify(json.payload, null, 2), [json.payload]);
  // `null` tant que rien n'est saisi : l'éditeur montre alors la version du serveur, et
  // suit d'elle-même une nouvelle version (recalcul MET-06, resynchronisation). Une
  // saisie en cours, elle, n'est jamais écrasée, et retient la version sur laquelle elle a
  // commencé : c'est le verrou optimiste renvoyé au serveur, tel quel (`updated_at_lu`).
  const [saisie, setSaisie] = useState<{ texte: string; versionLue: string } | null>(null);
  // Texte EXACTEMENT simulé. L'annonce est liée à lui et non à un drapeau : une
  // frappe de plus la périme d'elle-même, et l'on ne peut donc jamais confirmer
  // autre chose que ce qui vient d'être annoncé.
  const [texteSimule, setTexteSimule] = useState<string | null>(null);
  const texte = saisie?.texte ?? texteInitial;
  const versionLue = saisie?.versionLue ?? json.updated_at;

  const modifie = texte !== texteInitial;
  useBlocageNavigation(
    modifie,
    "Le JSON d'étude a été modifié et n'est pas enregistré. Quitter cette page perdra la saisie.",
  );

  // Le JSON a changé sous la saisie : vu ici (onglet voisin, resynchronisation) ou refusé
  // par le serveur. Pendant l'enregistrement, la version change justement par lui.
  const modifieEntreTemps =
    (saisie !== null && saisie.versionLue !== json.updated_at && !enregistrement.isPending) ||
    estJsonModifieEntreTemps(simulation.error) ||
    estJsonModifieEntreTemps(enregistrement.error);

  // Validation LOCALE : elle ne remplace pas la validation Pydantic versionnée
  // du serveur (MET-07, seule normative), elle évite juste d'envoyer un texte
  // qui n'est même pas du JSON.
  const erreurLocale = useMemo(() => {
    if (!modifie) return null;
    try {
      const analyse: unknown = JSON.parse(texte);
      if (typeof analyse !== "object" || analyse === null || Array.isArray(analyse)) {
        return "Le JSON d'étude doit être un objet ({ … }).";
      }
      return null;
    } catch (cause) {
      return `JSON invalide : ${cause instanceof Error ? cause.message : String(cause)}`;
    }
  }, [texte, modifie]);

  // Ce que le serveur a annoncé POUR CE TEXTE-LÀ, ou rien.
  const annonce = simulation.isSuccess && texteSimule === texte ? simulation.data : null;

  // Payload d'avant l'envoi : sans lui, impossible de distinguer ce que
  // l'utilisateur a saisi de ce que le serveur a réécrit tout seul.
  const [avantEnvoi, setAvantEnvoi] = useState<unknown>(null);

  function oublierAnnonce() {
    setTexteSimule(null);
    simulation.reset();
  }

  /** Abandonne la saisie et relit la version du serveur. */
  function recharger() {
    setSaisie(null);
    oublierAnnonce();
    enregistrement.reset();
    onRecharger();
  }

  /** Premier temps (MET-17) : le serveur valide, recalcule et contrôle — sans rien écrire. */
  function simuler() {
    if (erreurLocale) return;
    // Le refus d'une écriture précédente ne concerne plus ce texte : l'afficher
    // sous une confirmation fraîche ferait lire un refus pour l'annonce en cours.
    enregistrement.reset();
    setTexteSimule(texte);
    simulation.mutate({
      payload: JSON.parse(texte) as Record<string, unknown>,
      updated_at_lu: versionLue,
    });
  }

  /** Second temps : l'écriture, que le serveur refuse tant qu'elle n'est pas confirmée. */
  function confirmer() {
    if (erreurLocale) return;
    setAvantEnvoi(json.payload);
    // Enregistrée, la saisie laisse la place à la version renvoyée par le serveur.
    const edition = {
      payload: JSON.parse(texte) as Record<string, unknown>,
      updated_at_lu: versionLue,
    };
    enregistrement.mutate(edition, {
      onSuccess: () => {
        setSaisie(null);
        oublierAnnonce();
      },
    });
  }

  /**
   * Champs que l'écriture ne retiendra PAS tels quels, montrés avant de confirmer.
   *
   * Le payload simulé est exactement ce que l'écriture produira : le comparer à
   * la saisie donne, sans rien deviner, les champs recalculés (MET-06) et ceux
   * que le serveur détient (identité de l'étude, métadonnées). Contrairement au
   * retour d'après écriture, aucune intersection avec ce que l'utilisateur a
   * modifié : un `prix_phase` recalculé depuis un `nb_jeh` saisi est justement ce
   * qu'il faut annoncer.
   */
  const champsRecalcules = useMemo(() => {
    if (annonce === null) return [];
    try {
      // L'identifiant qu'ETIC Docs attribue à un livrable ajouté (MET-20) n'est pas un
      // recalcul à annoncer : il ne s'affiche jamais.
      return cheminsDivergents(JSON.parse(texte), annonce.payload).filter(
        (chemin) => !/^livrables\.\d+\.id$/.test(chemin),
      );
    } catch {
      return [];
    }
  }, [annonce, texte]);

  /**
   * Champs que l'utilisateur a modifiés et que le serveur n'a PAS retenus :
   * bloc `etude` (MET-13), métadonnées de synchronisation (MET-08), version de
   * schéma et champs calculés (MET-06). Sans ce retour, l'enregistrement réussit
   * et la saisie disparaît sans un mot — l'édition passe pour cassée.
   *
   * Intersection de deux écarts, et pas seulement « envoyé ≠ renvoyé » : le
   * recalcul d'un `prix_phase` consécutif à un `nb_jeh` saisi n'est pas une saisie
   * refusée.
   */
  const champsReecrits = useMemo(() => {
    const envoye = enregistrement.variables?.payload;
    const renvoye = enregistrement.data?.payload;
    if (!enregistrement.isSuccess || !envoye || !renvoye || avantEnvoi === null) return [];
    const saisis = new Set(cheminsDivergents(avantEnvoi, envoye));
    return cheminsDivergents(envoye, renvoye).filter((chemin) => saisis.has(chemin));
  }, [enregistrement.isSuccess, enregistrement.variables, enregistrement.data, avantEnvoi]);

  return (
    <Card className="flex flex-1 flex-col">
      <CardHeader
        titre="Édition du JSON"
        actions={
          <div className="flex gap-2">
            <Button
              taille="sm"
              variante="secondaire"
              disabled={!modifie || enregistrement.isPending}
              onClick={() => {
                setSaisie(null);
                oublierAnnonce();
                enregistrement.reset();
              }}
            >
              Annuler les modifications
            </Button>
            <Button
              taille="sm"
              variante="primaire"
              // Neutralisé tant qu'une annonce attend sa suite : l'action a
              // basculé dans la barre de confirmation, sous l'éditeur.
              disabled={
                !modifie || erreurLocale !== null || annonce !== null || modifieEntreTemps
              }
              occupe={simulation.isPending}
              onClick={simuler}
            >
              Enregistrer
            </Button>
          </div>
        }
      />
      <CardBody className="flex flex-1 flex-col space-y-3">
        <Textarea
          value={texte}
          // L'espace laissé par la page (`remplit` de l'onglet) et les messages sous l'éditeur ;
          // 20rem au moins, quitte à faire défiler la page quand le haut en prend trop.
          className="min-h-80 flex-1"
          spellCheck={false}
          aria-label="JSON d'étude"
          onChange={(e) => setSaisie({ texte: e.target.value, versionLue })}
        />

        {erreurLocale && (
          <p role="alert" className="text-sm text-danger">
            {erreurLocale}
          </p>
        )}

        {/* La saisie est refusée à la SIMULATION, donc avant toute confirmation :
            l'utilisateur ne confirme jamais une édition que le serveur rejettera. */}
        {modifieEntreTemps ? (
          <JsonModifieEntreTemps onRecharger={recharger} />
        ) : (
          simulation.error && <RejetValidation erreur={simulation.error} />
        )}

        {annonce && !modifieEntreTemps && (
          <BarreConfirmationJson
            annonce={annonce}
            champsRecalcules={champsRecalcules}
            occupe={enregistrement.isPending}
            onConfirmer={confirmer}
            onAbandonner={oublierAnnonce}
          />
        )}

        {enregistrement.error && !modifieEntreTemps && (
          <RejetValidation erreur={enregistrement.error} />
        )}

        {enregistrement.isSuccess && !modifie && champsReecrits.length === 0 && (
          <p className="text-sm text-ok">JSON enregistré.</p>
        )}

        {/* L'enregistrement a bien eu lieu — mais une partie de la saisie n'a pas
            été retenue, et c'est précisément ce que l'éditeur doit dire. */}
        {enregistrement.isSuccess && !modifie && champsReecrits.length > 0 && (
          <div role="status" className="rounded-md border border-warn/30 bg-warn/5 px-4 py-3">
            <p className="text-sm text-ink">
              JSON enregistré, mais la saisie de ces champs n'a pas été retenue telle quelle :
            </p>
            <ul className="mt-2 space-y-0.5 font-mono text-xs text-ink">
              {champsReecrits.map((chemin) => (
                <li key={chemin}>{chemin}</li>
              ))}
            </ul>
            <p className="mt-2 text-xs text-muted">
              Le bloc <code>etude</code> se corrige dans HubSpot ; les totaux et prix de phase se
              déduisent de <code>nb_jeh</code> et <code>prix_jeh</code>.
            </p>
          </div>
        )}

        {modifie && !erreurLocale && annonce === null && !modifieEntreTemps && (
          <p className="text-xs text-muted">
            Modifications non enregistrées. Quitter la page demandera confirmation.
          </p>
        )}
      </CardBody>
    </Card>
  );
}

/** Le JSON a été écrit depuis le début de la saisie : l'enregistrer effacerait cette écriture.
 *  La saisie reste visible au-dessus, pour en recopier ce qui doit l'être après rechargement. */
function JsonModifieEntreTemps({ onRecharger }: { onRecharger: () => void }) {
  return (
    <div role="alert" className="rounded-lg border border-warn/30 bg-warn/5 px-4 py-3">
      <p className="text-sm text-ink">
        Le JSON de cette étude a été modifié depuis le début de votre saisie.
      </p>
      <div className="mt-2">
        <Button taille="sm" variante="secondaire" onClick={onRecharger}>
          Recharger le JSON
        </Button>
      </div>
    </div>
  );
}

/** Rendu explicite d'un refus de validation (MET-07) : le message générique ne
 *  suffit pas, l'utilisateur doit savoir QUEL champ est en cause. */
function RejetValidation({ erreur }: { erreur: unknown }) {
  const champs =
    erreur instanceof ErreurApi && erreur.code === "json_schema_invalid" ? erreursChamps(erreur) : [];

  return (
    <div className="space-y-2">
      <ErrorState erreur={erreur} compact />
      {champs.length > 0 && (
        <ul className="rounded-md border border-danger/30 bg-danger/5 px-4 py-3 text-sm">
          {champs.map((champ, index) => (
            <li key={index} className="font-mono text-xs text-ink">
              {champ.chemin || "(racine)"} — {champ.msg ?? champ.type ?? "invalide"}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
