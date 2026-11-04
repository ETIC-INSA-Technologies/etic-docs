import { useState, type ReactNode } from "react";
import { useIntervenants } from "../../hooks/useEtudes";
import {
  LIBELLES_STATUT_PHASE,
  basculerPhase,
  corrections,
  deplacer,
  erreursLivrable,
  erreursPhase,
  nouveauLivrable,
  nouvelElementClient,
  nouvellePhase,
  renumeroter,
  resteARepartir,
  saisiesInitiales,
  type ElementClientSaisi,
  type ElementClientServi,
  type LivrableSaisi,
  type LivrableServi,
  type PhaseSaisie,
  type PhaseServie,
  type PrixJehCorrigeable,
  type StatutPhase,
} from "../../lib/corrections";
import { formaterEuros } from "../../lib/format";
import { libelleContact } from "../../lib/intervenants";
import type { CorrectionsEcriture, OptionPhase } from "../../types/api";
import { Button } from "../Button";
import { ErrorState } from "../ErrorState";
import { Field, Input, Select } from "../Field";

/** Zone de texte d'une description : la police du texte courant, pas celle de l'éditeur JSON. */
const ZONE_TEXTE =
  "w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink " +
  "placeholder:text-muted focus:border-accent disabled:bg-canvas disabled:text-muted";

/**
 * GEN-17 — éditeur des phases et des livrables, partagé par la fenêtre de génération et par
 * l'aperçu d'une analyse de phasage prête (PHA-06).
 *
 *   • **phases** (`phases` non nul) : titre, description, facturée / offerte / en option, JEH,
 *     semaines, et la répartition de leurs JEH quand plusieurs intervenants se les partagent ;
 *     une phase se corrige à sa place, sauf avec `phasesModulables` (l'aperçu d'une analyse,
 *     2026-10-27) : ajouter, retirer — les rattachements suivent la renumérotation ;
 *   • **livrables** (`livrables` non nul) : nom, format, fonctionnalités, utilisation,
 *     ressources et phase de rattachement ; ajouter, retirer, réordonner. L'identifiant d'un
 *     livrable n'est jamais affiché : il repart tel quel ;
 *   • **éléments à fournir par le client** (`elementsClient` non nul) : mêmes champs texte, et
 *     les phases où chacun est nécessaire, au moins une (GEN-16) ; ajouter, retirer,
 *     réordonner.
 *
 * `repartitionStricte` : une phase qui ne tombe pas juste empêche l'envoi (l'analyse, PHA-05) ;
 * sinon elle est seulement signalée — la correction s'enregistre, et la génération est refusée
 * tant que la répartition ne tombe pas juste (MET-10).
 */
export function EditeurCorrections({
  phases,
  livrables,
  elementsClient = null,
  optionsPhases,
  intervenants,
  repartitionStricte,
  phasesModulables = false,
  prixJeh = null,
  rangCible,
  avertissement,
  libelleEnregistrer,
  occupe,
  erreur,
  onEnregistrer,
  onAnnuler,
}: {
  phases: readonly PhaseServie[] | null;
  livrables: readonly LivrableServi[] | null;
  elementsClient?: readonly ElementClientServi[] | null;
  /** Phases auxquelles rattacher un livrable ou un élément, quand l'éditeur ne corrige pas les
   *  phases. */
  optionsPhases: readonly OptionPhase[];
  intervenants: readonly string[];
  repartitionStricte: boolean;
  /** Les phases s'ajoutent et se retirent (l'aperçu d'une analyse) ; sinon, à leur place. */
  phasesModulables?: boolean;
  /** Le prix du JEH se corrige (l'aperçu d'une analyse, PHA-04) : prix par défaut et phases qui
   *  le reçoivent. Absent : pas de champ de prix. */
  prixJeh?: PrixJehCorrigeable | null;
  /** Ne montre que l'élément qu'une ligne « À compléter » ouvre, à ce rang de sa liste (les
   *  listes non visées arrivent `null`) : les autres restent tels quels (ils partent inchangés
   *  avec leur liste), et ne retiennent pas l'envoi. `null` : la liste entière. */
  rangCible?: number | null;
  /** L'avertissement bref qui précède l'écriture. */
  avertissement: ReactNode;
  libelleEnregistrer: string;
  occupe: boolean;
  erreur: unknown;
  onEnregistrer: (corps: CorrectionsEcriture) => void;
  onAnnuler: () => void;
}) {
  const [depart] = useState(() =>
    saisiesInitiales(phases, livrables, elementsClient, intervenants, phasesModulables, prixJeh),
  );
  const [saisiePhases, setSaisiePhases] = useState<PhaseSaisie[] | null>(depart.phases);
  const [saisieLivrables, setSaisieLivrables] = useState<LivrableSaisi[] | null>(
    depart.livrables,
  );
  const [saisieElements, setSaisieElements] = useState<ElementClientSaisi[] | null>(
    depart.elements,
  );

  // Une phase renommée dans l'éditeur se propose aussitôt au rattachement des livrables.
  const phasesRattachables: OptionPhase[] =
    saisiePhases?.map((phase) => ({ numero: phase.numero, titre: phase.titre })) ?? [
      ...optionsPhases,
    ];

  // Un rang borne aussi le contrôle : un élément qu'on ne montre pas ne retient pas l'envoi.
  const ouvert = rangCible === undefined || rangCible === null;
  const dansLaCible = (rang: number) => ouvert || rangCible === rang;
  const invalide =
    (saisiePhases ?? []).some(
      (phase, rang) =>
        dansLaCible(rang) &&
        (erreursPhase(phase).length > 0 ||
          (repartitionStricte && resteARepartir(phase, intervenants) !== null)),
    ) ||
    (saisieLivrables ?? []).some(
      (livrable, rang) =>
        dansLaCible(rang) && erreursLivrable(livrable).length > 0,
    ) ||
    (saisieElements ?? []).some(
      (element, rang) =>
        dansLaCible(rang) && erreursLivrable(element).length > 0,
    );

  function modifierPhase(rang: number, champs: Partial<PhaseSaisie>) {
    setSaisiePhases((avant) =>
      avant === null ? avant : avant.map((phase, r) => (r === rang ? { ...phase, ...champs } : phase)),
    );
  }

  function retirerPhase(rang: number) {
    if (saisiePhases === null) return;
    const suite = renumeroter(
      saisiePhases.filter((_, r) => r !== rang),
      saisieLivrables,
      saisieElements,
    );
    setSaisiePhases(suite.phases);
    setSaisieLivrables(suite.livrables);
    setSaisieElements(suite.elements);
  }

  function modifierLivrable(rang: number, champs: Partial<LivrableSaisi>) {
    setSaisieLivrables((avant) =>
      avant === null
        ? avant
        : avant.map((livrable, r) => (r === rang ? { ...livrable, ...champs } : livrable)),
    );
  }

  function modifierElement(rang: number, champs: Partial<ElementClientSaisi>) {
    setSaisieElements((avant) =>
      avant === null
        ? avant
        : avant.map((element, r) => (r === rang ? { ...element, ...champs } : element)),
    );
  }

  return (
    <div className="space-y-5">
      {saisiePhases !== null && (
        <section className="space-y-3">
          <h3 className="text-xs font-semibold tracking-wide text-muted uppercase">Phases</h3>
          {saisiePhases.map((phase, rang) =>
            !dansLaCible(rang) ? null : (
            <EditeurPhase
              key={phase.cle}
              phase={phase}
              intervenants={intervenants}
              defautPrix={prixJeh?.defaut ?? null}
              occupe={occupe}
              onModifier={(champs) => modifierPhase(rang, champs)}
              // La dernière phase ne se retire pas : un phasage sans phase n'en est pas un.
              onRetirer={
                phasesModulables && ouvert && saisiePhases.length > 1
                  ? () => retirerPhase(rang)
                  : undefined
              }
            />
            ),
          )}
          {phasesModulables && ouvert && (
            <Button
              taille="sm"
              disabled={occupe}
              onClick={() =>
                setSaisiePhases((avant) =>
                  avant === null
                    ? avant
                    : [...avant, nouvellePhase(avant.length + 1, intervenants, prixJeh)],
                )
              }
            >
              Ajouter une phase
            </Button>
          )}
        </section>
      )}

      {saisieLivrables !== null && (
        <section className="space-y-3">
          <h3 className="text-xs font-semibold tracking-wide text-muted uppercase">Livrables</h3>
          {saisieLivrables.length === 0 && (
            <p className="text-sm text-muted">Aucun livrable.</p>
          )}
          {saisieLivrables.map((livrable, rang) =>
            !dansLaCible(rang) ? null : (
            <EditeurLivrable
              key={livrable.cle}
              numero={rang + 1}
              livrable={livrable}
              phases={phasesRattachables}
              premier={rang === 0 || !ouvert}
              dernier={rang === saisieLivrables.length - 1 || !ouvert}
              occupe={occupe}
              onModifier={(champs) => modifierLivrable(rang, champs)}
              onDeplacer={(sens) =>
                setSaisieLivrables((avant) => (avant === null ? avant : deplacer(avant, rang, sens)))
              }
              onRetirer={() =>
                setSaisieLivrables((avant) =>
                  avant === null ? avant : avant.filter((_, r) => r !== rang),
                )
              }
            />
            ),
          )}
          {ouvert && (
            <Button
              taille="sm"
              disabled={occupe}
              onClick={() =>
                setSaisieLivrables((avant) =>
                  avant === null ? avant : [...avant, nouveauLivrable()],
                )
              }
            >
              Ajouter un livrable
            </Button>
          )}
        </section>
      )}

      {saisieElements !== null && (
        <section className="space-y-3">
          <h3 className="text-xs font-semibold tracking-wide text-muted uppercase">
            Éléments à fournir par le client
          </h3>
          {saisieElements.length === 0 && <p className="text-sm text-muted">Aucun élément.</p>}
          {saisieElements.map((element, rang) =>
            !dansLaCible(rang) ? null : (
            <EditeurElementClient
              key={element.cle}
              numero={rang + 1}
              element={element}
              phases={phasesRattachables}
              premier={rang === 0 || !ouvert}
              dernier={rang === saisieElements.length - 1 || !ouvert}
              occupe={occupe}
              onModifier={(champs) => modifierElement(rang, champs)}
              onDeplacer={(sens) =>
                setSaisieElements((avant) => (avant === null ? avant : deplacer(avant, rang, sens)))
              }
              onRetirer={() =>
                setSaisieElements((avant) =>
                  avant === null ? avant : avant.filter((_, r) => r !== rang),
                )
              }
            />
            ),
          )}
          {ouvert && (
            <Button
              taille="sm"
              disabled={occupe}
              onClick={() =>
                setSaisieElements((avant) =>
                  avant === null ? avant : [...avant, nouvelElementClient()],
                )
              }
            >
              Ajouter un élément
            </Button>
          )}
        </section>
      )}

      <div className="space-y-3 border-t border-line pt-4">
        <p className="text-sm text-ink">{avertissement}</p>
        {erreur ? <ErrorState erreur={erreur} compact /> : null}
        <div className="flex flex-wrap gap-2">
          <Button
            variante="primaire"
            taille="sm"
            disabled={invalide}
            occupe={occupe}
            onClick={() =>
              onEnregistrer(
                corrections(saisiePhases, saisieLivrables, intervenants, saisieElements),
              )
            }
          >
            {libelleEnregistrer}
          </Button>
          <Button taille="sm" variante="discret" disabled={occupe} onClick={onAnnuler}>
            Annuler
          </Button>
        </div>
      </div>
    </div>
  );
}

function EditeurPhase({
  phase,
  intervenants,
  defautPrix,
  occupe,
  onModifier,
  onRetirer,
}: {
  phase: PhaseSaisie;
  intervenants: readonly string[];
  /** Le prix du JEH par défaut, montré dans un champ de prix vide. */
  defautPrix: number | null;
  occupe: boolean;
  onModifier: (champs: Partial<PhaseSaisie>) => void;
  /** Absent : la phase ne se retire pas. */
  onRetirer?: () => void;
}) {
  const connus = useIntervenants();
  const erreurs = erreursPhase(phase);
  const reste = resteARepartir(phase, intervenants);
  const prixJeh = phase.prixJeh;

  return (
    <div className="rounded-md border border-line px-3 py-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-medium text-ink">
          Phase {phase.numero}
          {phase.origine === null && <span className="ml-2 text-xs text-muted">ajoutée</span>}
        </p>
        {onRetirer && (
          <Button
            taille="sm"
            variante="discret"
            disabled={occupe}
            aria-label={`Retirer la phase ${phase.numero}`}
            onClick={onRetirer}
          >
            Retirer
          </Button>
        )}
      </div>
      <div className="grid gap-3 sm:grid-cols-4">
        <div className="sm:col-span-2">
          <Field libelle="Titre">
            {(id) => (
              <Input
                id={id}
                value={phase.titre}
                disabled={occupe}
                onChange={(e) => onModifier({ titre: e.target.value })}
              />
            )}
          </Field>
        </div>
        <Field libelle="Statut">
          {(id) => (
            <Select
              id={id}
              value={phase.statut}
              disabled={occupe}
              onChange={(e) => onModifier({ statut: e.target.value as StatutPhase })}
            >
              {(Object.keys(LIBELLES_STATUT_PHASE) as StatutPhase[]).map((statut) => (
                <option key={statut} value={statut}>
                  {LIBELLES_STATUT_PHASE[statut]}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field libelle="JEH">
          {(id) => (
            <Input
              id={id}
              type="number"
              inputMode="numeric"
              min={0}
              step={1}
              className="text-right tabular-nums"
              value={phase.nbJeh}
              disabled={occupe}
              onChange={(e) => onModifier({ nbJeh: e.target.value })}
            />
          )}
        </Field>
        {prixJeh !== null && (
          <Field libelle="Prix du JEH (€)">
            {(id) => (
              <Input
                id={id}
                // Texte et non nombre : un nombre refusé par le navigateur (« 12,5 » selon la
                // langue) arriverait vide, pris pour le prix par défaut sans un mot.
                type="text"
                inputMode="decimal"
                className="text-right tabular-nums"
                placeholder={
                  defautPrix === null ? "Prix par défaut" : `Par défaut : ${formaterEuros(defautPrix)}`
                }
                value={prixJeh}
                disabled={occupe}
                onChange={(e) => onModifier({ prixJeh: e.target.value })}
              />
            )}
          </Field>
        )}
        <Field libelle="Semaine de début">
          {(id) => (
            <Input
              id={id}
              type="number"
              inputMode="numeric"
              min={1}
              step={1}
              value={phase.semaineDebut}
              disabled={occupe}
              onChange={(e) => onModifier({ semaineDebut: e.target.value })}
            />
          )}
        </Field>
        <Field libelle="Semaine de fin">
          {(id) => (
            <Input
              id={id}
              type="number"
              inputMode="numeric"
              min={1}
              step={1}
              value={phase.semaineFin}
              disabled={occupe}
              onChange={(e) => onModifier({ semaineFin: e.target.value })}
            />
          )}
        </Field>
        <div className="sm:col-span-4">
          <Field libelle="Description">
            {(id) => (
              <textarea
                id={id}
                rows={2}
                className={ZONE_TEXTE}
                value={phase.description}
                disabled={occupe}
                onChange={(e) => onModifier({ description: e.target.value })}
              />
            )}
          </Field>
        </div>
      </div>

      {intervenants.length >= 2 && (
        <div className="mt-3">
          <p className="mb-1 text-xs font-medium text-muted">Répartition des JEH</p>
          <div className="flex flex-wrap gap-3">
            {intervenants.map((contact) => (
              <div key={contact} className="w-40">
                <Field libelle={libelleContact(contact, connus.data?.items)}>
                  {(id) => (
                    <Input
                      id={id}
                      type="number"
                      inputMode="numeric"
                      min={0}
                      step={1}
                      placeholder="0"
                      className="text-right tabular-nums"
                      value={phase.repartition[contact] ?? ""}
                      disabled={occupe}
                      onChange={(e) =>
                        onModifier({
                          repartition: { ...phase.repartition, [contact]: e.target.value },
                        })
                      }
                    />
                  )}
                </Field>
              </div>
            ))}
          </div>
          {reste && <p className="mt-1 text-xs text-warn">{reste}</p>}
        </div>
      )}

      {erreurs.length > 0 && (
        <ul className="mt-2 space-y-0.5 text-xs text-danger">
          {erreurs.map((message) => (
            <li key={message}>{message}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function EditeurLivrable({
  numero,
  livrable,
  phases,
  premier,
  dernier,
  occupe,
  onModifier,
  onDeplacer,
  onRetirer,
}: {
  numero: number;
  livrable: LivrableSaisi;
  phases: readonly OptionPhase[];
  premier: boolean;
  dernier: boolean;
  occupe: boolean;
  onModifier: (champs: Partial<LivrableSaisi>) => void;
  onDeplacer: (sens: -1 | 1) => void;
  onRetirer: () => void;
}) {
  const erreurs = erreursLivrable(livrable);
  const textes: { champ: "fonctionnalites" | "utilisation" | "ressources"; libelle: string }[] = [
    { champ: "fonctionnalites", libelle: "Fonctionnalités" },
    { champ: "utilisation", libelle: "Utilisation" },
    { champ: "ressources", libelle: "Ressources" },
  ];

  return (
    <div className="rounded-md border border-line px-3 py-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-medium text-ink">L{numero}</p>
        <div className="flex flex-wrap gap-1">
          <Button
            taille="sm"
            variante="discret"
            disabled={occupe || premier}
            aria-label={`Monter le livrable L${numero}`}
            onClick={() => onDeplacer(-1)}
          >
            Monter
          </Button>
          <Button
            taille="sm"
            variante="discret"
            disabled={occupe || dernier}
            aria-label={`Descendre le livrable L${numero}`}
            onClick={() => onDeplacer(1)}
          >
            Descendre
          </Button>
          <Button
            taille="sm"
            variante="discret"
            disabled={occupe}
            aria-label={`Retirer le livrable L${numero}`}
            onClick={onRetirer}
          >
            Retirer
          </Button>
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-4">
        <div className="sm:col-span-2">
          <Field libelle="Nom">
            {(id) => (
              <Input
                id={id}
                value={livrable.nom}
                disabled={occupe}
                onChange={(e) => onModifier({ nom: e.target.value })}
              />
            )}
          </Field>
        </div>
        <Field libelle="Format">
          {(id) => (
            <Input
              id={id}
              value={livrable.format}
              disabled={occupe}
              onChange={(e) => onModifier({ format: e.target.value })}
            />
          )}
        </Field>
        <Field libelle="Phase">
          {(id) => (
            <Select
              id={id}
              value={livrable.phase}
              disabled={occupe}
              onChange={(e) => onModifier({ phase: e.target.value })}
            >
              <option value="">Aucune</option>
              {phases.map((phase) => (
                <option key={phase.numero} value={String(phase.numero)}>
                  {phase.numero}. {phase.titre}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {textes.map(({ champ, libelle }) => (
          <div key={champ} className="sm:col-span-4">
            <Field libelle={libelle}>
              {(id) => (
                <textarea
                  id={id}
                  rows={2}
                  className={ZONE_TEXTE}
                  value={livrable[champ]}
                  disabled={occupe}
                  onChange={(e) => onModifier({ [champ]: e.target.value })}
                />
              )}
            </Field>
          </div>
        ))}
      </div>
      {erreurs.length > 0 && (
        <ul className="mt-2 space-y-0.5 text-xs text-danger">
          {erreurs.map((message) => (
            <li key={message}>{message}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

const TEXTES_ELEMENT: { champ: "fonctionnalites" | "utilisation" | "ressources"; libelle: string }[] =
  [
    { champ: "fonctionnalites", libelle: "Fonctionnalités" },
    { champ: "utilisation", libelle: "Utilisation" },
    { champ: "ressources", libelle: "Ressources" },
  ];

function EditeurElementClient({
  numero,
  element,
  phases,
  premier,
  dernier,
  occupe,
  onModifier,
  onDeplacer,
  onRetirer,
}: {
  numero: number;
  element: ElementClientSaisi;
  phases: readonly OptionPhase[];
  premier: boolean;
  dernier: boolean;
  occupe: boolean;
  onModifier: (champs: Partial<ElementClientSaisi>) => void;
  onDeplacer: (sens: -1 | 1) => void;
  onRetirer: () => void;
}) {
  const erreurs = erreursLivrable(element);
  const nom = element.nom.trim() || `n° ${numero}`;
  const ordre = phases.map((phase) => phase.numero);

  return (
    <div className="rounded-md border border-line px-3 py-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-medium text-ink">Élément {numero}</p>
        <div className="flex flex-wrap gap-1">
          <Button
            taille="sm"
            variante="discret"
            disabled={occupe || premier}
            aria-label={`Monter l'élément ${nom}`}
            onClick={() => onDeplacer(-1)}
          >
            Monter
          </Button>
          <Button
            taille="sm"
            variante="discret"
            disabled={occupe || dernier}
            aria-label={`Descendre l'élément ${nom}`}
            onClick={() => onDeplacer(1)}
          >
            Descendre
          </Button>
          <Button
            taille="sm"
            variante="discret"
            disabled={occupe}
            aria-label={`Retirer l'élément ${nom}`}
            onClick={onRetirer}
          >
            Retirer
          </Button>
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-4">
        <div className="sm:col-span-3">
          <Field libelle="Nom">
            {(id) => (
              <Input
                id={id}
                value={element.nom}
                disabled={occupe}
                onChange={(e) => onModifier({ nom: e.target.value })}
              />
            )}
          </Field>
        </div>
        <Field libelle="Format">
          {(id) => (
            <Input
              id={id}
              value={element.format}
              disabled={occupe}
              onChange={(e) => onModifier({ format: e.target.value })}
            />
          )}
        </Field>
        <fieldset className="sm:col-span-4">
          <legend className="mb-1 text-xs font-medium text-muted">Phases</legend>
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            {phases.map((phase) => (
              <label key={phase.numero} className="flex items-center gap-2 text-sm text-ink">
                <input
                  type="checkbox"
                  checked={element.phases.includes(phase.numero)}
                  disabled={occupe}
                  onChange={() =>
                    onModifier({ phases: basculerPhase(element.phases, phase.numero, ordre) })
                  }
                />
                {phase.numero}. {phase.titre}
              </label>
            ))}
          </div>
          {element.phases.length === 0 && (
            <p className="mt-1 text-xs text-warn">Rattachez-le à au moins une phase.</p>
          )}
        </fieldset>
        {TEXTES_ELEMENT.map(({ champ, libelle }) => (
          <div key={champ} className="sm:col-span-4">
            <Field libelle={libelle}>
              {(id) => (
                <textarea
                  id={id}
                  rows={2}
                  className={ZONE_TEXTE}
                  value={element[champ]}
                  disabled={occupe}
                  onChange={(e) => onModifier({ [champ]: e.target.value })}
                />
              )}
            </Field>
          </div>
        ))}
      </div>
      {erreurs.length > 0 && (
        <ul className="mt-2 space-y-0.5 text-xs text-danger">
          {erreurs.map((message) => (
            <li key={message}>{message}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
