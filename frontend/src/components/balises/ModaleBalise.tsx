import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent, ReactNode } from "react";
import type { ApiError } from "../../api/client";
import {
  useCreerBalise,
  useModifierBalise,
  useProprietesHubSpot,
  useSourcesBalises,
} from "../../hooks/useBalises";
import {
  composerSource,
  decomposerSource,
  entreeCatalogue,
  filtrerProprietes,
  filtrerSources,
  formatApresChangementDeSource,
  formatParDefaut,
  formatsAdmis,
  nettoyerCle,
  nomProprieteValide,
  rangValide,
  sansProvenance,
  sourcesDeProvenance,
  type SaisieSource,
} from "../../lib/balises";
import { refusChamp } from "../../lib/erreurs";
import { FORMATS_BALISE, libelleFormat } from "../../lib/libelles";
import type {
  Balise,
  FormatBalise,
  ProprieteHubSpot,
  ProvenanceBalise,
  SourceBalise,
  SourcesBalises,
} from "../../types/api";
import { Button } from "../Button";
import { ErrorState } from "../ErrorState";
import { EtatRequete } from "../EtatRequete";
import { Field, Input, Select, idErreur } from "../Field";
import { Modal } from "../Modal";

interface PropsModale {
  /** Balise à modifier ; `null` pour en créer une. */
  balise: Balise | null;
  /** Clé proposée à la création — celle d'une balise trouvée dans un template. */
  cleInitiale?: string;
  onFermer: () => void;
  onEnregistree?: (balise: Balise) => void;
}

/**
 * Création ou modification d'une balise : sa clé, la donnée qu'elle affiche, son format.
 *
 * La donnée se choisit en deux temps, comme l'admin pense une balise — d'où vient
 * l'information, puis laquelle : une donnée préparée par ETIC Docs, ou, pour un objet
 * HubSpot, une propriété du portail. Les refus du serveur s'affichent sous le champ
 * qu'ils visent ; le reste (409, HubSpot) en bandeau.
 *
 * Le catalogue doit être là avant le formulaire : c'est lui qui décompose la source d'une
 * balise rouverte (`phases[2].titre` → entrée et rang).
 */
export function ModaleBalise(props: PropsModale) {
  const sources = useSourcesBalises();
  if (!sources.data) {
    return (
      <Modal titre={titreModale(props.balise)} onFermer={props.onFermer}>
        <EtatRequete
          chargement={sources.isPending}
          erreur={sources.error}
          onReessayer={() => void sources.refetch()}
          lignesSquelette={4}
        >
          {null}
        </EtatRequete>
      </Modal>
    );
  }
  return <FormulaireBalise {...props} sources={sources.data} />;
}

function titreModale(balise: Balise | null): string {
  return balise ? `Balise {{${balise.cle}}}` : "Nouvelle balise";
}

function FormulaireBalise({
  balise,
  cleInitiale,
  onFermer,
  onEnregistree,
  sources,
}: PropsModale & { sources: SourcesBalises }) {
  const idFormulaire = useId();
  const catalogue = sources.sources;
  const creation = useCreerBalise();
  const modification = useModifierBalise();
  const mutation = balise ? modification : creation;

  const [cle, setCle] = useState(() => balise?.cle ?? cleInitiale ?? "");
  const [description, setDescription] = useState(() => balise?.description ?? "");
  const [saisie, setSaisie] = useState<SaisieSource>(() =>
    balise
      ? decomposerSource(balise, catalogue)
      : { provenance: null, propriete: null, chemin: null, rang: "" },
  );
  const [format, setFormat] = useState<FormatBalise>(() => balise?.format ?? "texte");
  // Le format d'une balise rouverte a été choisi ; à la création, il suit la donnée tant que
  // le membre n'y touche pas.
  const [formatChoisi, setFormatChoisi] = useState(balise !== null);

  const provenance = sources.provenances.find((element) => element.cle === saisie.provenance);
  const proprietes = useProprietesHubSpot(provenance?.hubspot ? provenance.cle : null);
  const admis = formatsAdmis(saisie, catalogue, sources.formats_propriete);
  const entree = entreeCatalogue(saisie.chemin, catalogue);
  const source = composerSource(saisie);

  const erreur = mutation.error;
  const refusCle = refusChamp(erreur, "cle");
  const refusSource = refusChamp(erreur, "source");
  const refusFormat = refusChamp(erreur, "format");
  const bandeau = erreur && !refusCle && !refusSource && !refusFormat ? erreur : null;

  /** Toute modification efface le refus précédent : il visait la saisie d'avant. */
  function effacerRefus() {
    if (mutation.isError) mutation.reset();
  }

  /** Nouvelle donnée : le format la suit, sauf s'il a été choisi et qu'elle l'admet. */
  function changerSource(suivante: SaisieSource, propriete?: ProprieteHubSpot) {
    effacerRefus();
    setSaisie(suivante);
    const admisSuivants = formatsAdmis(suivante, catalogue, sources.formats_propriete);
    if (admisSuivants.length === 0) return;
    setFormat((actuel) =>
      formatApresChangementDeSource(
        actuel,
        formatChoisi,
        admisSuivants,
        formatParDefaut(suivante, catalogue, propriete),
      ),
    );
  }

  function enregistrer(evenement: FormEvent) {
    evenement.preventDefault();
    if (source === null || cle.trim() === "") return;
    const corps = {
      cle: cle.trim(),
      description: description.trim() || null,
      source,
      format,
    };
    const apres = {
      onSuccess: (enregistree: Balise) => {
        onEnregistree?.(enregistree);
        onFermer();
      },
    };
    if (balise) modification.mutate({ id: balise.id, corps }, apres);
    else creation.mutate(corps, apres);
  }

  return (
    <Modal
      titre={titreModale(balise)}
      onFermer={onFermer}
      actions={
        <>
          <Button variante="secondaire" onClick={onFermer} disabled={mutation.isPending}>
            Annuler
          </Button>
          <Button
            type="submit"
            form={idFormulaire}
            variante="primaire"
            occupe={mutation.isPending}
            disabled={source === null || cle.trim() === ""}
          >
            {balise ? "Enregistrer" : "Créer"}
          </Button>
        </>
      }
    >
      <form id={idFormulaire} onSubmit={enregistrer} className="grid gap-4">
        {bandeau ? <ErrorState erreur={bandeau} compact /> : null}

        <Field libelle="Clé" erreur={refusCle}>
          {(id) => (
            <div className="relative">
              <span className="pointer-events-none absolute inset-y-0 left-3 flex items-center font-mono text-sm text-muted">
                {"{{"}
              </span>
              <Input
                id={id}
                value={cle}
                autoComplete="off"
                spellCheck={false}
                maxLength={100}
                placeholder="date_signature"
                aria-invalid={refusCle !== null || undefined}
                aria-describedby={refusCle ? idErreur(id) : undefined}
                className="px-8 font-mono"
                onChange={(e) => {
                  effacerRefus();
                  setCle(nettoyerCle(e.target.value));
                }}
              />
              <span className="pointer-events-none absolute inset-y-0 right-3 flex items-center font-mono text-sm text-muted">
                {"}}"}
              </span>
            </div>
          )}
        </Field>

        <Field libelle="Provenance">
          {(id) => (
            <Select
              id={id}
              value={saisie.provenance ?? ""}
              onChange={(e) =>
                changerSource({
                  provenance: (e.target.value || null) as ProvenanceBalise | null,
                  propriete: null,
                  chemin: null,
                  rang: "",
                })
              }
            >
              <option value="">Choisir…</option>
              {sources.provenances.map((element) => (
                <option key={element.cle} value={element.cle}>
                  {element.libelle}
                </option>
              ))}
            </Select>
          )}
        </Field>

        {saisie.provenance !== null && (
          <ChoixDonnee
            // Une autre provenance repart d'une recherche vide.
            key={saisie.provenance}
            saisie={saisie}
            catalogue={sourcesDeProvenance(catalogue, saisie.provenance)}
            libelleProvenance={provenance?.libelle ?? ""}
            hubspot={provenance?.hubspot ?? false}
            proprietes={proprietes.data}
            chargementProprietes={proprietes.isLoading}
            erreurProprietes={proprietes.error}
            onReessayer={() => void proprietes.refetch()}
            onChoisirSource={(chemin) =>
              changerSource({ ...saisie, propriete: null, chemin, rang: "" })
            }
            onChoisirPropriete={(propriete) =>
              changerSource({ ...saisie, propriete: propriete.nom, chemin: null, rang: "" }, propriete)
            }
            onSaisirPropriete={(nom) =>
              changerSource({ ...saisie, propriete: nom, chemin: null, rang: "" })
            }
          />
        )}
        {refusSource && (
          <p role="alert" className="-mt-2 text-xs text-danger">
            {refusSource}
          </p>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          {entree?.indexable && (
            <Field
              libelle="Rang"
              erreur={rangValide(saisie.rang) ? null : "Un entier à partir de 1."}
            >
              {(id) => (
                <Input
                  id={id}
                  value={saisie.rang}
                  inputMode="numeric"
                  autoComplete="off"
                  placeholder="Toute la liste"
                  onChange={(e) => changerSource({ ...saisie, rang: e.target.value })}
                />
              )}
            </Field>
          )}
          <Field libelle="Format" erreur={refusFormat}>
            {(id) => (
              <Select
                id={id}
                value={format}
                disabled={admis.length === 0}
                onChange={(e) => {
                  effacerRefus();
                  setFormat(e.target.value as FormatBalise);
                  setFormatChoisi(true);
                }}
              >
                {(admis.length > 0 ? admis : FORMATS_BALISE).map((element) => (
                  <option key={element} value={element}>
                    {libelleFormat(element)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>

        <Field libelle="Description">
          {(id) => (
            <Input
              id={id}
              value={description}
              maxLength={1000}
              autoComplete="off"
              onChange={(e) => {
                effacerRefus();
                setDescription(e.target.value);
              }}
            />
          )}
        </Field>
      </form>
    </Modal>
  );
}

/**
 * La donnée d'une provenance : ses données préparées, puis, pour un objet HubSpot, les
 * propriétés du portail — souvent plusieurs centaines, d'où la recherche au clavier.
 *
 * Flèche bas depuis la recherche, puis haut/bas, pour parcourir la liste ; Entrée dans la
 * recherche retient la première donnée qui correspond.
 */
function ChoixDonnee({
  saisie,
  catalogue,
  libelleProvenance,
  hubspot,
  proprietes,
  chargementProprietes,
  erreurProprietes,
  onReessayer,
  onChoisirSource,
  onChoisirPropriete,
  onSaisirPropriete,
}: {
  saisie: SaisieSource;
  catalogue: SourceBalise[];
  /** Déjà choisie au-dessus : retirée du libellé des données qui la répètent. */
  libelleProvenance: string;
  hubspot: boolean;
  proprietes: ProprieteHubSpot[] | undefined;
  chargementProprietes: boolean;
  erreurProprietes: ApiError | null;
  onReessayer: () => void;
  onChoisirSource: (chemin: string) => void;
  onChoisirPropriete: (propriete: ProprieteHubSpot) => void;
  onSaisirPropriete: (nom: string) => void;
}) {
  const idListe = useId();
  const zone = useRef<HTMLDivElement>(null);
  const liste = useRef<HTMLDivElement>(null);
  const [recherche, setRecherche] = useState("");
  const proprietesChargees = proprietes !== undefined;

  // La donnée d'une balise rouverte est montrée, même loin dans la liste — une fois, quand la
  // liste est là, pas à chaque frappe.
  useEffect(() => {
    liste.current
      ?.querySelector<HTMLElement>('[aria-selected="true"]')
      ?.scrollIntoView?.({ block: "nearest" });
  }, [proprietesChargees]);

  // Des centaines de propriétés : filtrées quand la recherche change, pas à chaque rendu de la
  // modale (frappe dans la clé ou la description).
  const sourcesVisibles = useMemo(() => filtrerSources(catalogue, recherche), [catalogue, recherche]);
  const proprietesVisibles = useMemo(
    () => filtrerProprietes(proprietes ?? [], recherche),
    [proprietes, recherche],
  );
  // Propriété d'une balise rouverte que le portail ne sert plus : montrée, choisie, pour que
  // le membre voie ce qu'il remplace.
  const proprieteAbsente =
    saisie.propriete !== null &&
    proprietes !== undefined &&
    !proprietes.some((propriete) => propriete.nom === saisie.propriete)
      ? saisie.propriete
      : null;
  const saisieLibre = hubspot && erreurProprietes !== null;
  const groupeProprietes =
    hubspot && (proprietesVisibles.length > 0 || chargementProprietes || proprieteAbsente !== null);
  const rien = sourcesVisibles.length === 0 && !groupeProprietes;

  function options(): HTMLButtonElement[] {
    return [...(liste.current?.querySelectorAll<HTMLButtonElement>('[role="option"]') ?? [])];
  }

  function clavierRecherche(evenement: KeyboardEvent<HTMLInputElement>) {
    if (evenement.key === "ArrowDown") {
      evenement.preventDefault();
      options()[0]?.focus();
    } else if (evenement.key === "Enter") {
      // Pas d'envoi du formulaire depuis la recherche : Entrée y retient une donnée.
      evenement.preventDefault();
      const premiereSource = sourcesVisibles[0];
      const premierePropriete = proprietesVisibles[0];
      if (premiereSource) onChoisirSource(premiereSource.chemin);
      else if (premierePropriete) onChoisirPropriete(premierePropriete);
    }
  }

  function clavierListe(evenement: KeyboardEvent<HTMLDivElement>) {
    if (evenement.key !== "ArrowDown" && evenement.key !== "ArrowUp") return;
    const toutes = options();
    const rang = toutes.indexOf(document.activeElement as HTMLButtonElement);
    if (rang < 0) return;
    evenement.preventDefault();
    const suivant = toutes[rang + (evenement.key === "ArrowDown" ? 1 : -1)];
    if (suivant) suivant.focus();
    else if (evenement.key === "ArrowUp") {
      zone.current?.querySelector<HTMLInputElement>('input[type="search"]')?.focus();
    }
  }

  return (
    <div ref={zone} className="grid gap-2">
      <Field libelle="Donnée">
        {(id) => (
          <Input
            id={id}
            type="search"
            value={recherche}
            autoComplete="off"
            placeholder={hubspot ? "Rechercher une donnée ou une propriété" : "Rechercher une donnée"}
            aria-controls={idListe}
            onChange={(e) => setRecherche(e.target.value)}
            onKeyDown={clavierRecherche}
          />
        )}
      </Field>
      <div
        ref={liste}
        id={idListe}
        role="listbox"
        aria-label="Donnée"
        onKeyDown={clavierListe}
        className="max-h-64 overflow-y-auto rounded-md border border-line"
      >
        {sourcesVisibles.length > 0 && (
          <GroupeOptions titre={hubspot ? "Données préparées" : null}>
            {sourcesVisibles.map((source) => (
              <OptionDonnee
                key={source.chemin}
                choisie={saisie.propriete === null && saisie.chemin === source.chemin}
                onChoisir={() => onChoisirSource(source.chemin)}
                libelle={sansProvenance(source.libelle, libelleProvenance)}
              />
            ))}
          </GroupeOptions>
        )}
        {groupeProprietes && (
          <GroupeOptions titre="Propriétés HubSpot">
            {proprieteAbsente !== null && (
              <OptionDonnee
                choisie
                onChoisir={() => {}}
                libelle={proprieteAbsente}
                nom="absente du portail"
              />
            )}
            {proprietesVisibles.map((propriete) => (
              <OptionDonnee
                key={propriete.nom}
                choisie={saisie.propriete === propriete.nom}
                onChoisir={() => onChoisirPropriete(propriete)}
                libelle={propriete.libelle}
                nom={propriete.nom}
              />
            ))}
            {chargementProprietes && (
              <p className="px-3 py-2 text-sm text-muted">Chargement des propriétés…</p>
            )}
          </GroupeOptions>
        )}
        {rien && <p className="px-3 py-2 text-sm text-muted">Aucune donnée ne correspond.</p>}
      </div>
      {saisieLibre && erreurProprietes && (
        <SaisieLibre
          erreur={erreurProprietes}
          valeur={saisie.propriete ?? ""}
          onSaisir={onSaisirPropriete}
          onReessayer={onReessayer}
        />
      )}
    </div>
  );
}

function GroupeOptions({ titre, children }: { titre: string | null; children: ReactNode }) {
  const idTitre = useId();
  return (
    <div role="group" aria-labelledby={titre ? idTitre : undefined}>
      {titre && (
        <p
          id={idTitre}
          className="sticky top-0 border-b border-line bg-canvas px-3 py-1.5 text-xs font-medium text-muted"
        >
          {titre}
        </p>
      )}
      {children}
    </div>
  );
}

function OptionDonnee({
  libelle,
  nom,
  choisie,
  onChoisir,
}: {
  libelle: string;
  /** Nom interne d'une propriété du portail, en regard de son libellé. */
  nom?: string;
  choisie: boolean;
  onChoisir: () => void;
}) {
  return (
    <button
      type="button"
      role="option"
      aria-selected={choisie}
      onClick={onChoisir}
      className={`flex w-full items-baseline justify-between gap-3 px-3 py-1.5 text-left text-sm focus:bg-canvas focus:outline-none ${
        choisie ? "bg-accent/10 font-medium text-accent-fort" : "text-ink hover:bg-canvas"
      }`}
    >
      <span className="min-w-0 truncate">{libelle}</span>
      {nom && <span className="shrink-0 font-mono text-xs text-muted">{nom}</span>}
    </button>
  );
}

/** HubSpot ne sert pas la liste : le nom interne se saisit à la main, vérifié dans sa forme. */
function SaisieLibre({
  erreur,
  valeur,
  onSaisir,
  onReessayer,
}: {
  erreur: ApiError;
  valeur: string;
  onSaisir: (nom: string) => void;
  onReessayer: () => void;
}) {
  const nom = valeur.trim();
  return (
    <div className="grid gap-2 px-3 py-2">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm text-muted">
          {erreur.estServiceExterneIndisponible ? "HubSpot ne répond pas." : erreur.message}
        </p>
        <Button taille="sm" variante="discret" onClick={onReessayer}>
          Réessayer
        </Button>
      </div>
      <Field
        libelle="Nom interne de la propriété"
        erreur={
          nom !== "" && !nomProprieteValide(nom)
            ? "Minuscules, chiffres et _, une lettre en tête."
            : null
        }
      >
        {(id) => (
          <Input
            id={id}
            value={valeur}
            autoComplete="off"
            spellCheck={false}
            className="font-mono"
            onChange={(e) => onSaisir(e.target.value)}
          />
        )}
      </Field>
    </div>
  );
}
