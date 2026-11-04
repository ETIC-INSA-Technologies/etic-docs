import { useRef, useState } from "react";
import { useIntervenants } from "../../hooks/useEtudes";
import {
  type ChoixAcompte,
  useEnregistrerSyntheseCc,
  useEnregistrerTypeClient,
} from "../../hooks/useGeneration";
import { useSaisieSignalee } from "../../hooks/useSaisies";
import type { AvenantDemande } from "../../lib/avenants";
import { formaterEuros } from "../../lib/format";
import type { RefusConfirmation } from "../../lib/generation";
import { libelleContact, nomsIndisponibles } from "../../lib/intervenants";
import { libelleOptionDemande } from "../../lib/livrables";
import { libelleRole } from "../../lib/libelles";
import type {
  ApercuGeneration,
  DemandeAcompte as Acompte,
  DemandeConfirmation as Confirmation,
  DemandeGeneration,
  DemandeIntervenant as Intervenant,
  DemandeLivrable as Livrable,
  DemandeSyntheseCc as SyntheseCcDemande,
  DemandeTypeClient as TypeClientDemande,
  Regeneration,
  TypeClient,
} from "../../types/api";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { ErrorState } from "../ErrorState";
import { Field, Input, Select, Textarea } from "../Field";
import { LienExterne } from "../LienExterne";
import { CorrectionGeneration } from "./CorrectionGeneration";

/** Réponse à une désignation : elle part avec la prochaine vérification. */
export type ReponseDemande = { hubspot_contact_id: string } | { livrable_id: string };

/**
 * Ce que la fenêtre de génération demande (§5.7), TEL QUE LE SERVEUR LE DÉCIDE : l'aperçu
 * sert une liste ordonnée de demandes, et l'écran rend chacune selon sa `sorte`, un
 * sous-composant par sorte. Il ne compare ni code, ni famille, ni cible : une sorte encore
 * inconnue n'est pas rendue.
 *
 * Répondre à une désignation relance la vérification : l'aperçu affiché porte toujours sur
 * la cible choisie.
 */
export function DemandesGeneration({
  apercu,
  demandes,
  regeneration,
  refus,
  occupe,
  onRepondre,
  onFaireAvenant,
  onApercu,
  onRevalider,
  enregistrementAcompte,
  erreurAcompte,
  onEnregistrerAcompte,
  accordRegeneration,
  onAccorderRegeneration,
}: {
  apercu: ApercuGeneration;
  demandes: readonly DemandeGeneration[];
  regeneration: Regeneration | null;
  /** Refus de confirmation de la génération : plus récent que l'aperçu, il fait foi. */
  refus: RefusConfirmation | null;
  occupe: boolean;
  onRepondre: (reponse: ReponseDemande) => void;
  onFaireAvenant: (demande: AvenantDemande) => void;
  /** L'aperçu recalculé par une fenêtre qui écrit le JSON (GEN-17), qui remplace l'actuel. */
  onApercu: (apercu: ApercuGeneration) => void;
  /** Relance la vérification : un refus de correction dit l'aperçu périmé (GEN-17). */
  onRevalider: () => void;
  /** Vrai pendant l'enregistrement de l'acompte (GEN-18). */
  enregistrementAcompte: boolean;
  /** Refus du dernier enregistrement de l'acompte. */
  erreurAcompte: unknown;
  /** Enregistre l'acompte : la réponse est l'aperçu recalculé, qui remplace celui-ci. */
  onEnregistrerAcompte: (choix: ChoixAcompte) => void;
  /** GEN-06 : la case « Régénérer quand même » est cochée sur l'aperçu affiché. */
  accordRegeneration: boolean;
  onAccorderRegeneration: (accorde: boolean) => void;
}) {
  if (demandes.length === 0) return null;
  // GEN-17 : les phases, les livrables et les éléments client se corrigent dans un seul
  // éditeur, rendu à la place de la première de ces demandes.
  const phases = demandes.find((demande) => demande.sorte === "phases") ?? null;
  const livrables = demandes.find((demande) => demande.sorte === "livrables") ?? null;
  const elements = demandes.find((demande) => demande.sorte === "elements_client") ?? null;
  return (
    <div className="space-y-4">
      {demandes.map((demande) => {
        switch (demande.sorte) {
          case "phases":
          case "livrables":
          case "elements_client":
            return demande === (phases ?? livrables ?? elements) ? (
              <CorrectionGeneration
                key="corrections"
                apercu={apercu}
                phases={phases?.sorte === "phases" ? phases : null}
                livrables={livrables?.sorte === "livrables" ? livrables : null}
                elementsClient={elements?.sorte === "elements_client" ? elements : null}
                occupe={occupe}
                onApercu={onApercu}
                onRevalider={onRevalider}
              />
            ) : null;
          case "intervenant":
            return (
              <DemandeIntervenant
                key={demande.sorte}
                demande={demande}
                occupe={occupe}
                onChoisir={(id) => onRepondre({ hubspot_contact_id: id })}
              />
            );
          case "livrable":
            return (
              <DemandeLivrable
                key={demande.sorte}
                demande={demande}
                occupe={occupe}
                onChoisir={(id) => onRepondre({ livrable_id: id })}
              />
            );
          case "type_client":
            return (
              <DemandeTypeClient
                key={`${demande.sorte}-${demande.type_client}-${demande.enregistre}`}
                apercu={apercu}
                demande={demande}
                occupe={occupe}
                onApercu={onApercu}
              />
            );
          case "synthese_cc":
            return (
              <DemandeSyntheseCc
                // Un nouvel aperçu (après « Enregistrer ») repart de ce que le serveur a retenu.
                key={`${demande.sorte}-${demande.description}-${demande.objectifs.join("\n")}`}
                apercu={apercu}
                demande={demande}
                occupe={occupe}
                onApercu={onApercu}
              />
            );
          case "acompte":
            return (
              <DemandeAcompte
                // Un nouvel aperçu (après « Enregistrer ») repart de ce que le serveur a retenu.
                key={`${demande.sorte}-${demande.actif}-${demande.pourcentage}-${demande.enregistre}`}
                demande={demande}
                occupe={occupe}
                enregistrement={enregistrementAcompte}
                erreur={erreurAcompte}
                onEnregistrer={onEnregistrerAcompte}
              />
            );
          case "confirmation":
            return regeneration ? (
              <DemandeConfirmation
                key={demande.sorte}
                demande={demande}
                regeneration={regeneration}
                refus={refus}
                occupe={occupe}
                accorde={accordRegeneration}
                onAccorder={onAccorderRegeneration}
                onFaireAvenant={onFaireAvenant}
              />
            ) : null;
          default:
            return null;
        }
      })}
    </div>
  );
}

/**
 * MET-16 — l'intervenant du document, parmi ceux de CETTE étude que le serveur propose.
 *
 * Les options sont des identifiants de contact, nommés depuis HubSpot au moment où ils
 * s'affichent (MET-18 : aucun nom n'est stocké ici). Fixé par le document d'origine — un RMAV
 * reprend l'intervenant de son RM —, il se lit sans se choisir.
 */
function DemandeIntervenant({
  demande,
  occupe,
  onChoisir,
}: {
  demande: Intervenant;
  occupe: boolean;
  onChoisir: (hubspotContactId: string) => void;
}) {
  const connus = useIntervenants();

  if (!demande.modifiable) {
    return demande.hubspot_contact_id ? (
      <p className="text-sm text-ink">
        <span className="text-muted">Intervenant : </span>
        {libelleContact(demande.hubspot_contact_id, connus.data?.items)}
      </p>
    ) : null;
  }

  function indice(): string | undefined {
    if (demande.options.length === 0) {
      return `Aucun intervenant n'est rattaché à cette étude. Associez le contact à la transaction dans HubSpot avec le libellé « ${libelleRole("intervenant")} », puis resynchronisez l'étude.`;
    }
    if (nomsIndisponibles(connus.data)) {
      return "HubSpot n'a pas répondu : les intervenants sont proposés sans leur nom.";
    }
    return undefined;
  }

  return (
    <Field libelle="Intervenant de l'étude" indice={indice()}>
      {(id) => (
        <Select
          id={id}
          value={demande.hubspot_contact_id ?? ""}
          disabled={occupe || demande.options.length === 0}
          onChange={(e) => {
            if (e.target.value !== "") onChoisir(e.target.value);
          }}
        >
          <option value="">Choisir un intervenant…</option>
          {demande.options.map((contact) => (
            <option key={contact} value={contact}>
              {libelleContact(contact, connus.data?.items)}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
}

/** MET-20 — le livrable du document, parmi ceux du JSON d'étude. */
function DemandeLivrable({
  demande,
  occupe,
  onChoisir,
}: {
  demande: Livrable;
  occupe: boolean;
  onChoisir: (livrableId: string) => void;
}) {
  return (
    <Field
      libelle="Livrable"
      indice={
        demande.options.length === 0
          ? "Aucun livrable n'est encore connu pour cette étude : appliquez l'analyse d'un document."
          : undefined
      }
    >
      {(id) => (
        <Select
          id={id}
          value={demande.livrable_id ?? ""}
          disabled={occupe || demande.options.length === 0}
          onChange={(e) => {
            if (e.target.value !== "") onChoisir(e.target.value);
          }}
        >
          <option value="">Choisir un livrable…</option>
          {demande.options.map((option) => (
            <option key={option.id} value={option.id}>
              {libelleOptionDemande(option)}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
}

const TYPES_CLIENT: readonly { valeur: TypeClient; libelle: string }[] = [
  { valeur: "particulier", libelle: "Particulier" },
  { valeur: "entreprise", libelle: "Entreprise" },
];

/**
 * GEN-14 — le client est-il un particulier ou une entreprise ? Pré-rempli par le serveur
 * (dernier choix, sinon d'après l'entreprise associée). Choisir l'autre l'enregistre aussitôt
 * et remplace l'aperçu par celui que le serveur recalcule : blocs gardés ou retirés, données
 * manquantes comprises.
 *
 * Le bouton coché est celui que le serveur a retenu ; le choix envoyé ne l'est que le temps de
 * l'enregistrement. Un refus le remet sur la valeur enregistrée, d'où l'on peut réessayer.
 */
function DemandeTypeClient({
  apercu,
  demande,
  occupe,
  onApercu,
}: {
  apercu: ApercuGeneration;
  demande: TypeClientDemande;
  occupe: boolean;
  onApercu: (apercu: ApercuGeneration) => void;
}) {
  const enregistrement = useEnregistrerTypeClient(String(apercu.etude_id));
  const choix =
    (enregistrement.isPending ? enregistrement.variables?.type_client : undefined) ??
    demande.type_client;

  function choisir(valeur: TypeClient) {
    enregistrement.mutate({ ...apercu.cible, type_client: valeur }, { onSuccess: onApercu });
  }

  return (
    <div className="space-y-2">
      <fieldset className="flex flex-wrap items-center gap-4 text-sm text-ink">
        <legend className="mb-1 text-sm font-medium">Client</legend>
        {TYPES_CLIENT.map(({ valeur, libelle }) => (
          <label key={valeur} className="flex items-center gap-2 select-none">
            <input
              type="radio"
              name="type_client"
              value={valeur}
              checked={choix === valeur}
              disabled={occupe || enregistrement.isPending}
              onChange={() => choisir(valeur)}
            />
            {libelle}
          </label>
        ))}
      </fieldset>
      {enregistrement.error ? <ErrorState erreur={enregistrement.error} compact /> : null}
    </div>
  );
}

/** Nombre d'objectifs que le serveur accepte pour une convention cadre. */
const OBJECTIFS_CC_MAXIMUM = 15;

/** Un objectif en cours de saisie : `id` garde la ligne stable quand une autre est retirée. */
interface ObjectifSaisi {
  id: number;
  texte: string;
}

/**
 * GEN-20 — la description et les objectifs d'une convention cadre, qui n'a pas de phasage. Un
 * champ par objectif, chacun une puce du document : « Ajouter un objectif » et « Retirer » en
 * règlent le nombre. « Enregistrer » l'écrit et remplace l'aperçu par celui que le serveur
 * recalcule. Les consignes viennent du serveur.
 */
function DemandeSyntheseCc({
  apercu,
  demande,
  occupe,
  onApercu,
}: {
  apercu: ApercuGeneration;
  demande: SyntheseCcDemande;
  occupe: boolean;
  onApercu: (apercu: ApercuGeneration) => void;
}) {
  const enregistrement = useEnregistrerSyntheseCc(String(apercu.etude_id));
  const [description, setDescription] = useState(demande.description ?? "");
  const [objectifs, setObjectifs] = useState<ObjectifSaisi[]>(() =>
    (demande.objectifs.length > 0 ? demande.objectifs : [""]).map((texte, id) => ({ id, texte })),
  );
  const prochainId = useRef(objectifs.length);
  const textes = objectifs.map((objectif) => objectif.texte.trim());
  const modifie =
    description.trim() !== (demande.description ?? "") ||
    textes.join("\n") !== demande.objectifs.join("\n");
  const valide = description.trim() !== "" && textes.every((texte) => texte !== "");
  const aJour = demande.enregistre && !modifie;
  useSaisieSignalee("synthese_cc", modifie);

  function modifier(id: number, texte: string) {
    setObjectifs((avant) => avant.map((o) => (o.id === id ? { ...o, texte } : o)));
  }

  return (
    <div className="space-y-3">
      <div>
        <p className="text-sm font-medium text-ink">Synthèse de la convention cadre</p>
        {demande.consignes.map((consigne) => (
          <p key={consigne} className="text-xs text-muted">
            {consigne}
          </p>
        ))}
      </div>
      <Field libelle="Description">
        {(id) => (
          <Textarea
            id={id}
            rows={3}
            required
            value={description}
            disabled={occupe}
            onChange={(e) => setDescription(e.target.value)}
          />
        )}
      </Field>
      <ol className="space-y-2">
        {objectifs.map((objectif, rang) => (
          <li key={objectif.id} className="flex items-end gap-2">
            <div className="min-w-0 flex-1">
              <Field libelle={`Objectif ${rang + 1}`}>
                {(id) => (
                  <Input
                    id={id}
                    required
                    value={objectif.texte}
                    disabled={occupe}
                    onChange={(e) => modifier(objectif.id, e.target.value)}
                  />
                )}
              </Field>
            </div>
            {objectifs.length > 1 && (
              <Button
                taille="sm"
                variante="secondaire"
                disabled={occupe}
                onClick={() => setObjectifs((avant) => avant.filter((o) => o.id !== objectif.id))}
              >
                Retirer
              </Button>
            )}
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap items-center gap-2">
        {objectifs.length < OBJECTIFS_CC_MAXIMUM && (
          <Button
            taille="sm"
            variante="secondaire"
            disabled={occupe}
            onClick={() => {
              const id = prochainId.current++;
              setObjectifs((avant) => [...avant, { id, texte: "" }]);
            }}
          >
            Ajouter un objectif
          </Button>
        )}
        <Button
          taille="sm"
          variante={aJour ? "secondaire" : "primaire"}
          disabled={occupe || !valide || aJour}
          occupe={enregistrement.isPending}
          onClick={() =>
            enregistrement.mutate(
              { ...apercu.cible, description: description.trim(), objectifs: textes },
              { onSuccess: onApercu },
            )
          }
        >
          Enregistrer
        </Button>
        {aJour && <Badge ton="ok">Enregistré</Badge>}
      </div>
      {enregistrement.error ? <ErrorState erreur={enregistrement.error} compact /> : null}
    </div>
  );
}

/** Plage d'un acompte, celle du serveur, actif ou non : de 1 % à 99 % inclus, au centième. */
const ACOMPTE_MINIMUM = 1;
const ACOMPTE_MAXIMUM = 99;
const ACOMPTE_PAS = 0.01;

/** Vrai pour un pourcentage d'acompte accepté par le serveur. */
function acompteValide(valeur: number): boolean {
  const centiemes = valeur / ACOMPTE_PAS;
  return (
    valeur >= ACOMPTE_MINIMUM &&
    valeur <= ACOMPTE_MAXIMUM &&
    Math.abs(centiemes - Math.round(centiemes)) < 1e-6
  );
}

/**
 * GEN-18 — l'acompte d'une PC, CE ou BC : activé ou non, et son pourcentage du montant total
 * HT, de 1 % à 99 %, au centième. « Enregistrer » l'écrit et remplace l'aperçu par celui que le serveur
 * recalcule : les montants affichés sont toujours les siens, jamais recalculés ici — d'où leur
 * absence tant qu'un changement n'est pas enregistré.
 */
function DemandeAcompte({
  demande,
  occupe,
  enregistrement,
  erreur,
  onEnregistrer,
}: {
  demande: Acompte;
  occupe: boolean;
  enregistrement: boolean;
  erreur: unknown;
  onEnregistrer: (choix: ChoixAcompte) => void;
}) {
  const [actif, setActif] = useState(demande.actif);
  const [pourcentage, setPourcentage] = useState(String(demande.pourcentage));
  const saisie = Number(pourcentage);
  const saisieValide = pourcentage.trim() !== "" && acompteValide(saisie);
  // Décoché, le champ est masqué mais le serveur garde le pourcentage pour le reproposer : une
  // saisie vide ou invalide n'écrase pas celui qu'il a enregistré.
  const valeur = saisieValide || actif ? saisie : demande.pourcentage;
  const valide = !actif || saisieValide;
  const modifie = actif !== demande.actif || valeur !== demande.pourcentage;
  const aJour = demande.enregistre && !modifie;
  const montants = demande.montants;
  useSaisieSignalee("acompte", modifie);

  return (
    <div className="space-y-3">
      <label className="flex items-center gap-2 text-sm text-ink select-none">
        <input
          type="checkbox"
          role="switch"
          checked={actif}
          disabled={occupe}
          onChange={(e) => setActif(e.target.checked)}
        />
        Acompte
      </label>
      {actif && (
        <div className="max-w-48">
          <Field
            libelle="Pourcentage du montant total HT"
            indice={valide ? undefined : "De 1 % à 99 %, au centième."}
          >
            {(id) => (
              <Input
                id={id}
                type="number"
                inputMode="decimal"
                min={ACOMPTE_MINIMUM}
                max={ACOMPTE_MAXIMUM}
                step={ACOMPTE_PAS}
                value={pourcentage}
                disabled={occupe}
                onChange={(e) => setPourcentage(e.target.value)}
              />
            )}
          </Field>
        </div>
      )}
      {montants && !modifie && (
        <p className="text-sm text-muted">
          {demande.actif &&
            `Acompte : ${formaterEuros(montants.acompte_ht)} HT (${formaterEuros(montants.acompte_ttc)} TTC) · `}
          Solde : {formaterEuros(montants.solde_ht)} HT ({formaterEuros(montants.solde_ttc)} TTC)
          sur {formaterEuros(montants.total_ht)} HT
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          taille="sm"
          variante={aJour ? "secondaire" : "primaire"}
          disabled={occupe || !valide || aJour}
          occupe={enregistrement}
          onClick={() => onEnregistrer({ actif, pourcentage: valeur })}
        >
          Enregistrer
        </Button>
        {aJour && <Badge ton="ok">Enregistré</Badge>}
      </div>
      {erreur ? <ErrorState erreur={erreur} compact /> : null}
    </div>
  );
}

/**
 * GEN-06 — un document de ce type a déjà été envoyé ou signé : il est CONSERVÉ, et la
 * confirmation commence par suggérer l'avenant plutôt que le doublon. La suggestion est un
 * bouton qui lance l'avenant sur le document conservé — la formuler sans l'outiller
 * reviendrait à demander à l'utilisateur de retrouver lui-même le bon type. Passer outre
 * demande deux gestes, comme dans la carte : cocher « Régénérer quand même », puis
 * « Générer le document ».
 */
function DemandeConfirmation({
  demande,
  regeneration,
  refus,
  occupe,
  accorde,
  onAccorder,
  onFaireAvenant,
}: {
  demande: Confirmation;
  regeneration: Regeneration;
  refus: RefusConfirmation | null;
  occupe: boolean;
  accorde: boolean;
  onAccorder: (accorde: boolean) => void;
  onFaireAvenant: (demande: AvenantDemande) => void;
}) {
  const avenant = refus?.avenant ?? demande.avenant;
  return (
    <div className="rounded-lg border border-warn/30 bg-warn/5 px-4 py-3">
      <p className="text-sm font-semibold text-warn">
        Un document de ce type a déjà été envoyé ou signé
      </p>
      <p className="mt-1 max-w-prose text-sm text-ink">{refus?.message ?? regeneration.message}</p>
      <DocumentConcerne regeneration={regeneration} />
      {avenant && (
        <div className="mt-3">
          <Button
            taille="sm"
            variante="secondaire"
            disabled={occupe}
            onClick={() =>
              onFaireAvenant({
                parent: { id: demande.document_id, nom_fichier: regeneration.document.nom_fichier },
                type: avenant,
              })
            }
          >
            Générer plutôt un {avenant.libelle.toLocaleLowerCase("fr-FR")} ({avenant.code_affiche})
          </Button>
        </div>
      )}
      <label className="mt-3 flex items-start gap-2 text-sm text-ink select-none">
        <input
          type="checkbox"
          className="mt-0.5"
          checked={accorde}
          disabled={occupe}
          onChange={(e) => onAccorder(e.target.checked)}
        />
        Régénérer quand même : le document existant est conservé, un nouveau document est créé.
      </label>
    </div>
  );
}

/** Le document déjà présent qu'une régénération remplacerait ou doublerait. */
export function DocumentConcerne({ regeneration }: { regeneration: Regeneration }) {
  return (
    <p className="mt-2 flex flex-wrap items-center gap-2 text-sm">
      <LienExterne href={regeneration.document.lien_drive}>
        {regeneration.document.nom_fichier}
      </LienExterne>
      <Badge ton="neutre">{regeneration.document.statut_libelle}</Badge>
    </p>
  );
}
