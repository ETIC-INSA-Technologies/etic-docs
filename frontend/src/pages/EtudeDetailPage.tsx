import { useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card, CardBody, CardHeader, Donnee } from "../components/Card";
import { ErrorState } from "../components/ErrorState";
import { EtatRequete } from "../components/EtatRequete";
import { Textarea } from "../components/Field";
import { Onglets } from "../components/Onglets";
import { PageHeader } from "../components/PageHeader";
import { Table, Td, Th, Tr } from "../components/Table";
import { useBlocageNavigation } from "../hooks/useBlocageNavigation";
import { useEnregistrerEtudeJson, useEtude, useEtudeJson, useResynchroniserEtude } from "../hooks/useEtudes";
import {
  depuis,
  formaterDate,
  formaterDateHeure,
  formaterEuros,
  formaterNombre,
  formaterPourcentage,
} from "../lib/format";
import { erreursChamps } from "../lib/erreurs";
import { numeroConventionCadre } from "../lib/etudes";
import { useIncoherences } from "../hooks/useIncoherences";
import type { ElementEtude, EtudeJson, EtudeJsonPayload } from "../types/api";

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
          ) : (
            "JSON d'étude : source de vérité du suivi."
          )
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
              // Monté même masqué : la retenue de navigation reste armée.
              { libelle: "JSON d'étude", contenu: <EditeurJson id={id} json={json.data} /> },
            ]}
          />
        )}
      </EtatRequete>
    </>
  );
}

/* -- Incohérences avec la transaction (§5.1.1) ----------------------------- */

/**
 * Bandeau des incohérences OUVERTES de l'étude. Aucune action ici : la
 * correction se fait dans HubSpot, et l'incohérence se lève d'elle-même à la
 * resynchronisation suivante.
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
      <ul className="mt-1 space-y-1 text-sm text-ink">
        {ouvertes.map((incoherence) => (
          <li key={incoherence.id}>
            <span className="font-medium">
              {incoherence.nature_libelle} :
            </span>{" "}
            {incoherence.message}
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-muted">
        La resynchronisation reste bloquée tant que la transaction n'est pas corrigée dans HubSpot.
      </p>
    </div>
  );
}

/* -- Onglet « Contenu de l'étude » ---------------------------------------- */

function ContenuEtude({ json }: { json: EtudeJson }) {
  const { payload } = json;
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_21rem]">
      <div className="min-w-0 space-y-4">
        <ChiffresCles payload={payload} />
        <Phases payload={payload} />
        <Synthese payload={payload} />
        <LivrablesEtElements payload={payload} />
      </div>
      <div className="min-w-0 space-y-4">
        <Fraicheur json={json} />
        <Transaction payload={payload} />
        <Taux payload={payload} />
        <Personnes payload={payload} />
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
        <Donnee libelle="Montant de la transaction" indice="HubSpot — frais inclus">
          {formaterEuros(payload.transaction?.montant)}
        </Donnee>
        <Donnee libelle="Prix total des phases" indice="calculé — somme des prix de phases">
          {formaterEuros(payload.totaux?.prix_total)}
        </Donnee>
        <Donnee libelle="Nombre total de JEH" indice="calculé — somme des JEH des phases">
          {formaterNombre(payload.totaux?.nb_jeh_total)}
        </Donnee>
      </dl>
    </Card>
  );
}

/** Colonne chiffrée : alignée à droite sur toute sa hauteur (en-tête, lignes, total). */
const NUMERIQUE = "text-right tabular-nums whitespace-nowrap";

/**
 * MET-06 — les champs calculés (prix de phase, prix total, nombre total de
 * JEH) ne sont JAMAIS saisis : le backend les recalcule à chaque écriture et
 * ignore toute valeur fournie. L'admin les présente donc en LECTURE SEULE, en
 * le disant explicitement — sans quoi un utilisateur croirait les piloter.
 */
function Phases({ payload }: { payload: EtudeJsonPayload }) {
  const phases = payload.phases ?? [];
  return (
    <Card>
      <CardHeader
        titre="Phases"
        description="Le prix de phase et les totaux sont recalculés par le serveur à chaque écriture."
        actions={<Badge ton="neutre">Lecture seule</Badge>}
      />

      {phases.length === 0 ? (
        <p className="px-4 py-4 text-sm text-muted">Aucune phase renseignée.</p>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>#</Th>
              <Th>Titre</Th>
              <Th className={NUMERIQUE}>Nb JEH</Th>
              <Th className={NUMERIQUE}>Prix JEH</Th>
              <Th className={NUMERIQUE}>Prix de phase</Th>
              <Th>Période</Th>
            </tr>
          </thead>
          <tbody>
            {phases.map((phase, index) => (
              <Tr key={phase.numero ?? index}>
                <Td className="font-mono">{formaterNombre(phase.numero)}</Td>
                <Td className="font-medium text-ink">{phase.titre || "—"}</Td>
                <Td className={NUMERIQUE}>{formaterNombre(phase.nb_jeh)}</Td>
                <Td className={NUMERIQUE}>{formaterEuros(phase.prix_jeh)}</Td>
                <Td className={`bg-canvas/60 font-medium ${NUMERIQUE}`}>
                  {formaterEuros(phase.prix_phase)}
                </Td>
                <Td className="whitespace-nowrap text-muted">
                  {phase.date_debut || phase.date_fin
                    ? `${formaterDate(phase.date_debut)} → ${formaterDate(phase.date_fin)}`
                    : "—"}
                </Td>
              </Tr>
            ))}
          </tbody>
          {/* Dernière ligne de la carte : pas de filet sous le total. */}
          <tfoot className="font-semibold text-ink [&_td]:border-b-0">
            <tr>
              <Td />
              <Td>Total</Td>
              <Td className={NUMERIQUE}>{formaterNombre(payload.totaux?.nb_jeh_total)}</Td>
              <Td />
              <Td className={`bg-canvas/60 ${NUMERIQUE}`}>
                {formaterEuros(payload.totaux?.prix_total)}
              </Td>
              <Td />
            </tr>
          </tfoot>
        </Table>
      )}
    </Card>
  );
}

function Synthese({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <Card>
      <CardHeader titre="Synthèse" />
      <CardBody>
        <dl className="max-w-prose space-y-4 text-pretty">
          <Donnee libelle="Description">{payload.synthese?.description || "—"}</Donnee>
          <Donnee libelle="Objectifs de l'étude">{payload.synthese?.objectifs || "—"}</Donnee>
          <Donnee libelle="Limites de l'étude">{payload.synthese?.limites || "—"}</Donnee>
        </dl>
      </CardBody>
    </Card>
  );
}

function LivrablesEtElements({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <Card>
      <CardHeader titre="Livrables et éléments à fournir" />
      <CardBody className="grid gap-6 md:grid-cols-2">
        <ListeElements titre="Livrables" elements={payload.livrables} />
        <ListeElements titre="Éléments à fournir par le client" elements={payload.elements_client} />
      </CardBody>
    </Card>
  );
}

function ListeElements({
  titre,
  elements,
}: {
  titre: string;
  elements: ElementEtude[] | undefined;
}) {
  return (
    <div>
      <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">{titre}</h3>
      {!elements || elements.length === 0 ? (
        <p className="text-sm text-muted">Aucun élément renseigné.</p>
      ) : (
        <ul className="space-y-2">
          {elements.map((element, index) => (
            <li key={index} className="rounded-md border border-line px-3 py-2 text-sm">
              <p className="font-medium text-ink">{element.nom || `Élément ${index + 1}`}</p>
              {element.format && <p className="text-xs text-muted">Format : {element.format}</p>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/* -- Colonne latérale ----------------------------------------------------- */

/** MET-08, ADM-05 — fraîcheur du JSON d'étude. La resynchronisation elle-même
 *  se déclenche depuis l'en-tête de page. */
function Fraicheur({ json }: { json: EtudeJson }) {
  return (
    <Card>
      <CardHeader titre="Synchronisation" />
      {/* MET-08 — `sync_at` et `sync_source` vivent dans le bloc `fraicheur`
          du contrat, pas à la racine du JSON d'étude ; ce bloc porte en plus
          le verdict « périmée », simple affichage de la fraîcheur (MET-08),
          calculé par le serveur (seuil configurable) plutôt que redeviné ici. */}
      <dl className="grid grid-cols-2 gap-4 px-4 py-4">
        <div className="col-span-2">
          <Donnee libelle="Dernière synchronisation" indice={depuis(json.fraicheur.sync_at)}>
            {formaterDateHeure(json.fraicheur.sync_at)}
          </Donnee>
        </div>
        <Donnee libelle="Provenance">
          <Badge ton={json.fraicheur.sync_source === "hubspot" ? "accent" : "info"}>
            {json.fraicheur.sync_source_libelle}
          </Badge>
        </Donnee>
        <Donnee libelle="État">
          <Badge ton={json.fraicheur.perimee ? "warn" : "ok"}>
            {json.fraicheur.perimee ? "Périmée" : "À jour"}
          </Badge>
        </Donnee>
        <Donnee libelle="Version du schéma">{formaterNombre(json.schema_version)}</Donnee>
      </dl>
      <p className="border-t border-line px-4 py-3 text-xs text-muted">
        La resynchronisation met à jour l'identité de l'étude, les montants, les dates et les
        personnes. Phases, livrables, synthèse et taux saisis ici ne sont pas modifiés.
      </p>
    </Card>
  );
}

/** Montants et dates recopiés de la transaction : ils se corrigent dans HubSpot. */
function Transaction({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <Card>
      <CardHeader titre="Transaction" actions={<Badge ton="accent">HubSpot</Badge>} />
      <dl className="grid grid-cols-2 gap-4 px-4 py-4">
        <Donnee libelle="Frais de gestion facturés">
          {formaterEuros(payload.transaction?.montant_frais_gestion)}
        </Donnee>
        <Donnee libelle="Éco-participation facturée">
          {formaterEuros(payload.transaction?.montant_eco_participation)}
        </Donnee>
        <Donnee libelle="Date de signature">{formaterDate(payload.dates?.signature)}</Donnee>
        <Donnee libelle="Date de fin d'étude">{formaterDate(payload.dates?.fin_etude)}</Donnee>
      </dl>
      <p className="border-t border-line px-4 py-3 text-xs text-muted">
        Recopiés depuis la transaction à chaque synchronisation : ils se corrigent dans HubSpot.
      </p>
    </Card>
  );
}

function Taux({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <Card>
      <CardHeader titre="Taux" />
      <dl className="grid grid-cols-2 gap-4 px-4 py-4">
        <Donnee libelle="Frais de gestion">{formaterPourcentage(payload.taux?.frais_gestion)}</Donnee>
        <Donnee libelle="Éco-participation">
          {formaterPourcentage(payload.taux?.eco_participation)}
        </Donnee>
      </dl>
    </Card>
  );
}

/** MET-11 — chaque personne porte son identifiant de contact HubSpot. Le front
 *  n'affiche que cet identifiant : aucune donnée personnelle du CRM n'est
 *  répliquée côté ETIC Docs (NFR-05). */
function Personnes({ payload }: { payload: EtudeJsonPayload }) {
  const intervenants = payload.personnes?.intervenants ?? [];
  const clients = payload.personnes?.clients ?? [];

  return (
    <Card>
      <CardHeader
        titre="Personnes"
        description="Identifiants de contacts HubSpot uniquement : aucune donnée personnelle du CRM n'est recopiée dans ETIC Docs."
      />
      <CardBody className="space-y-4">
        {(
          [
            ["Intervenants", intervenants],
            ["Clients", clients],
          ] as const
        ).map(([titre, liste]) => (
          <div key={titre}>
            <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">
              {titre}
            </h3>
            {liste.length === 0 ? (
              <p className="text-sm text-muted">Aucun contact référencé.</p>
            ) : (
              <ul className="space-y-1">
                {liste.map((personne, index) => (
                  <li key={personne.hubspot_contact_id ?? index} className="font-mono text-sm">
                    {personne.hubspot_contact_id ?? "identifiant manquant"}
                  </li>
                ))}
              </ul>
            )}
          </div>
        ))}
      </CardBody>
    </Card>
  );
}

/* -- Édition contrôlée (ADM-05, MET-07) ----------------------------------- */

/* TODO(Lot 2 — MET-17, §5.4) : édition libre de TOUT bloc, y compris ceux de
   provenance HubSpot que le serveur réécrit encore, après une confirmation
   légère qui annonce les incohérences que la modification créerait. */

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

function EditeurJson({ id, json }: { id: string; json: EtudeJson }) {
  const enregistrement = useEnregistrerEtudeJson(id);

  const texteInitial = useMemo(() => JSON.stringify(json.payload, null, 2), [json.payload]);
  // `null` tant que rien n'est saisi : l'éditeur montre alors la version du serveur, et
  // suit d'elle-même une nouvelle version (recalcul MET-06, resynchronisation). Une
  // saisie en cours, elle, n'est jamais écrasée.
  const [saisie, setSaisie] = useState<string | null>(null);
  const texte = saisie ?? texteInitial;

  const modifie = texte !== texteInitial;
  useBlocageNavigation(
    modifie,
    "Le JSON d'étude a été modifié et n'est pas enregistré. Quitter cette page perdra la saisie.",
  );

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

  // Payload d'avant l'envoi : sans lui, impossible de distinguer ce que
  // l'utilisateur a saisi de ce que le serveur a réécrit tout seul.
  const avantEnvoi = useRef<unknown>(null);

  function enregistrer() {
    if (erreurLocale) return;
    avantEnvoi.current = json.payload;
    // Enregistrée, la saisie laisse la place à la version renvoyée par le serveur.
    enregistrement.mutate(JSON.parse(texte) as Record<string, unknown>, {
      onSuccess: () => setSaisie(null),
    });
  }

  /**
   * Champs que l'utilisateur a modifiés et que le serveur n'a PAS retenus :
   * bloc `etude` (MET-13), métadonnées de synchronisation (MET-08), version de
   * schéma et champs calculés (MET-06). Sans ce retour, l'enregistrement réussit
   * et la saisie disparaît sans un mot — l'édition passe pour cassée.
   *
   * Intersection de deux écarts, et pas seulement « envoyé ≠ renvoyé » :
   * `sync.updated_at` change à CHAQUE écriture, et le recalcul d'un `prix_phase`
   * consécutif à un `nb_jeh` saisi n'est pas une saisie refusée.
   */
  const champsReecrits = useMemo(() => {
    const envoye = enregistrement.variables;
    const renvoye = enregistrement.data?.payload;
    if (!enregistrement.isSuccess || !envoye || !renvoye || avantEnvoi.current === null) return [];
    const saisis = new Set(cheminsDivergents(avantEnvoi.current, envoye));
    return cheminsDivergents(envoye, renvoye).filter((chemin) => saisis.has(chemin));
  }, [enregistrement.isSuccess, enregistrement.variables, enregistrement.data]);

  return (
    <Card>
      <CardHeader
        titre="Édition contrôlée du JSON"
        description="La saisie est validée par le serveur. Les blocs « etude », « transaction » et « dates », les métadonnées de synchronisation, la version de schéma et les champs calculés sont réécrits par le serveur : les modifier ici n'a aucun effet."
        actions={
          <div className="flex gap-2">
            <Button
              taille="sm"
              variante="secondaire"
              disabled={!modifie || enregistrement.isPending}
              onClick={() => setSaisie(null)}
            >
              Annuler les modifications
            </Button>
            <Button
              taille="sm"
              variante="primaire"
              disabled={!modifie || erreurLocale !== null}
              occupe={enregistrement.isPending}
              onClick={enregistrer}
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
          onChange={(e) => setSaisie(e.target.value)}
        />

        {erreurLocale && (
          <p role="alert" className="text-sm text-danger">
            {erreurLocale}
          </p>
        )}

        {enregistrement.error && <RejetValidation erreur={enregistrement.error} />}

        {enregistrement.isSuccess && !modifie && champsReecrits.length === 0 && (
          <p className="text-sm text-ok">
            JSON enregistré, revalidé et recalculé par le serveur. L'action est journalisée.
          </p>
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
              Le bloc <code>etude</code> appartient à la transaction HubSpot : il se corrige
              dans HubSpot, puis en appliquant la correction proposée sur la carte HubSpot de
              la transaction — la resynchronisation, elle, refuse une étude qui ne correspond
              plus à la sienne. Les blocs <code>transaction</code> et <code>dates</code> se
              corrigent aussi dans HubSpot, puis se resynchronisent. Les métadonnées <code>sync</code> et <code>schema_version</code>{" "}
              sont posées à chaque écriture, et <code>prix_phase</code>, <code>prix_total</code>{" "}
              et <code>nb_jeh_total</code> sont recalculés depuis <code>nb_jeh</code> et{" "}
              <code>prix_jeh</code>.
            </p>
          </div>
        )}

        {modifie && !erreurLocale && (
          <p className="text-xs text-muted">
            Modifications non enregistrées. Quitter la page demandera confirmation.
          </p>
        )}
      </CardBody>
    </Card>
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
