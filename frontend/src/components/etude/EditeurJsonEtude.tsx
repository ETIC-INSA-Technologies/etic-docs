import { useMemo, useState } from "react";
import { ErreurApi, erreursChamps } from "@etic-insa/auth";
import {
  Alert,
  AlertDescription,
  Button,
  ErrorBanner,
  SectionCard,
  Textarea,
  TooltipButton,
} from "@etic-insa/ui";
import { useEnregistrerEtudeJson, useSimulerEtudeJson } from "../../hooks/useEtudes";
import type { EtudeJson } from "../../types/api";
import { BarreConfirmationJson } from "./BarreConfirmationJson";
import { useSaisieFiche } from "./GardeFiche";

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

/** Blocs du JSON d'étude que chaque synchronisation réécrit depuis HubSpot. */
const BLOCS_HUBSPOT = ["transaction", "dates", "personnes", "lignes"];

/** Le `409` du verrou optimiste : le JSON a été écrit depuis le début de la saisie. */
function estJsonModifieEntreTemps(erreur: unknown): boolean {
  return (
    erreur instanceof ErreurApi &&
    erreur.code === "conflict" &&
    erreur.details?.["raison"] === "json_modifie_entre_temps"
  );
}

/** Onglet « JSON d'étude » : édition libre, vérifiée puis confirmée (MET-17). */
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
  // suit d'elle-même une nouvelle version (recalcul MET-06, synchronisation). Une saisie en
  // cours, elle, n'est jamais écrasée, et retient la version sur laquelle elle a commencé :
  // c'est le verrou optimiste renvoyé au serveur, tel quel (`updated_at_lu`).
  const [saisie, setSaisie] = useState<{ texte: string; versionLue: string } | null>(null);
  // Texte EXACTEMENT simulé. L'annonce est liée à lui et non à un drapeau : une frappe de
  // plus la périme d'elle-même, et l'on ne peut donc jamais confirmer autre chose que ce qui
  // vient d'être annoncé.
  const [texteSimule, setTexteSimule] = useState<string | null>(null);
  const texte = saisie?.texte ?? texteInitial;
  const versionLue = saisie?.versionLue ?? json.updated_at;

  const modifie = texte !== texteInitial;
  // Une saisie modifiée retient la fermeture de l'onglet du navigateur, et toute navigation
  // qui quitte la fiche (`GardeFiche`) ; changer d'onglet de la fiche la garde.
  useSaisieFiche("json", modifie);

  // Le JSON a changé sous la saisie : vu ici (onglet voisin, synchronisation) ou refusé par
  // le serveur. Pendant l'enregistrement, la version change justement par lui.
  const modifieEntreTemps =
    (saisie !== null && saisie.versionLue !== json.updated_at && !enregistrement.isPending) ||
    estJsonModifieEntreTemps(simulation.error) ||
    estJsonModifieEntreTemps(enregistrement.error);

  // Validation LOCALE : elle ne remplace pas la validation Pydantic versionnée du serveur
  // (MET-07, seule normative), elle évite juste d'envoyer un texte qui n'est même pas du JSON.
  const erreurLocale = useMemo(() => {
    if (!modifie) return null;
    try {
      const analyse: unknown = JSON.parse(texte);
      if (typeof analyse !== "object" || analyse === null || Array.isArray(analyse)) {
        return "Le JSON d'étude doit être un objet ({ … }).";
      }
      return null;
    } catch (cause) {
      return `JSON invalide\xa0: ${cause instanceof Error ? cause.message : String(cause)}`;
    }
  }, [texte, modifie]);

  // Ce que le serveur a annoncé POUR CE TEXTE-LÀ, ou rien.
  const annonce = simulation.isSuccess && texteSimule === texte ? simulation.data : null;

  // Payload d'avant l'envoi : sans lui, impossible de distinguer ce que l'utilisateur a saisi
  // de ce que le serveur a réécrit tout seul.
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
  function verifier() {
    if (erreurLocale) return;
    // Le refus d'une écriture précédente ne concerne plus ce texte : l'afficher sous une
    // confirmation fraîche ferait lire un refus pour l'annonce en cours.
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
   * Le payload simulé est exactement ce que l'écriture produira : le comparer à la saisie
   * donne, sans rien deviner, les champs recalculés (MET-06) et ceux que le serveur détient
   * (identité de l'étude, métadonnées). Un `prix_phase` recalculé depuis un `nb_jeh` saisi
   * est justement ce qu'il faut annoncer.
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

  /** Champs saisis sous un bloc qui ne reflète que HubSpot : réécrits à la synchronisation. */
  const champsHubspot = useMemo(() => {
    if (annonce === null) return [];
    try {
      return cheminsDivergents(json.payload, JSON.parse(texte)).filter((chemin) =>
        BLOCS_HUBSPOT.includes(chemin.split(".")[0] ?? ""),
      );
    } catch {
      return [];
    }
  }, [annonce, json.payload, texte]);

  /**
   * Champs que l'utilisateur a modifiés et que le serveur n'a PAS retenus : bloc `etude`
   * (MET-13), métadonnées de synchronisation (MET-08), version de schéma et champs calculés
   * (MET-06). Sans ce retour, l'enregistrement réussit et la saisie disparaît sans un mot.
   *
   * Intersection de deux écarts, et pas seulement « envoyé ≠ renvoyé » : le recalcul d'un
   * `prix_phase` consécutif à un `nb_jeh` saisi n'est pas une saisie refusée.
   */
  const champsReecrits = useMemo(() => {
    const envoye = enregistrement.variables?.payload;
    const renvoye = enregistrement.data?.payload;
    if (!enregistrement.isSuccess || !envoye || !renvoye || avantEnvoi === null) return [];
    const saisis = new Set(cheminsDivergents(avantEnvoi, envoye));
    return cheminsDivergents(envoye, renvoye).filter((chemin) => saisis.has(chemin));
  }, [enregistrement.isSuccess, enregistrement.variables, enregistrement.data, avantEnvoi]);

  // Ce qui retient « Vérifier les modifications », dit sur le bouton.
  const verrou = !modifie
    ? "Modifiez d'abord le JSON."
    : erreurLocale !== null
      ? "Le texte n'est pas un JSON valide."
      : modifieEntreTemps
        ? "Le JSON a changé entre-temps\xa0: rechargez-le."
        : annonce !== null
          ? "Confirmez ou annulez d'abord la vérification ci-dessous."
          : undefined;

  return (
    <SectionCard titre="JSON d'étude">
      <div className="flex flex-col gap-3">
        {/* Sans retour à la ligne : une valeur ne se coupe pas, la zone défile en largeur, et
            en hauteur au-delà de 70 % de l'écran (sa barre de défilement reste à portée). */}
        <Textarea
          value={texte}
          wrap="off"
          className="max-h-[70vh] min-h-96 overflow-auto font-mono text-xs whitespace-pre"
          spellCheck={false}
          aria-label="JSON d'étude"
          onChange={(e) => setSaisie({ texte: e.target.value, versionLue })}
        />

        {/* Hors de l'en-tête de `SectionCard`, qui ne replie pas ses actions à 390 px
            (défaut de la bibliothèque). */}
        <div className="flex flex-wrap justify-end gap-2">
          <Button
            variant="ghost"
            disabled={!modifie || enregistrement.isPending}
            onClick={() => {
              setSaisie(null);
              oublierAnnonce();
              enregistrement.reset();
            }}
          >
            Annuler les modifications
          </Button>
          <TooltipButton
            // Le premier temps ne fait que simuler : il ne s'appelle pas « Enregistrer ».
            // Une annonce affichée : l'action principale est dans la barre de confirmation.
            variant={annonce ? "outline" : "default"}
            disabled={verrou !== undefined}
            verrou={verrou}
            enCours={simulation.isPending}
            onClick={verifier}
          >
            Vérifier les modifications
          </TooltipButton>
        </div>

        {erreurLocale && (
          <p role="alert" className="text-sm text-destructive">
            {erreurLocale}
          </p>
        )}

        {/* La saisie est refusée à la VÉRIFICATION, donc avant toute confirmation :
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
            champsHubspot={champsHubspot}
            occupe={enregistrement.isPending}
            onConfirmer={confirmer}
            onAbandonner={oublierAnnonce}
          />
        )}

        {enregistrement.error && !modifieEntreTemps && (
          <RejetValidation erreur={enregistrement.error} />
        )}

        {enregistrement.isSuccess && !modifie && champsReecrits.length === 0 && (
          <Alert variant="success">
            <AlertDescription>JSON enregistré.</AlertDescription>
          </Alert>
        )}

        {/* L'enregistrement a bien eu lieu — mais une partie de la saisie n'a pas été
            retenue, et c'est précisément ce que l'éditeur doit dire. */}
        {enregistrement.isSuccess && !modifie && champsReecrits.length > 0 && (
          <Alert variant="warning" role="status">
            <AlertDescription>
              <p>
                JSON enregistré, mais la saisie de ces champs n'a pas été retenue telle quelle :
              </p>
              <ul className="mt-1 flex flex-col gap-0.5 font-mono text-xs text-foreground">
                {champsReecrits.map((chemin) => (
                  <li key={chemin}>{chemin}</li>
                ))}
              </ul>
              <p className="mt-1">
                Le bloc <code>etude</code> se corrige dans HubSpot ; les totaux et prix de phase
                se déduisent de <code>nb_jeh</code> et <code>prix_jeh</code>.
              </p>
            </AlertDescription>
          </Alert>
        )}

        {modifie && !erreurLocale && annonce === null && !modifieEntreTemps && (
          <p className="text-sm text-muted-foreground">
            Modifications non enregistrées. Quitter la fiche demandera confirmation.
          </p>
        )}
      </div>
    </SectionCard>
  );
}

/** Le JSON a été écrit depuis le début de la saisie : l'enregistrer effacerait cette écriture.
 *  La saisie reste visible au-dessus, pour en recopier ce qui doit l'être après rechargement. */
function JsonModifieEntreTemps({ onRecharger }: { onRecharger: () => void }) {
  return (
    <Alert variant="warning">
      <AlertDescription className="flex flex-col items-start gap-2">
        <p>Le JSON de cette étude a été modifié depuis le début de votre saisie.</p>
        <Button size="sm" variant="outline" onClick={onRecharger}>
          Recharger le JSON
        </Button>
      </AlertDescription>
    </Alert>
  );
}

/** Rendu explicite d'un refus de validation (MET-07) : le message générique ne suffit pas,
 *  l'utilisateur doit savoir QUEL champ est en cause. */
function RejetValidation({ erreur }: { erreur: unknown }) {
  const champs =
    erreur instanceof ErreurApi && erreur.code === "json_schema_invalid"
      ? erreursChamps(erreur)
      : [];

  return (
    <div className="flex flex-col gap-2">
      <ErrorBanner erreur={erreur} />
      {champs.length > 0 && (
        <ul className="rounded-lg border border-destructive/30 px-4 py-3">
          {champs.map((champ, index) => (
            <li key={index} className="font-mono text-xs">
              {champ.chemin || "(racine)"} - {champ.msg ?? champ.type ?? "invalide"}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
