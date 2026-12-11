import {
  Alert,
  AlertDescription,
  Badge,
  DetailItem,
  DetailList,
  EmptyValue,
  SectionCard,
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
  SubSection,
  formaterDate,
  formaterMontant,
  formaterNombre,
} from "@etic-insa/ui";
import type { ReactNode } from "react";
import type { ElementEtude, EtudeJsonPayload } from "../types/api";

/**
 * Blocs de lecture d'un JSON d'étude, communs à l'aperçu de l'étude et au résultat d'une
 * analyse de phasage : le résultat montre ce que la confirmation écrira, il doit donc se lire
 * exactement comme ce qu'il remplacera.
 */

/** Colonne chiffrée : alignée à droite sur toute sa hauteur (en-tête, lignes, total). */
export const NUMERIQUE = "text-right tabular-nums whitespace-nowrap";
/** Colonne de texte qui suit une colonne chiffrée : sans marge, le texte aligné à gauche
 *  touche le chiffre aligné à droite. */
const APRES_NUMERIQUE = "pl-6";

type Phase = NonNullable<EtudeJsonPayload["phases"]>[number];

export function CarteSynthese({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <SectionCard titre="Synthèse">
      <Synthese payload={payload} />
    </SectionCard>
  );
}

/** Le contenu de la synthèse, sans sa carte (dans un repli, par exemple). */
export function Synthese({ payload }: { payload: EtudeJsonPayload }) {
  return (
    // Les retours à la ligne du texte sont gardés : les objectifs d'une CC en ont un par
    // objectif (GEN-20), et un phasage peut en écrire.
    <DetailList disposition="pile" className="max-w-prose text-pretty whitespace-pre-line">
      <DetailItem libelle="Description">{payload.synthese?.description}</DetailItem>
      <DetailItem libelle="Objectifs de l'étude">{payload.synthese?.objectifs}</DetailItem>
      <DetailItem libelle="Limites de l'étude">{payload.synthese?.limites}</DetailItem>
    </DetailList>
  );
}

/**
 * Phases, avec leurs intervenants, leurs JEH et leur planning.
 *
 * Une phase planifiée en semaines a ses dates calculées depuis la signature : vides tant
 * que l'étude n'est pas signée, d'où les semaines montrées à part.
 *
 * `nomContact` nomme un intervenant depuis HubSpot. `signalerSansIntervenant` : dans un
 * résultat d'analyse, une phase sans répartition est à vérifier ; dans l'étude, c'est l'état
 * normal tant qu'aucun phasage n'est appliqué. `actions` : le geste de la section (corriger).
 */
export function TableauPhases({
  payload,
  nomContact,
  avecTotal = false,
  signalerSansIntervenant = false,
  actions,
}: {
  payload: EtudeJsonPayload;
  nomContact: (hubspotContactId: string) => string;
  avecTotal?: boolean;
  signalerSansIntervenant?: boolean;
  actions?: ReactNode;
}) {
  const phases = payload.phases ?? [];
  // Une colonne vide sur toutes les lignes n'apprend rien : sans semaines, pas de colonne.
  const avecSemaines = phases.some((p) => p.semaine_debut != null || p.semaine_fin != null);
  return (
    <SectionCard titre="Phases" actions={actions}>
      {phases.length === 0 ? (
        <p className="text-sm text-muted-foreground">Aucune phase renseignée.</p>
      ) : (
        // Le cadre défile seul sur un écran étroit : la page, elle, ne déborde pas.
        <div className="-mx-1 overflow-x-auto px-1">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>#</TableHead>
                <TableHead>Titre</TableHead>
                <TableHead className={NUMERIQUE}>JEH</TableHead>
                <TableHead className={NUMERIQUE}>Prix du JEH</TableHead>
                <TableHead className={NUMERIQUE}>Prix de phase</TableHead>
                {avecSemaines && <TableHead className={APRES_NUMERIQUE}>Semaines</TableHead>}
                <TableHead className={avecSemaines ? undefined : APRES_NUMERIQUE}>
                  Période
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {phases.map((phase, index) => (
                <TableRow key={phase.numero ?? index} className="align-top">
                  <TableCell className="tabular-nums">{formaterNombre(phase.numero)}</TableCell>
                  <TableCell className="min-w-48 font-medium whitespace-normal">
                    <span className="flex flex-wrap items-center gap-2">
                      {phase.titre || <EmptyValue />}
                      {phase.offerte && <Badge variant="outline">Offerte</Badge>}
                      {phase.optionnelle && <Badge variant="outline">Option</Badge>}
                    </span>
                    <IntervenantsPhase
                      intervenants={phase.intervenants}
                      nomContact={nomContact}
                      // Une phase offerte est à 0 JEH : elle n'a pas d'intervenant (GEN-16).
                      signalerSansIntervenant={signalerSansIntervenant && !phase.offerte}
                    />
                  </TableCell>
                  <TableCell className={NUMERIQUE}>{formaterNombre(phase.nb_jeh)}</TableCell>
                  <TableCell className={NUMERIQUE}>{formaterMontant(phase.prix_jeh)}</TableCell>
                  <TableCell className={`font-medium ${NUMERIQUE}`}>
                    {formaterMontant(phase.prix_phase)}
                  </TableCell>
                  {avecSemaines && (
                    <TableCell className={`tabular-nums ${APRES_NUMERIQUE}`}>
                      {formaterSemaines(phase.semaine_debut, phase.semaine_fin)}
                    </TableCell>
                  )}
                  <TableCell className={avecSemaines ? undefined : APRES_NUMERIQUE}>
                    {phase.date_debut || phase.date_fin
                      ? `${formaterDate(phase.date_debut)} → ${formaterDate(phase.date_fin)}`
                      : <EmptyValue />}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
            {avecTotal && (
              <TableFooter>
                <TableRow>
                  <TableCell />
                  <TableCell>Total</TableCell>
                  <TableCell className={NUMERIQUE}>
                    {formaterNombre(payload.totaux?.nb_jeh_total)}
                  </TableCell>
                  <TableCell />
                  <TableCell className={NUMERIQUE}>
                    {formaterMontant(payload.totaux?.prix_total)}
                  </TableCell>
                  {avecSemaines && <TableCell />}
                  <TableCell />
                </TableRow>
              </TableFooter>
            )}
          </Table>
        </div>
      )}
    </SectionCard>
  );
}

/** Semaines d'une phase : « S1–S4 », « S3 » pour une seule, `EmptyValue` si aucune. Le JSON
 *  d'étude ne porte jamais une semaine sans l'autre. */
function formaterSemaines(debut: number | null | undefined, fin: number | null | undefined) {
  if (debut == null || fin == null) return <EmptyValue />;
  return debut === fin ? `S${debut}` : `S${debut}–S${fin}`;
}

function IntervenantsPhase({
  intervenants,
  nomContact,
  signalerSansIntervenant,
}: {
  intervenants: Phase["intervenants"];
  nomContact: (hubspotContactId: string) => string;
  signalerSansIntervenant: boolean;
}) {
  if (!intervenants || intervenants.length === 0) {
    return signalerSansIntervenant ? (
      <p className="mt-1 text-xs font-normal text-muted-foreground">
        Aucun intervenant sur cette phase.
      </p>
    ) : null;
  }
  return (
    <ul className="mt-1 flex flex-col gap-0.5 text-xs font-normal text-muted-foreground">
      {intervenants.map((intervenant, index) => (
        <li key={intervenant.hubspot_contact_id || index}>
          {nomContact(intervenant.hubspot_contact_id)} · {formaterNombre(intervenant.nb_jeh)} JEH
        </li>
      ))}
    </ul>
  );
}

export function CarteElements({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <SectionCard titre="Livrables et éléments à fournir par le client">
      <ElementsEtude payload={payload} />
    </SectionCard>
  );
}

/** Livrables et éléments à fournir par le client, sans leur carte. */
export function ElementsEtude({ payload }: { payload: EtudeJsonPayload }) {
  return (
    <div className="grid gap-6 md:grid-cols-2">
      <ListeElements titre="Livrables" elements={payload.livrables} vide="Sans livrable client." />
      <ListeElements
        titre="Éléments à fournir par le client"
        elements={payload.elements_client}
        vide="Sans élément client."
      />
    </div>
  );
}

/** Phases d'un élément à fournir par le client (GEN-16) : « Phases 1, 3 », ou l'absence dite. */
function phasesDeRattachement(phases: readonly number[] | undefined): string {
  if (!phases || phases.length === 0) return "Aucune phase de rattachement.";
  const numeros = phases.map((numero) => formaterNombre(numero)).join(", ");
  return phases.length === 1 ? `Phase ${numeros}` : `Phases ${numeros}`;
}

function ListeElements({
  titre,
  elements,
  vide,
}: {
  titre: string;
  elements: ElementEtude[] | undefined;
  /** L'avertissement, non bloquant, d'une liste vide. */
  vide: string;
}) {
  return (
    <SubSection titre={titre}>
      {!elements || elements.length === 0 ? (
        <Alert variant="warning">
          <AlertDescription>{vide}</AlertDescription>
        </Alert>
      ) : (
        <ul className="flex flex-col gap-2">
          {elements.map((element, index) => (
            <li key={index} className="rounded-md border px-3 py-2 text-sm">
              <p className="font-medium">{element.nom || `Élément ${index + 1}`}</p>
              <div className="flex flex-col text-xs text-muted-foreground">
                {element.fonctionnalites && <p className="mt-0.5">{element.fonctionnalites}</p>}
                {element.utilisation && <p>Utilisation&nbsp;: {element.utilisation}</p>}
                {element.ressources && <p>Ressources&nbsp;: {element.ressources}</p>}
                {"limites" in element && element.limites && (
                  <p className="whitespace-pre-line">Limites&nbsp;: {element.limites}</p>
                )}
                {element.format && <p>Format&nbsp;: {element.format}</p>}
                {"phase" in element && (
                  <p>
                    {element.phase == null
                      ? "Aucune phase de rattachement."
                      : `Phase ${formaterNombre(element.phase)}`}
                  </p>
                )}
                {"phases" in element && <p>{phasesDeRattachement(element.phases)}</p>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </SubSection>
  );
}
