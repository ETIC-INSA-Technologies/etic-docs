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
import { IconeChevron, IconeCoche } from "../Icones";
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

/** En regard d'une propriété retenue que le portail ne sert plus. */
const ABSENTE_DU_PORTAIL = "absente du portail";

/** Les groupes de la liste des données, que le membre peut replier. */
type Groupe = "sources" | "proprietes";

/**
 * La donnée d'une provenance : ses données préparées, puis, pour un objet HubSpot, les
 * propriétés du portail — souvent plusieurs centaines, d'où la recherche au clavier.
 *
 * Une fois la donnée retenue, la liste se replie derrière un bouton qui la nomme : dans une
 * liste de plusieurs centaines de lignes, la ligne surlignée est souvent la seule visible et
 * ne dit pas qu'un choix a été fait. Le bouton rouvre la recherche ; Échap la replie sans
 * fermer la modale.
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
  const champRecherche = useRef<HTMLInputElement>(null);
  const liste = useRef<HTMLDivElement>(null);
  const bouton = useRef<HTMLButtonElement>(null);
  const [recherche, setRecherche] = useState("");
  const choisie = saisie.chemin !== null || Boolean(saisie.propriete);
  // Repliée sur la donnée d'une balise rouverte ; ouverte tant que rien n'est retenu.
  const [ouverte, setOuverte] = useState(!choisie);
  const listeVisible = ouverte || !choisie;
  // Où va le focus au prochain rendu : la recherche qu'on vient d'ouvrir, ou le bouton qu'on
  // vient de replier. Pas à l'ouverture d'une provenance : au clavier, les flèches d'un `select`
  // fermé changent sa valeur, et le focus partirait au milieu du parcours.
  const focusApres = useRef<"recherche" | "bouton" | null>(null);
  const proprietesChargees = proprietes !== undefined;
  // Groupes repliés par le membre. Une recherche les rouvre tous : une correspondance cachée
  // dans un groupe replié passerait pour une absence.
  const [groupesReplies, setGroupesReplies] = useState<ReadonlySet<Groupe>>(() => new Set());
  const termes = recherche.trim();
  const enRecherche = termes !== "";

  function groupeOuvert(groupe: Groupe): boolean {
    return enRecherche || !groupesReplies.has(groupe);
  }

  function basculerGroupe(groupe: Groupe) {
    setGroupesReplies((actuels) => {
      const suivants = new Set(actuels);
      if (!suivants.delete(groupe)) suivants.add(groupe);
      return suivants;
    });
  }

  useEffect(() => {
    const cible = focusApres.current;
    focusApres.current = null;
    if (cible === "bouton") bouton.current?.focus();
    else if (cible === "recherche") champRecherche.current?.focus();
  }, [listeVisible]);

  // La donnée retenue est montrée, même loin dans la liste — quand la liste s'ouvre ou que les
  // propriétés arrivent, pas à chaque frappe.
  useEffect(() => {
    liste.current
      ?.querySelector<HTMLElement>('[aria-selected="true"]')
      ?.scrollIntoView?.({ block: "nearest" });
  }, [proprietesChargees, listeVisible]);

  /** Rouvre la liste sur la donnée retenue : aucun groupe replié ne la cache. */
  function ouvrir() {
    focusApres.current = "recherche";
    setOuverte(true);
    setGroupesReplies(new Set());
  }

  function replier() {
    focusApres.current = "bouton";
    setOuverte(false);
    setRecherche("");
  }

  function choisirSource(chemin: string) {
    onChoisirSource(chemin);
    replier();
  }

  function choisirPropriete(propriete: ProprieteHubSpot) {
    onChoisirPropriete(propriete);
    replier();
  }

  // Des centaines de propriétés : filtrées quand la recherche change, pas à chaque rendu de la
  // modale (frappe dans la clé ou la description).
  const sourcesVisibles = useMemo(() => filtrerSources(catalogue, recherche), [catalogue, recherche]);
  const proprietesVisibles = useMemo(
    () => filtrerProprietes(proprietes ?? [], recherche),
    [proprietes, recherche],
  );
  const proprieteChoisie = useMemo(
    () => proprietes?.find((propriete) => propriete.nom === saisie.propriete),
    [proprietes, saisie.propriete],
  );
  // Propriété d'une balise rouverte que le portail ne sert plus : montrée, choisie, pour que
  // le membre voie ce qu'il remplace.
  const proprieteAbsente =
    saisie.propriete !== null && proprietes !== undefined && !proprieteChoisie
      ? saisie.propriete
      : null;
  const saisieLibre = hubspot && erreurProprietes !== null;
  const groupeProprietes =
    hubspot && (proprietesVisibles.length > 0 || chargementProprietes || proprieteAbsente !== null);
  const rien = sourcesVisibles.length === 0 && !groupeProprietes;

  /** Ce que les flèches parcourent : les options, et les titres de groupe qui les replient. */
  function navigables(): HTMLButtonElement[] {
    return [
      ...(liste.current?.querySelectorAll<HTMLButtonElement>(
        '[role="option"], [data-titre-groupe]',
      ) ?? []),
    ];
  }

  function clavierRecherche(evenement: KeyboardEvent<HTMLInputElement>) {
    if (evenement.key === "ArrowDown") {
      evenement.preventDefault();
      navigables()[0]?.focus();
    } else if (evenement.key === "Enter") {
      // Pas d'envoi du formulaire depuis la recherche : Entrée y retient une donnée.
      evenement.preventDefault();
      // La première donnée **affichée** : rien d'un groupe replié.
      const premiereSource = groupeOuvert("sources") ? sourcesVisibles[0] : undefined;
      const premierePropriete = groupeOuvert("proprietes") ? proprietesVisibles[0] : undefined;
      if (premiereSource) choisirSource(premiereSource.chemin);
      else if (premierePropriete) choisirPropriete(premierePropriete);
    }
  }

  /**
   * Échap, depuis le bouton, la recherche ou la liste, replie celle-ci sur la donnée retenue ;
   * sans donnée, il ferme la modale. Pas depuis la saisie libre, qui reste hors de la liste.
   */
  function clavierZone(evenement: KeyboardEvent<HTMLElement>) {
    if (evenement.key !== "Escape" || !choisie || !listeVisible) return;
    // La modale écoute Échap sur `document` : l'arrêter ici la garde ouverte.
    evenement.stopPropagation();
    replier();
  }

  function clavierListe(evenement: KeyboardEvent<HTMLDivElement>) {
    if (evenement.key !== "ArrowDown" && evenement.key !== "ArrowUp") return;
    const toutes = navigables();
    const rang = toutes.indexOf(document.activeElement as HTMLButtonElement);
    if (rang < 0) return;
    evenement.preventDefault();
    const suivant = toutes[rang + (evenement.key === "ArrowDown" ? 1 : -1)];
    if (suivant) suivant.focus();
    else if (evenement.key === "ArrowUp") champRecherche.current?.focus();
  }

  // Ce que le bouton replié affiche : le libellé de la donnée, et pour une propriété du portail
  // son nom interne — ou, faute de liste (chargement, HubSpot muet), le nom seul.
  const sourceChoisie = entreeCatalogue(saisie.chemin, catalogue);
  const resume: { libelle: string; nom?: string } = sourceChoisie
    ? { libelle: sansProvenance(sourceChoisie.libelle, libelleProvenance) }
    : proprieteChoisie
      ? { libelle: proprieteChoisie.libelle, nom: proprieteChoisie.nom }
      : {
          libelle: saisie.chemin ?? saisie.propriete ?? "",
          nom: proprieteAbsente !== null ? ABSENTE_DU_PORTAIL : undefined,
        };

  return (
    <div className="grid gap-2">
      {choisie && (
        <Field libelle="Donnée">
          {(id) => (
            <button
              ref={bouton}
              id={id}
              type="button"
              aria-label={`Donnée : ${resume.libelle}${resume.nom ? ` (${resume.nom})` : ""}`}
              aria-haspopup="listbox"
              aria-expanded={listeVisible}
              aria-controls={listeVisible ? idListe : undefined}
              onClick={() => (listeVisible ? replier() : ouvrir())}
              onKeyDown={clavierZone}
              className="flex h-9 w-full items-center gap-3 rounded-md border border-line bg-surface px-3 text-left text-sm text-ink hover:border-accent focus:border-accent"
            >
              <span className="min-w-0 flex-1 truncate font-medium">{resume.libelle}</span>
              {resume.nom && (
                <span className="shrink-0 font-mono text-xs text-muted">{resume.nom}</span>
              )}
              <IconeChevron
                className={`shrink-0 text-muted transition-transform ${
                  listeVisible ? "-rotate-90" : "rotate-90"
                }`}
              />
            </button>
          )}
        </Field>
      )}
      {listeVisible && (
        <div className="grid gap-2" onKeyDown={clavierZone}>
          <Field
            libelle={choisie ? "Rechercher une autre donnée" : "Donnée"}
            invisible={choisie}
          >
            {(id) => (
              <Input
                ref={champRecherche}
                id={id}
                type="search"
                value={recherche}
                autoComplete="off"
                placeholder={
                  hubspot ? "Rechercher une donnée ou une propriété" : "Rechercher une donnée"
                }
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
              <GroupeOptions
                titre={hubspot ? "Données préparées" : null}
                nombre={sourcesVisibles.length}
                ouvert={groupeOuvert("sources")}
                onBasculer={() => basculerGroupe("sources")}
              >
                {sourcesVisibles.map((source) => (
                  <OptionDonnee
                    key={source.chemin}
                    choisie={saisie.propriete === null && saisie.chemin === source.chemin}
                    onChoisir={() => choisirSource(source.chemin)}
                    libelle={sansProvenance(source.libelle, libelleProvenance)}
                  />
                ))}
              </GroupeOptions>
            )}
            {groupeProprietes && (
              <GroupeOptions
                titre="Propriétés HubSpot"
                nombre={
                  chargementProprietes
                    ? null
                    : proprietesVisibles.length + (proprieteAbsente !== null ? 1 : 0)
                }
                ouvert={groupeOuvert("proprietes")}
                onBasculer={() => basculerGroupe("proprietes")}
              >
                {proprieteAbsente !== null && (
                  <OptionDonnee
                    choisie
                    onChoisir={replier}
                    libelle={proprieteAbsente}
                    nom={ABSENTE_DU_PORTAIL}
                  />
                )}
                {proprietesVisibles.map((propriete) => (
                  <OptionDonnee
                    key={propriete.nom}
                    choisie={saisie.propriete === propriete.nom}
                    onChoisir={() => choisirPropriete(propriete)}
                    libelle={propriete.libelle}
                    nom={propriete.nom}
                  />
                ))}
                {chargementProprietes && (
                  <p className="px-3 py-2 text-sm text-muted">Chargement des propriétés…</p>
                )}
              </GroupeOptions>
            )}
            {rien && (
              <p className="px-3 py-2 text-sm text-muted">
                {enRecherche
                  ? `Aucune donnée ne correspond à « ${termes} ».`
                  : "Aucune donnée ne correspond."}
              </p>
            )}
          </div>
        </div>
      )}
      {/* Hors de la liste repliable : HubSpot muet se voit même sur une balise rouverte. */}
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

/** Un groupe titré se replie d'un clic sur son titre ; sans titre, il reste ouvert. */
function GroupeOptions({
  titre,
  nombre,
  ouvert,
  onBasculer,
  children,
}: {
  titre: string | null;
  /** Options du groupe, en regard du titre ; `null` tant qu'elles se chargent. */
  nombre: number | null;
  ouvert: boolean;
  onBasculer: () => void;
  children: ReactNode;
}) {
  const idTitre = useId();
  return (
    <div role="group" aria-labelledby={titre ? idTitre : undefined}>
      {titre && (
        <button
          id={idTitre}
          type="button"
          data-titre-groupe
          aria-expanded={ouvert}
          onClick={onBasculer}
          className="sticky top-0 flex w-full items-center gap-1.5 border-b border-line bg-canvas px-3 py-1.5 text-left text-xs font-medium text-muted hover:text-ink focus:text-ink focus-visible:-outline-offset-2"
        >
          <IconeChevron
            taille={12}
            className={`shrink-0 transition-transform ${ouvert ? "rotate-90" : ""}`}
          />
          <span className="flex-1">{titre}</span>
          {nombre !== null && <span className="tabular-nums">{nombre}</span>}
        </button>
      )}
      {(ouvert || !titre) && children}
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
      className={`flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm focus:bg-canvas focus-visible:-outline-offset-2 ${
        choisie ? "bg-accent/10 font-medium text-accent-fort" : "text-ink hover:bg-canvas"
      }`}
    >
      <span className="w-4 shrink-0">{choisie && <IconeCoche taille={14} />}</span>
      <span className="min-w-0 flex-1 truncate">{libelle}</span>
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
