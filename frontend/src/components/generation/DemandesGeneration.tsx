import { useState } from "react";
import {
  Alert,
  AlertDescription,
  AlertTitle,
  Button,
  Checkbox,
  ErrorBanner,
  ExternalLink,
  Field,
  FieldContent,
  FieldLabel,
  FieldLegend,
  FieldSet,
  FormField,
  Label,
  SelectField,
  StatusBadge,
  Switch,
  Textarea,
  UnitInput,
  formaterMontant,
  formaterPourcentage,
} from "@etic-insa/ui";
import { useIntervenants, useNomContact } from "../../hooks/useEtudes";
import {
  type ChoixAcompte,
  useEnregistrerRecettes,
  useEnregistrerSyntheseCc,
  useEnregistrerTypeClient,
} from "../../hooks/useGeneration";
import { useSaisieSignalee } from "../../hooks/useSaisies";
import type { AvenantDemande } from "../../lib/avenants";
import { objectifsSaisis } from "../../lib/conventionCadre";
import type { RefusConfirmation } from "../../lib/generation";
import { libelleContactInconnu, nomsIndisponibles } from "../../lib/intervenants";
import { libelleOptionDemande } from "../../lib/livrables";
import { libelleRole } from "../../lib/libelles";
import type {
  ApercuGeneration,
  DemandeAcompte as Acompte,
  DemandeConfirmation as Confirmation,
  DemandeGeneration,
  DemandeIntervenant as Intervenant,
  DemandeLivrable as Livrable,
  DemandeRecettes as RecettesDemande,
  DemandeSansPhoto as SansPhoto,
  DemandeSignataire as SignataireDemande,
  DemandeSyntheseCc as SyntheseCcDemande,
  DemandeTypeClient as TypeClientDemande,
  Regeneration,
  TypeClient,
} from "../../types/api";
import { ChampsObjectifs, ChoixTypeClient } from "../ChampsConventionCadre";
import { BadgeStatutDocument } from "../documents/BadgeStatutDocument";
import { CorrectionGeneration } from "./CorrectionGeneration";

/** Réponse à une désignation : elle part avec la prochaine vérification. */
export type ReponseDemande =
  | { hubspot_contact_id: string }
  | { livrable_id: string }
  | { signataire_contact_id: string };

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
  accordSansPhoto,
  onAccorderSansPhoto,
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
  /** GEN-19 : la case « Générer sans ces photos » est cochée sur l'aperçu affiché. */
  accordSansPhoto: boolean;
  onAccorderSansPhoto: (accorde: boolean) => void;
}) {
  if (demandes.length === 0) return null;
  // GEN-17 : les phases, les livrables et les éléments client se corrigent dans un seul
  // éditeur, rendu à la place de la première de ces demandes.
  const phases = demandes.find((demande) => demande.sorte === "phases") ?? null;
  const livrables = demandes.find((demande) => demande.sorte === "livrables") ?? null;
  const elements = demandes.find((demande) => demande.sorte === "elements_client") ?? null;
  return (
    <div className="flex flex-col gap-4">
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
          case "signataire":
            return (
              <DemandeSignataire
                key={demande.sorte}
                demande={demande}
                occupe={occupe}
                onChoisir={(id) => onRepondre({ signataire_contact_id: id })}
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
          case "recettes":
            return (
              <DemandeRecettes
                key={`${demande.sorte}-${demande.recettes}-${demande.enregistre}`}
                apercu={apercu}
                demande={demande}
                occupe={occupe}
                onApercu={onApercu}
              />
            );
          case "sans_photo":
            return (
              <DemandeSansPhoto
                key={demande.sorte}
                demande={demande}
                occupe={occupe}
                accorde={accordSansPhoto}
                onAccorder={onAccorderSansPhoto}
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
  const nomContact = useNomContact();

  if (!demande.modifiable) {
    return demande.hubspot_contact_id ? (
      <p className="text-sm">
        <span className="text-muted-foreground">Intervenant&nbsp;: </span>
        {nomContact(demande.hubspot_contact_id)}
      </p>
    ) : null;
  }

  const options = demande.options.map((contact) => ({
    valeur: contact,
    libelle: nomContact(contact),
  }));

  function indice(): string | undefined {
    if (demande.options.length === 0) {
      return `Aucun intervenant n'est rattaché à cette étude. Associez le contact à la transaction dans HubSpot avec le libellé « ${libelleRole("intervenant")} », puis resynchronisez l'étude.`;
    }
    if (nomsIndisponibles(connus.data)) {
      return "HubSpot n'a pas répondu\xa0: les intervenants sont proposés sans leur nom.";
    }
    return undefined;
  }

  return (
    <SelectField
      libelle="Intervenant de l'étude"
      description={indice()}
      className="max-w-md"
      options={options}
      valeur={demande.hubspot_contact_id || null}
      placeholder="Choisir un intervenant…"
      desactive={occupe || demande.options.length === 0}
      onValeurChange={onChoisir}
    />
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
    <SelectField
      libelle="Livrable"
      className="max-w-md"
      description={
        demande.options.length === 0
          ? "Aucun livrable n'est encore connu pour cette étude\xa0: appliquez l'analyse d'un document."
          : undefined
      }
      options={demande.options.map((option) => ({
        valeur: option.id,
        libelle: libelleOptionDemande(option),
      }))}
      valeur={demande.livrable_id || null}
      placeholder="Choisir un livrable…"
      desactive={occupe || demande.options.length === 0}
      onValeurChange={onChoisir}
    />
  );
}

/** Plusieurs contacts portent le libellé « Signataire » : lequel signe, sans présélection. */
function DemandeSignataire({
  demande,
  occupe,
  onChoisir,
}: {
  demande: SignataireDemande;
  occupe: boolean;
  onChoisir: (hubspotContactId: string) => void;
}) {
  return (
    <SelectField
      libelle="Signataire"
      className="max-w-md"
      options={demande.options.map((option) => {
        const nom = option.nom_complet ?? libelleContactInconnu(option.hubspot_contact_id);
        return {
          valeur: option.hubspot_contact_id,
          libelle: option.email ? `${nom} (${option.email})` : nom,
        };
      })}
      valeur={demande.signataire_contact_id || null}
      placeholder="Choisir le signataire…"
      desactive={occupe}
      onValeurChange={onChoisir}
    />
  );
}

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
    <div className="flex flex-col gap-2">
      <ChoixTypeClient
        valeur={choix}
        onChange={(valeur) => valeur && choisir(valeur)}
        desactive={occupe || enregistrement.isPending}
      />
      {enregistrement.error ? <ErrorBanner erreur={enregistrement.error} /> : null}
    </div>
  );
}

/**
 * GEN-13 — l'échéancier dessine-t-il les lignes de recette ? Pré-rempli par le serveur
 * (dernier choix de l'étude, sinon avec). Basculer l'enregistre aussitôt et remplace l'aperçu
 * par celui que le serveur recalcule. L'interrupteur suit le choix envoyé le temps de
 * l'enregistrement ; un refus le remet sur la valeur enregistrée.
 */
function DemandeRecettes({
  apercu,
  demande,
  occupe,
  onApercu,
}: {
  apercu: ApercuGeneration;
  demande: RecettesDemande;
  occupe: boolean;
  onApercu: (apercu: ApercuGeneration) => void;
}) {
  const enregistrement = useEnregistrerRecettes(String(apercu.etude_id));
  const coche =
    (enregistrement.isPending ? enregistrement.variables?.recettes : undefined) ??
    demande.recettes;

  return (
    <div className="flex flex-col gap-2">
      <Field orientation="horizontal" className="w-auto">
        <Switch
          id="recettes-echeancier"
          checked={coche}
          disabled={occupe || enregistrement.isPending}
          onCheckedChange={(recettes) =>
            enregistrement.mutate({ ...apercu.cible, recettes }, { onSuccess: onApercu })
          }
        />
        <FieldLabel htmlFor="recettes-echeancier">Recettes dans l'échéancier</FieldLabel>
      </Field>
      {enregistrement.error ? <ErrorBanner erreur={enregistrement.error} /> : null}
    </div>
  );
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
  const [objectifs, setObjectifs] = useState(() => objectifsSaisis(demande.objectifs, 1));
  const textes = objectifs.map((objectif) => objectif.texte.trim());
  const modifie =
    description.trim() !== (demande.description ?? "") ||
    textes.join("\n") !== demande.objectifs.join("\n");
  const valide = description.trim() !== "" && textes.every((texte) => texte !== "");
  const aJour = demande.enregistre && !modifie;
  useSaisieSignalee("synthese_cc", modifie);

  return (
    <FieldSet className="gap-3">
      <FieldLegend>Synthèse de la convention cadre</FieldLegend>
      {demande.consignes.map((consigne) => (
        <p key={consigne} className="-mt-2 text-sm text-muted-foreground">
          {consigne}
        </p>
      ))}
      <FormField libelle="Description">
        <Textarea
          rows={3}
          required
          value={description}
          disabled={occupe}
          onChange={(e) => setDescription(e.target.value)}
        />
      </FormField>
      <ChampsObjectifs
        objectifs={objectifs}
        onChange={setObjectifs}
        minimum={1}
        desactive={occupe}
        actions={
          <>
            <Button
              size="sm"
              variant="outline"
              disabled={occupe || !valide || aJour}
              enCours={enregistrement.isPending}
              onClick={() =>
                enregistrement.mutate(
                  { ...apercu.cible, description: description.trim(), objectifs: textes },
                  { onSuccess: onApercu },
                )
              }
            >
              Enregistrer
            </Button>
            {aJour && <StatusBadge ton="success">Enregistré</StatusBadge>}
          </>
        }
      />
      {enregistrement.error ? <ErrorBanner erreur={enregistrement.error} /> : null}
    </FieldSet>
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

/** « 1 000 € de frais + 8 JEH à 400 € » : ce que l'acompte facture — les frais, puis un nombre
 *  entier de JEH, d'où un pourcentage réel qui atteint ou dépasse de peu celui visé. */
function compositionAcompte(montants: NonNullable<Acompte["montants"]>): string {
  return [
    ...(montants.frais_ht > 0 ? [`${formaterMontant(montants.frais_ht)} de frais`] : []),
    ...montants.jeh.map((lot) => `${lot.nb_jeh} JEH à ${formaterMontant(lot.prix_jeh)}`),
  ].join(" + ");
}

/**
 * GEN-18 — l'acompte d'une PC, CE ou BC : activé ou non, et le pourcentage visé du montant total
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
    <div className="flex flex-col gap-3">
      <Field orientation="horizontal" className="w-auto">
        <Switch
          id="acompte-actif"
          checked={actif}
          disabled={occupe}
          onCheckedChange={(coche) => setActif(coche)}
        />
        <FieldLabel htmlFor="acompte-actif">Acompte</FieldLabel>
      </Field>
      {actif && (
        <FormField
          libelle="Pourcentage visé du montant total HT"
          className="max-w-56"
          erreur={valide ? undefined : "De 1 % à 99 %, au centième."}
        >
          <UnitInput
            unite="%"
            type="number"
            min={ACOMPTE_MINIMUM}
            max={ACOMPTE_MAXIMUM}
            step={ACOMPTE_PAS}
            value={pourcentage}
            disabled={occupe}
            onChange={(e) => setPourcentage(e.target.value)}
          />
        </FormField>
      )}
      {montants && !modifie && (
        <p className="text-sm text-muted-foreground">
          {demande.actif &&
            `Acompte\xa0: ${formaterMontant(montants.acompte_ht)} HT (${formaterMontant(montants.acompte_ttc)} TTC), soit ${formaterPourcentage(montants.pourcentage_reel / 100, { decimales: 2 })}\xa0: ${compositionAcompte(montants)} · `}
          Solde : {formaterMontant(montants.solde_ht)} HT ({formaterMontant(montants.solde_ttc)} TTC)
          sur {formaterMontant(montants.total_ht)} HT
        </p>
      )}
      {!montants && !modifie && demande.sans_montants && (
        <p className="text-sm text-muted-foreground">{demande.sans_montants}</p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          variant="outline"
          disabled={occupe || !valide || aJour}
          enCours={enregistrement}
          onClick={() => onEnregistrer({ actif, pourcentage: valeur })}
        >
          Enregistrer
        </Button>
        {aJour && <StatusBadge ton="success">Enregistré</StatusBadge>}
      </div>
      {erreur ? <ErrorBanner erreur={erreur} /> : null}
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
    <Alert variant="warning">
      <AlertTitle>Un document de ce type a déjà été envoyé ou signé</AlertTitle>
      <AlertDescription>
        <p>{refus?.message ?? regeneration.message}</p>
        <DocumentConcerne regeneration={regeneration} />
        {avenant && (
          <Button
            size="sm"
            variant="outline"
            className="mt-3"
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
        )}
        <Field orientation="horizontal" className="mt-3">
          <Checkbox
            id="regenerer-quand-meme"
            checked={accorde}
            disabled={occupe}
            onCheckedChange={(coche) => onAccorder(coche === true)}
          />
          <FieldContent>
            <Label htmlFor="regenerer-quand-meme" className="font-normal text-foreground">
              Régénérer quand même : le document existant est conservé, un nouveau document est
              créé.
            </Label>
          </FieldContent>
        </Field>
      </AlertDescription>
    </Alert>
  );
}

/**
 * GEN-19 — le template attend la photo d'un membre que sa fiche ETIC Members n'a pas. Chaque
 * phrase, rédigée par le serveur, nomme le membre et dit où ajouter la photo ; générer quand
 * même garde l'image du template, et demande de cocher la case, sur le modèle de GEN-06.
 */
function DemandeSansPhoto({
  demande,
  occupe,
  accorde,
  onAccorder,
}: {
  demande: SansPhoto;
  occupe: boolean;
  accorde: boolean;
  onAccorder: (accorde: boolean) => void;
}) {
  const plusieurs = demande.photos.length > 1;
  return (
    <Alert variant="warning">
      <AlertTitle>{plusieurs ? "Photos absentes" : "Photo absente"}</AlertTitle>
      <AlertDescription>
        <ul className="list-disc pl-5">
          {demande.photos.map((photo) => (
            <li key={`${photo.cle}-${photo.message}`}>{photo.message}</li>
          ))}
        </ul>
        <Field orientation="horizontal" className="mt-3">
          <Checkbox
            id="generer-sans-photo"
            checked={accorde}
            disabled={occupe}
            onCheckedChange={(coche) => onAccorder(coche === true)}
          />
          <FieldContent>
            <Label htmlFor="generer-sans-photo" className="font-normal text-foreground">
              {plusieurs ? "Générer sans ces photos" : "Générer sans cette photo"}
            </Label>
          </FieldContent>
        </Field>
      </AlertDescription>
    </Alert>
  );
}

/** Le document déjà présent qu'une régénération remplacerait ou doublerait. */
export function DocumentConcerne({ regeneration }: { regeneration: Regeneration }) {
  const { document } = regeneration;
  return (
    <p className="mt-2 flex flex-wrap items-center gap-2">
      <ExternalLink href={document.lien_drive}>{document.nom_fichier}</ExternalLink>
      <BadgeStatutDocument document={document} />
    </p>
  );
}
