import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card, CardBody, CardHeader, Donnee } from "../components/Card";
import { EcartIncoherence } from "../components/EcartIncoherence";
import { ErrorState } from "../components/ErrorState";
import { GenerationEtude } from "../components/GenerationEtude";
import { PhasageEtude } from "../components/PhasageEtude";
import { EtatRequete } from "../components/EtatRequete";
import { Textarea } from "../components/Field";
import { Onglets } from "../components/Onglets";
import { PageHeader } from "../components/PageHeader";
import { CarteElements, CarteSynthese, TableauPhases } from "../components/ContenuEtude";
import { useBlocageNavigation } from "../hooks/useBlocageNavigation";
import {
  useEnregistrerEtudeJson,
  useEtude,
  useEtudeJson,
  useIntervenants,
  useResynchroniserEtude,
  useSimulerEtudeJson,
} from "../hooks/useEtudes";
import {
  depuis,
  formaterDate,
  formaterDateHeure,
  formaterEuros,
  formaterNombre,
  formaterPourcentage,
} from "../lib/format";
import { erreursChamps } from "../lib/erreurs";
import { libelleContact } from "../lib/intervenants";
import { numeroConventionCadre } from "../lib/etudes";
import { useIncoherences } from "../hooks/useIncoherences";
import type {
  EtudeJson,
  EtudeJsonPayload,
  IntervenantEtude,
  SimulationEtudeJson,
} from "../types/api";

/**
 * ADM-05 — Consultation et édition contrôlée du JSON d'étude.
 *
 * ⚠️ CETTE ROUTE EST LA CIBLE DU LIEN PROFOND DE LA CARTE HUBSPOT (HUB-05) :
 * `ADMIN_BASE_URL/etudes/{id}`. Son chemin est un CONTRAT partagé avec
 * `hubspot-card/` et le backend (`ADMIN_BASE_URL`) — ne pas le renommer sans
 * mettre à jour ARCHITECTURE.md §9 et la carte dans le même commit.
 *
 * Deux onglets : la lecture (chiffres clés, phases, synthèse, colonne de
 * synchronisation et de personnes) et l'éditeur JSON, tenu à l'écart de la
 * lecture pour ne pas l'allonger de vingt lignes de texte brut.
 */
export function EtudeDetailPage() {
  const { id = "" } = useParams();
  const etude = useEtude(id);
  const json = useEtudeJson(id);
  const resync = useResynchroniserEtude(id);

  return (
    <>
      <p className="mb-2 text-sm">
        <Link to="/etudes">← Toutes les études</Link>
      </p>
      <PageHeader
        titre={etude.data ? `Étude ${etude.data.numero}` : "Étude"}
        badge={etude.data && <Badge>{etude.data.type_contrat_libelle}</Badge>}
        description={
          etude.data ? (
            <>
              {etude.data.convention_cadre_id ? (
                <>
                  Rattachée à la{" "}
                  <Link to={`/etudes/${etude.data.convention_cadre_id}`}>
                    convention cadre {numeroConventionCadre(etude.data.numero)}
                  </Link>{" "}
                  ·{" "}
                </>
              ) : null}
              Transaction HubSpot <code>{etude.data.hubspot_deal_id}</code> · créée le{" "}
              {formaterDateHeure(etude.data.created_at)}
            </>
          ) : null
        }
        actions={
          // MET-09 — pas de blocage côté écran quand une incohérence est ouverte :
          // c'est justement la resynchronisation qui la lève une fois la
          // transaction corrigée dans HubSpot.
          <Button
            variante="primaire"
            taille="sm"
            occupe={resync.isPending}
            onClick={() => resync.mutate()}
          >
            Resynchroniser depuis HubSpot
          </Button>
        }
      />

      {etude.error && (
        <div className="mb-4">
          <ErrorState erreur={etude.error} onReessayer={() => void etude.refetch()} />
        </div>
      )}

      {/* Un renommage de la transaction revient en conflit explicite (le numéro
          n'est jamais réattribué automatiquement) et s'affiche tel quel. Le retour
          vit hors des onglets pour rester visible depuis l'un comme l'autre ; ce
          que la resynchronisation laisse intact est rappelé sous « Synchronisation ». */}
      {resync.error ? (
        <div className="mb-4">
          <ErrorState erreur={resync.error} compact />
        </div>
      ) : resync.isSuccess ? (
        <p className="mb-4 text-sm text-ok">
          Synchronisation effectuée : montants, dates et personnes sont à jour.
        </p>
      ) : null}

      <IncoherencesEtude id={id} />

      <EtatRequete
        chargement={json.isPending}
        erreur={json.error}
        vide={!json.data}
        onReessayer={() => void json.refetch()}
        titreVide="Aucun JSON d'étude"
        descriptionVide="Cette étude n'a pas encore de JSON de suivi. Une resynchronisation depuis HubSpot l'initialisera."
        lignesSquelette={5}
      >
        {json.data && (
          <Onglets
            libelle="Vues de l'étude"
            onglets={[
              { libelle: "Contenu de l'étude", contenu: <ContenuEtude json={json.data} /> },
              // ADM-06 — dépôt et suivi du phasage, les mêmes actions que la carte.
              // Monté même masqué : l'interrogation de l'état d'une analyse en
              // cours continue pendant qu'on lit le JSON de l'onglet voisin.
              { libelle: "Phasage technique", contenu: <PhasageEtude etudeId={id} /> },
              // ADM-06 — génération des documents d'étude et intervenants, export PDF.
              // Les intervenants proposés sont ceux du bloc Personnes du JSON : un
              // document intervenant ne peut désigner que ceux de CETTE étude (MET-16).
              {
                libelle: "Génération",
                contenu: (
                  <GenerationEtude
                    etudeId={id}
                    intervenants={json.data.payload.personnes?.intervenants ?? []}
                  />
                ),
              },
              // Monté même masqué : la retenue de navigation reste armée.
              {
                libelle: "JSON d'étude",
                contenu: (
                  <EditeurJson id={id} json={json.data} onRecharger={() => void json.refetch()} />
                ),
              },
            ]}
          />
        )}
      </EtatRequete>
    </>
  );
}

/* -- Incohérences avec la transaction (§5.1.1) ----------------------------- */

/**
 * Bandeau des incohérences OUVERTES de l'étude — y compris celles qu'une édition
 * confirmée vient de créer (§5.1.1). Aucune action ici : chacune se lève d'elle-même
 * quand sa cause disparaît, que la correction ait lieu dans HubSpot ou dans
 * l'éditeur de JSON.
 */
function IncoherencesEtude({ id }: { id: string }) {
  const incoherences = useIncoherences({ etude: Number(id), ouvertes_seulement: true });
  const ouvertes = incoherences.data?.items ?? [];
  if (ouvertes.length === 0) return null;

  return (
    <div role="alert" className="mb-4 rounded-lg border border-danger/30 bg-danger/5 px-4 py-3">
      <p className="text-sm font-semibold text-danger">
        Étude incohérente avec sa transaction HubSpot
      </p>
      <ul className="mt-2 space-y-3">
        {ouvertes.map((incoherence) => (
          <li key={incoherence.id}>
            <p className="text-sm font-medium text-ink">{incoherence.nature_libelle}</p>
            <EcartIncoherence comparaison={incoherence.comparaison} message={incoherence.message} />
          </li>
        ))}
      </ul>
    </div>
  );
}

/* -- Onglet « Contenu de l'étude » ---------------------------------------- */

function ContenuEtude({ json }: { json: EtudeJson }) {
  const { payload } = json;
  // Les intervenants sont nommés depuis HubSpot à l'affichage (MET-18) : rien n'est stocké.
  const connus = useIntervenants();
  const nomContact = (id: string) => libelleContact(id, connus.data?.items);
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_21rem]">
      <div className="min-w-0 space-y-4">
        <ChiffresCles payload={payload} />
        <TableauPhases payload={payload} nomContact={nomContact} avecTotal />
        <CarteSynthese payload={payload} />
        <CarteElements payload={payload} />
      </div>
      <div className="min-w-0 space-y-4">
        <Fraicheur json={json} />
        <Transaction payload={payload} />
        <Personnes payload={payload} nomContact={nomContact} />
      </div>
    </div>
  );
}

/**
 * Montant de la transaction (HubSpot) à côté du prix total (calculé depuis les
 * phases) : ce sont deux chiffres distincts, et un devis sans phases afficherait
 * 0 € seul — lu comme le montant de l'étude alors que HubSpot en porte un autre.
 */
function ChiffresCles({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <Card>
      <dl className="grid gap-4 px-4 py-4 sm:grid-cols-3 [&_dd]:text-xl [&_dd]:font-semibold">
        <Donnee libelle="Montant de la transaction">
          {formaterEuros(payload.transaction?.montant)}
        </Donnee>
        <Donnee libelle="Prix total des phases">
          {formaterEuros(payload.totaux?.prix_total)}
        </Donnee>
        <Donnee libelle="Nombre total de JEH">
          {formaterNombre(payload.totaux?.nb_jeh_total)}
        </Donnee>
      </dl>
    </Card>
  );
}

/* -- Colonne latérale ----------------------------------------------------- */

/** MET-08, ADM-05 — fraîcheur du JSON d'étude. La resynchronisation elle-même
 *  se déclenche depuis l'en-tête de page. */
function Fraicheur({ json }: { json: EtudeJson }) {
  // Bloc `phasage` : posé par l'application d'une analyse confirmée (PHA-06), nul
  // tant qu'aucune ne l'a été. Rien n'est affiché dans ce cas : une étude sans
  // phasage n'est pas une étude en défaut, c'est une étude qui n'en est pas là.
  // L'analyse EN COURS, elle, ne vit pas dans le JSON : son état se suit dans
  // l'onglet « Phasage technique », qui l'interroge tant qu'elle travaille.
  const phasage = json.payload.phasage;
  const phasageApplique = Boolean(phasage?.applique_le ?? phasage?.analyse_id);

  return (
    <Card>
      <CardHeader titre="Synchronisation" />
      {/* MET-08 — le verdict « périmée » est calculé par le serveur (seuil
          configurable) plutôt que redeviné ici. La provenance de la dernière
          synchronisation n'est pas affichée (ADM-05, interface sobre). */}
      <dl className="grid grid-cols-2 gap-4 px-4 py-4">
        <div className="col-span-2">
          <Donnee libelle="Dernière synchronisation" indice={depuis(json.fraicheur.sync_at)}>
            {formaterDateHeure(json.fraicheur.sync_at)}
          </Donnee>
        </div>
        <Donnee libelle="État">
          <Badge ton={json.fraicheur.perimee ? "warn" : "ok"}>
            {json.fraicheur.perimee ? "Périmée" : "À jour"}
          </Badge>
        </Donnee>
        {phasageApplique && (
          <Donnee libelle="Phasage appliqué" indice={phasage?.fichier ?? undefined}>
            {formaterDateHeure(phasage?.applique_le)}
          </Donnee>
        )}
      </dl>
    </Card>
  );
}

/**
 * Montants et dates recopiés de la transaction (§5.4.1). Frais de gestion et
 * éco-participation sont des MONTANTS, en euros (§15.8).
 */
function Transaction({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <Card>
      <CardHeader titre="Transaction" />
      <dl className="grid grid-cols-2 gap-4 px-4 py-4">
        <div className="col-span-2">
          {/* Ce que les phases doivent totaliser : le montant, lui, y ajoute les frais. */}
          <Donnee libelle="Total signé sans frais">
            {formaterEuros(payload.transaction?.total_signe_sans_frais)}
          </Donnee>
        </div>
        <Donnee libelle="Frais de gestion facturés">
          {formaterEuros(payload.transaction?.montant_frais_gestion)}
        </Donnee>
        <Donnee libelle="Éco-participation facturée">
          {formaterEuros(payload.transaction?.montant_eco_participation)}
        </Donnee>
        <Donnee libelle="Date de signature">{formaterDate(payload.dates?.signature)}</Donnee>
        <Donnee libelle="Date de fin d'étude">{formaterDate(payload.dates?.fin_etude)}</Donnee>
      </dl>
    </Card>
  );
}

/** MET-11, MET-18 — chaque personne porte son identifiant de contact HubSpot, et
 *  l'intervenant son taux de rétribution. Les intervenants sont nommés à l'affichage
 *  (`nomContact`) ; les clients, que `/etudes/intervenants` ne couvre pas, restent
 *  désignés par leur identifiant. */
function Personnes({
  payload,
  nomContact,
}: {
  payload: EtudeJsonPayload;
  nomContact: (hubspotContactId: string) => string;
}) {
  const intervenants = payload.personnes?.intervenants ?? [];
  const clients = payload.personnes?.clients ?? [];

  // JEH par intervenant : CALCULÉS (MET-06), toutes phases confondues. Vides tant
  // qu'aucune analyse de phasage n'a été appliquée — la ligne se réduit alors à
  // l'identifiant, comme avant le phasage.
  const jehParIntervenant = new Map(
    (payload.totaux?.jeh_par_intervenant ?? []).map((entree) => [
      entree.hubspot_contact_id,
      entree.nb_jeh,
    ]),
  );

  return (
    <Card>
      <CardHeader titre="Personnes" />
      <CardBody className="space-y-4">
        <div>
          <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">
            Intervenants
          </h3>
          {intervenants.length === 0 ? (
            <p className="text-sm text-muted">Aucun contact référencé.</p>
          ) : (
            <ul className="space-y-1.5">
              {intervenants.map((intervenant, index) => (
                <li key={intervenant.hubspot_contact_id || index} className="text-sm">
                  {nomContact(intervenant.hubspot_contact_id)}
                  <DetailIntervenant
                    intervenant={intervenant}
                    nbJeh={jehParIntervenant.get(intervenant.hubspot_contact_id)}
                  />
                </li>
              ))}
            </ul>
          )}
        </div>

        <div>
          <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">
            Clients
          </h3>
          {clients.length === 0 ? (
            <p className="text-sm text-muted">Aucun contact référencé.</p>
          ) : (
            <ul className="space-y-1">
              {clients.map((client, index) => (
                <li key={client.hubspot_contact_id || index} className="font-mono text-sm">
                  {client.hubspot_contact_id}
                </li>
              ))}
            </ul>
          )}
        </div>
      </CardBody>
    </Card>
  );
}

/**
 * Rétribution et JEH d'un intervenant, quand ils existent.
 *
 * Le taux de rétribution RESTE un pourcentage — c'est la part du prix du JEH qui
 * revient à l'intervenant (§5.4.1), et le contrat l'exprime en fraction (0,55 pour
 * 55 %) : le convertir en euros n'aurait aucun sens. Tant que la rétribution n'est
 * pas fixée et qu'aucun phasage n'est appliqué, rien ne s'affiche.
 */
function DetailIntervenant({
  intervenant,
  nbJeh,
}: {
  intervenant: IntervenantEtude;
  nbJeh: number | undefined;
}) {
  const details = [
    typeof intervenant.taux_retribution === "number"
      ? `${formaterPourcentage(intervenant.taux_retribution)} de rétribution`
      : null,
    typeof nbJeh === "number" ? `${formaterNombre(nbJeh)} JEH` : null,
  ].filter((detail): detail is string => detail !== null);

  if (details.length === 0) return null;
  return <span className="ml-2 text-xs text-muted">{details.join(" · ")}</span>;
}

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
    erreur instanceof ApiError &&
    erreur.code === "conflict" &&
    erreur.details?.["raison"] === "json_modifie_entre_temps"
  );
}

function EditeurJson({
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
      return cheminsDivergents(JSON.parse(texte), annonce.payload);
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
    <Card>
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
      <CardBody className="space-y-3">
        <Textarea
          value={texte}
          rows={22}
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
          <BarreConfirmation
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

/** Nom affichable d'une source dont le contrôle dépend. Une seule aujourd'hui ;
 *  un nom inconnu s'affiche tel quel plutôt que d'être tu. */
const NOMS_SOURCES: Record<string, string> = { hubspot: "HubSpot" };

/**
 * Barre de confirmation (MET-17) — élément léger, JAMAIS une fenêtre bloquante :
 * la saisie reste lisible et modifiable juste au-dessus de ce qu'on confirme.
 *
 * Elle dit trois choses distinctes, et la distinction est le cœur du sujet :
 *   • les incohérences que la modification créera — annoncées, jamais bloquantes :
 *     l'administrateur tranche, et une resynchronisation ultérieure les lèvera ;
 *   • l'absence d'écart, qui n'a de sens que si le contrôle a EU LIEU ;
 *   • l'impossibilité de contrôler, quand la source est injoignable : une liste
 *     d'incohérences vide ne veut alors rien dire, et le taire ferait confirmer
 *     sans filet quelqu'un qui croit avoir un filet.
 */
function BarreConfirmation({
  annonce,
  champsRecalcules,
  occupe,
  onConfirmer,
  onAbandonner,
}: {
  annonce: SimulationEtudeJson;
  champsRecalcules: string[];
  occupe: boolean;
  onConfirmer: () => void;
  onAbandonner: () => void;
}) {
  const incoherences = annonce.incoherences_prevues ?? [];
  const sourcesIndisponibles = annonce.sources_indisponibles ?? [];

  return (
    <div className="rounded-lg border border-accent/40 bg-accent/5 px-4 py-3">
      <p className="text-sm font-semibold text-ink">Avant d'enregistrer</p>

      <div role="status" className="mt-2 space-y-2">
        {sourcesIndisponibles.length > 0 ? (
          <div className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2">
            <p className="text-sm text-ink">
              Cohérence non vérifiée :{" "}
              {sourcesIndisponibles.map((source) => NOMS_SOURCES[source] ?? source).join(", ")} est
              injoignable.
            </p>
            <p className="mt-1 text-xs text-muted">
              Le contrôle n'a pas pu avoir lieu. L'enregistrement reste possible.
            </p>
          </div>
        ) : incoherences.length === 0 ? (
          <p className="text-sm text-ok">
            Cohérence vérifiée : cette modification ne crée aucune incohérence.
          </p>
        ) : (
          <div className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2">
            <p className="text-sm text-ink">
              {incoherences.length === 1
                ? "Cette modification créera une incohérence :"
                : `Cette modification créera ${incoherences.length} incohérences :`}
            </p>
            <ul className="mt-2 space-y-3">
              {/* Écart et consigne sont rédigés par le serveur, prêts à afficher : les
                  recopier ici ferait deux vérités pour une même incohérence. */}
              {incoherences.map((incoherence, index) => (
                <li key={`${incoherence.nature}-${index}`}>
                  <p className="text-sm font-medium text-ink">{incoherence.nature_libelle}</p>
                  <EcartIncoherence
                    comparaison={incoherence.comparaison}
                    message={incoherence.message}
                  />
                </li>
              ))}
            </ul>
            <p className="mt-1 text-xs text-muted">Vous pouvez enregistrer malgré tout.</p>
          </div>
        )}

        {champsRecalcules.length > 0 && (
          <div>
            <p className="text-sm text-ink">
              Ces champs seront recalculés ; le reste de la saisie sera enregistré tel quel :
            </p>
            <ul className="mt-1 space-y-0.5 font-mono text-xs text-ink">
              {champsRecalcules.map((chemin) => (
                <li key={chemin}>{chemin}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      <div className="mt-3 flex flex-wrap gap-2">
        <Button
          taille="sm"
          variante="primaire"
          // « Enregistrer » vient d'être neutralisé : sans ce déplacement, le
          // focus clavier retomberait sur la page, loin de l'action à faire.
          autoFocus
          occupe={occupe}
          onClick={onConfirmer}
        >
          Confirmer l'enregistrement
        </Button>
        <Button taille="sm" variante="secondaire" disabled={occupe} onClick={onAbandonner}>
          Revenir à la saisie
        </Button>
      </div>
    </div>
  );
}

/** Rendu explicite d'un refus de validation (MET-07) : le message générique ne
 *  suffit pas, l'utilisateur doit savoir QUEL champ est en cause. */
function RejetValidation({ erreur }: { erreur: unknown }) {
  const champs =
    erreur instanceof ApiError && erreur.code === "json_schema_invalid" ? erreursChamps(erreur) : [];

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
