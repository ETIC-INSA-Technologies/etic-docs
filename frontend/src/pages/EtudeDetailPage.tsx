import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { PermissionGate } from "../auth/PermissionGate";
import { RequirePermission } from "../auth/RequirePermission";
import { PERMISSION_MANAGE, PERMISSION_READ } from "../auth/permissions";
import { useAuth } from "../auth/context";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card, CardBody, CardHeader, Donnee } from "../components/Card";
import { ErrorState } from "../components/ErrorState";
import { EtatRequete } from "../components/EtatRequete";
import { Textarea } from "../components/Field";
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
import { libelleNatureIncoherence, libelleSource, libelleTypeContrat } from "../lib/libelles";
import { useIncoherences } from "../hooks/useIncoherences";
import type { ElementEtude, EtudeJson, EtudeJsonPayload } from "../types/api";

/**
 * ADM-05 — Consultation et édition contrôlée du JSON d'étude.
 *
 * ⚠️ CETTE ROUTE EST LA CIBLE DU LIEN PROFOND DE LA CARTE HUBSPOT (HUB-05) :
 * `ADMIN_BASE_URL/etudes/{id}`. Son chemin est un CONTRAT partagé avec
 * `hubspot-card/` et le backend (`ADMIN_BASE_URL`) — ne pas le renommer sans
 * mettre à jour ARCHITECTURE.md §9 et la carte dans le même commit.
 */
export function EtudeDetailPage() {
  return (
    <RequirePermission anyOf={[PERMISSION_READ, PERMISSION_MANAGE]}>
      <VueEtude />
    </RequirePermission>
  );
}

function VueEtude() {
  const { id = "" } = useParams();
  const etude = useEtude(id);
  const json = useEtudeJson(id);

  return (
    <>
      <PageHeader
        titre={etude.data ? `Étude ${etude.data.numero}` : "Étude"}
        description={
          etude.data ? (
            <>
              {libelleTypeContrat(etude.data.type_contrat)}
              {etude.data.convention_cadre_id ? (
                <>
                  {" "}
                  de la{" "}
                  <Link to={`/etudes/${etude.data.convention_cadre_id}`}>
                    convention cadre {etude.data.numero.slice(0, 4)}
                  </Link>
                </>
              ) : null}{" "}
              · transaction HubSpot <code>{etude.data.hubspot_deal_id}</code> · créée le{" "}
              {formaterDateHeure(etude.data.created_at)}
            </>
          ) : (
            "JSON d'étude : source de vérité du suivi."
          )
        }
        actions={<Link to="/etudes">← Toutes les études</Link>}
      />

      {etude.error && (
        <div className="mb-4">
          <ErrorState erreur={etude.error} onReessayer={() => void etude.refetch()} />
        </div>
      )}

      <IncoherencesEtude id={id} />

      <div className="space-y-4">
        <Fraicheur id={id} json={json.data} />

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
            <>
              <SyntheseLecture payload={json.data.payload} />
              <ChampsCalcules payload={json.data.payload} />
              <Personnes payload={json.data.payload} />
              <EditeurJson id={id} json={json.data} />
            </>
          )}
        </EtatRequete>
      </div>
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
              {libelleNatureIncoherence(incoherence.nature)} :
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

/* -- Fraîcheur et resynchronisation (MET-08, MET-09) ---------------------- */

function Fraicheur({ id, json }: { id: string; json: EtudeJson | undefined }) {
  const resync = useResynchroniserEtude(id);

  return (
    <Card>
      <CardHeader
        titre="Fraîcheur de la synchronisation"
        description="Date et provenance de la dernière écriture du JSON d'étude."
        actions={
          <PermissionGate
            anyOf={[PERMISSION_MANAGE]}
            sinon={<span className="text-xs text-muted">Resynchronisation réservée à manage.</span>}
          >
            <Button
              variante="primaire"
              taille="sm"
              occupe={resync.isPending}
              onClick={() => resync.mutate()}
            >
              Resynchroniser depuis HubSpot
            </Button>
          </PermissionGate>
        }
      />
      <CardBody className="space-y-4">
        {/* MET-08 — `sync_at` et `sync_source` vivent dans le bloc `fraicheur`
            du contrat, pas à la racine du JSON d'étude ; ce bloc porte en plus
            le verdict de péremption MET-10, calculé par le serveur (seuil
            configurable) plutôt que redevine ici. */}
        <dl className="grid gap-4 sm:grid-cols-3">
          <Donnee
            libelle="Dernière synchronisation"
            indice={depuis(json?.fraicheur.sync_at)}
          >
            {formaterDateHeure(json?.fraicheur.sync_at)}
          </Donnee>
          <Donnee libelle="Provenance">
            {json ? (
              <Badge ton={json.fraicheur.sync_source === "hubspot" ? "accent" : "info"}>
                {libelleSource(json.fraicheur.sync_source)}
              </Badge>
            ) : (
              "—"
            )}
          </Donnee>
          <Donnee libelle="État" indice="seuil de péremption défini côté serveur">
            {json ? (
              <Badge ton={json.fraicheur.perimee ? "warn" : "ok"}>
                {json.fraicheur.perimee ? "Périmée" : "À jour"}
              </Badge>
            ) : (
              "—"
            )}
          </Donnee>
          <Donnee libelle="Version du schéma">
            {formaterNombre(json?.schema_version)}
          </Donnee>
        </dl>

        {/* La resynchronisation écrit ce que HubSpot détient — bloc Personnes et
            identité de l'étude — et laisse intacts phases, livrables et synthèse,
            qui sont saisis ici. Un renommage de la transaction revient en conflit
            explicite (le numéro n'est jamais réattribué automatiquement) et
            s'affiche tel quel. */}
        {resync.error ? (
          <ErrorState erreur={resync.error} compact />
        ) : resync.isSuccess ? (
          <p className="text-sm text-ok">
            Synchronisation effectuée : les personnes et la fraîcheur sont à jour. Les phases,
            livrables et textes saisis ici n'ont pas été modifiés.
          </p>
        ) : null}
      </CardBody>
    </Card>
  );
}

/* -- Vues en lecture seule ------------------------------------------------ */

function SyntheseLecture({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <Card>
      <CardHeader titre="Synthèse, dates et taux" description="Bloc synthèse du JSON d'étude." />
      <CardBody>
        <dl className="grid gap-4 sm:grid-cols-2">
          <Donnee libelle="Description">{payload.synthese?.description || "—"}</Donnee>
          <Donnee libelle="Objectifs de l'étude">{payload.synthese?.objectifs || "—"}</Donnee>
          <Donnee libelle="Limites de l'étude">{payload.synthese?.limites || "—"}</Donnee>
          <Donnee libelle="Date de signature">{formaterDate(payload.dates?.signature)}</Donnee>
          <Donnee libelle="Date de fin d'étude">{formaterDate(payload.dates?.fin_etude)}</Donnee>
          <Donnee libelle="Taux de frais de gestion">
            {formaterPourcentage(payload.taux?.frais_gestion)}
          </Donnee>
          <Donnee libelle="Taux d'éco-participation">
            {formaterPourcentage(payload.taux?.eco_participation)}
          </Donnee>
        </dl>

        <div className="mt-6 grid gap-6 md:grid-cols-2">
          <ListeElements titre="Livrables" elements={payload.livrables} />
          <ListeElements titre="Éléments à fournir par le client" elements={payload.elements_client} />
        </div>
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

/**
 * MET-06 — les champs calculés (prix de phase, prix total, nombre total de
 * JEH) ne sont JAMAIS saisis : le backend les recalcule à chaque écriture et
 * ignore toute valeur fournie. L'admin les présente donc en LECTURE SEULE, en
 * le disant explicitement — sans quoi un utilisateur croirait les piloter.
 */
function ChampsCalcules({ payload }: { payload: EtudeJsonPayload }) {
  const phases = payload.phases ?? [];
  return (
    <Card>
      <CardHeader
        titre="Phases et totaux"
        description="Les champs marqués « calculé » sont recalculés par le serveur à chaque écriture. Toute valeur saisie pour eux est ignorée."
        actions={<Badge ton="neutre">Lecture seule</Badge>}
      />
      <dl className="grid gap-4 px-4 py-4 sm:grid-cols-2">
        <Donnee libelle="Prix total" indice="calculé — somme des prix de phases">
          {formaterEuros(payload.totaux?.prix_total)}
        </Donnee>
        <Donnee libelle="Nombre total de JEH" indice="calculé — somme des JEH des phases">
          {formaterNombre(payload.totaux?.nb_jeh_total)}
        </Donnee>
      </dl>

      {phases.length === 0 ? (
        <p className="px-4 pb-4 text-sm text-muted">Aucune phase renseignée.</p>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>#</Th>
              <Th>Titre</Th>
              <Th>Nb JEH</Th>
              <Th>Prix JEH</Th>
              <Th>Prix de phase (calculé)</Th>
              <Th>Début</Th>
              <Th>Fin</Th>
            </tr>
          </thead>
          <tbody>
            {phases.map((phase, index) => (
              <Tr key={phase.numero ?? index}>
                <Td className="font-mono">{formaterNombre(phase.numero)}</Td>
                <Td className="font-medium text-ink">{phase.titre || "—"}</Td>
                <Td>{formaterNombre(phase.nb_jeh)}</Td>
                <Td>{formaterEuros(phase.prix_jeh)}</Td>
                <Td className="bg-canvas/60 font-medium">{formaterEuros(phase.prix_phase)}</Td>
                <Td className="text-muted">{formaterDate(phase.date_debut)}</Td>
                <Td className="text-muted">{formaterDate(phase.date_fin)}</Td>
              </Tr>
            ))}
          </tbody>
        </Table>
      )}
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
      <CardBody className="grid gap-6 md:grid-cols-2">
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

function EditeurJson({ id, json }: { id: string; json: EtudeJson }) {
  const { hasPermission } = useAuth();
  const peutEditer = hasPermission(PERMISSION_MANAGE);
  const enregistrement = useEnregistrerEtudeJson(id);

  const texteInitial = useMemo(() => JSON.stringify(json.payload, null, 2), [json.payload]);
  const [texte, setTexte] = useState(texteInitial);

  // Le serveur a renvoyé une nouvelle version (recalcul MET-06, resynchro) :
  // on réaligne l'éditeur, sinon l'utilisateur continuerait d'éditer une
  // version périmée sans le savoir.
  useEffect(() => setTexte(texteInitial), [texteInitial]);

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

  function enregistrer() {
    if (erreurLocale) return;
    enregistrement.mutate(JSON.parse(texte) as Record<string, unknown>);
  }

  return (
    <Card>
      <CardHeader
        titre="Édition contrôlée du JSON"
        description="La saisie est validée par le serveur ; les champs calculés qui lui sont envoyés sont ignorés puis recalculés."
        actions={
          peutEditer ? (
            <div className="flex gap-2">
              <Button
                taille="sm"
                variante="secondaire"
                disabled={!modifie || enregistrement.isPending}
                onClick={() => setTexte(texteInitial)}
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
          ) : (
            <Badge ton="neutre">Lecture seule — droit manage requis</Badge>
          )
        }
      />
      <CardBody className="space-y-3">
        <Textarea
          value={texte}
          rows={22}
          spellCheck={false}
          readOnly={!peutEditer}
          aria-label="JSON d'étude"
          onChange={(e) => setTexte(e.target.value)}
        />

        {erreurLocale && (
          <p role="alert" className="text-sm text-danger">
            {erreurLocale}
          </p>
        )}

        {enregistrement.error && <RejetValidation erreur={enregistrement.error} />}

        {enregistrement.isSuccess && !modifie && (
          <p className="text-sm text-ok">
            JSON enregistré, revalidé et recalculé par le serveur. L'action est journalisée.
          </p>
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
  const details =
    erreur instanceof ApiError && erreur.code === "json_schema_invalid" ? erreur.details : null;
  const entrees = Array.isArray(details?.["errors"]) ? (details["errors"] as unknown[]) : null;

  return (
    <div className="space-y-2">
      <ErrorState erreur={erreur} compact />
      {entrees && entrees.length > 0 && (
        <ul className="rounded-md border border-danger/30 bg-danger/5 px-4 py-3 text-sm">
          {entrees.map((entree, index) => {
            const detail = entree as { loc?: unknown[]; msg?: string; type?: string };
            return (
              <li key={index} className="font-mono text-xs text-ink">
                {(detail.loc ?? []).join(".") || "(racine)"} — {detail.msg ?? detail.type ?? "invalide"}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
