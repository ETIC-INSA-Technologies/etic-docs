import {
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type RefObject,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  Button,
  ConfirmDialog,
  ErrorBanner,
  Field,
  FieldDescription,
  FieldTitle,
  FormField,
  FormSection,
  Input,
  InputGroup,
  InputGroupAddon,
  InputGroupInput,
  InputGroupText,
  QueryErrorBanner,
  SearchSelect,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
  SkeletonCard,
  Textarea,
  fermerSaufEnCours,
} from "@etic-insa/ui";
import {
  optionsProprietesHubSpot,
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
  type OuvertureBalise,
  type SaisieSource,
} from "../../lib/balises";
import { refusChamp } from "../../lib/erreurs";
import { FORMATS_BALISE, libelleFormat } from "../../lib/libelles";
import { ChampChoix } from "../ChampChoix";
import { Tiroir } from "../Tiroir";
import { BadgesTypes, typesDe, useTypesParId } from "./TypesBalise";
import type {
  Balise,
  FormatBalise,
  ProprieteHubSpot,
  SourcesBalises,
} from "../../types/api";

interface PropsTiroir {
  /** `null` : tiroir fermé. */
  ouverture: OuvertureBalise | null;
  onFermer: () => void;
  onEnregistree?: (balise: Balise) => void;
  /** Saisie modifiée ou non : la page retient une navigation qui la perdrait. Repasse à
   *  `false` avant `onFermer`, dans le même geste. */
  onModification?: (modifie: boolean) => void;
}

/**
 * Création ou modification d'une balise, dans un tiroir : on la règle sans quitter la page qui
 * l'emploie. Trois groupes, dans l'ordre où l'on pense une balise : sa clé, la donnée qu'elle
 * affiche (d'où vient l'information, puis laquelle), son format.
 *
 * Une saisie n'est jamais perdue sans qu'on l'ait voulu : fermer le tiroir modifié (Échap, voile,
 * croix, « Annuler ») demande confirmation, et rien ne se ferme pendant l'enregistrement.
 * Le catalogue des données doit être là avant le formulaire : c'est lui qui décompose la source
 * d'une balise rouverte (`phases[2].titre` → entrée et rang).
 */
export function TiroirBalise({
  ouverture,
  onFermer,
  onEnregistree,
  onModification,
}: PropsTiroir) {
  const sources = useSourcesBalises();
  const [enCours, setEnCours] = useState(false);
  const [modifie, setModifieLocal] = useState(false);
  const setModifie = useCallback(
    (valeur: boolean) => {
      setModifieLocal(valeur);
      onModification?.(valeur);
    },
    [onModification],
  );
  const [confirmation, setConfirmation] = useState(false);
  const premierChamp = useRef<HTMLInputElement>(null);

  function fermer() {
    setModifie(false);
    setConfirmation(false);
    onFermer();
  }

  const demanderFermeture = fermerSaufEnCours(enCours, (ouvert) => {
    if (ouvert) return;
    if (modifie) setConfirmation(true);
    else fermer();
  });

  return (
    <Tiroir
      element={ouverture && "absente" in ouverture ? ouverture.absente : ouverture}
      ouvert={ouverture !== null}
      onOuvertChange={demanderFermeture}
      largeur="lg"
      absent={{
        titre: "Balise introuvable",
        message: "Cette balise n'existe pas",
        description: "Elle a pu être supprimée, ou le lien est erroné.",
      }}
      // Le focus va au titre, premier champ, et non à la croix ; tant que le catalogue des
      // données se lit, le formulaire n'est pas là : comportement par défaut. Au toucher
      // aussi : le clavier virtuel couvrirait la moitié du formulaire à peine ouvert.
      initialFocus={(geste) => (geste === "touch" ? true : (premierChamp.current ?? true))}
    >
      {(ouverte) => {
        const balise = "balise" in ouverte ? ouverte.balise : null;
        const cleCreation = "cle" in ouverte ? ouverte.cle : "";
        return (
          <>
            <SheetHeader>
              <SheetTitle>{balise ? balise.titre : "Nouvelle balise"}</SheetTitle>
              <SheetDescription className="sr-only">
                {balise ? "Modifier la balise" : "Créer une balise"}
              </SheetDescription>
            </SheetHeader>
            {!sources.data ? (
              <div className="flex flex-col gap-4 px-4">
                {sources.isError ? (
                  <QueryErrorBanner requete={sources} />
                ) : (
                  <SkeletonCard lignes={4} />
                )}
              </div>
            ) : (
              <FormulaireBalise
                // Une autre balise (ou une autre création) repart d'un formulaire neuf.
                key={balise ? `balise-${balise.id}` : `creation-${cleCreation}`}
                balise={balise}
                cleInitiale={balise ? undefined : cleCreation}
                sources={sources.data}
                premierChamp={premierChamp}
                onModification={setModifie}
                onEnCours={setEnCours}
                onAnnuler={() => demanderFermeture(false)}
                onEnregistree={(enregistree) => {
                  onEnregistree?.(enregistree);
                  fermer();
                }}
              />
            )}
            {/* Dans le tiroir : un dialogue imbriqué, que le tiroir ne prend pas pour un clic
                au dehors. */}
            <ConfirmDialog
              ouvert={confirmation}
              onOuvertChange={setConfirmation}
              titre="Modifications non enregistrées"
              description="La balise n'est pas enregistrée. Si vous fermez, la saisie sera perdue."
              libelleConfirmer="Fermer sans enregistrer"
              libelleAnnuler="Continuer la saisie"
              onConfirmer={fermer}
            />
          </>
        );
      }}
    </Tiroir>
  );
}

/** Une donnée proposée : préparée par ETIC Docs, ou propriété du portail HubSpot. */
interface OptionDonnee {
  id: string;
  libelle: string;
  chemin: string | null;
  /** Nom interne d'une propriété du portail. */
  nom: string | null;
  propriete?: ProprieteHubSpot;
  /** Propriété d'une balise rouverte que le portail ne sert plus. */
  absente?: boolean;
}

function FormulaireBalise({
  balise,
  cleInitiale,
  sources,
  premierChamp,
  onModification,
  onEnCours,
  onAnnuler,
  onEnregistree,
}: {
  balise: Balise | null;
  cleInitiale?: string;
  sources: SourcesBalises;
  premierChamp: RefObject<HTMLInputElement | null>;
  onModification: (modifie: boolean) => void;
  onEnCours: (enCours: boolean) => void;
  onAnnuler: () => void;
  onEnregistree: (balise: Balise) => void;
}) {
  const idFormulaire = useId();
  const catalogue = sources.sources;
  const creation = useCreerBalise();
  const modification = useModifierBalise();
  const mutation = balise ? modification : creation;

  const initiale = useMemo(
    () => ({
      cle: balise?.cle ?? cleInitiale ?? "",
      titre: balise?.titre ?? "",
      description: balise?.description ?? "",
      saisie: balise
        ? decomposerSource(balise, catalogue)
        : ({ provenance: null, propriete: null, chemin: null, rang: "" } as SaisieSource),
      format: balise?.format ?? ("texte" as FormatBalise),
    }),
    [balise, cleInitiale, catalogue],
  );
  const [cle, setCle] = useState(initiale.cle);
  const [titre, setTitre] = useState(initiale.titre);
  const [description, setDescription] = useState(initiale.description);
  const [saisie, setSaisie] = useState<SaisieSource>(initiale.saisie);
  const [format, setFormat] = useState<FormatBalise>(initiale.format);
  // Le format d'une balise rouverte a été choisi ; à la création, il suit la donnée tant que
  // le membre n'y touche pas.
  const [formatChoisi, setFormatChoisi] = useState(balise !== null);

  const provenance = sources.provenances.find((element) => element.cle === saisie.provenance);
  const proprietes = useProprietesHubSpot(provenance?.hubspot ? provenance.cle : null);
  const admis = formatsAdmis(saisie, catalogue, sources.formats_propriete);
  const entree = entreeCatalogue(saisie.chemin, catalogue);
  const source = composerSource(saisie);
  const optionsProvenance = sources.provenances.map((element) => ({
    valeur: element.cle,
    libelle: element.libelle,
  }));
  const optionsFormat = (admis.length > 0 ? admis : FORMATS_BALISE).map((element) => ({
    valeur: element,
    libelle: libelleFormat(element),
  }));

  const modifie =
    cle !== initiale.cle ||
    titre !== initiale.titre ||
    description !== initiale.description ||
    format !== initiale.format ||
    source !== composerSource(initiale.saisie) ||
    saisie.provenance !== initiale.saisie.provenance;

  useEffect(() => onModification(modifie), [modifie, onModification]);

  const erreur = mutation.error;
  const refusCle = refusChamp(erreur, "cle");
  const refusTitre = refusChamp(erreur, "titre");
  const refusSource = refusChamp(erreur, "source");
  const refusFormat = refusChamp(erreur, "format");
  const bandeau =
    erreur && !refusCle && !refusTitre && !refusSource && !refusFormat ? erreur : null;
  const complete = source !== null && cle.trim() !== "" && titre.trim() !== "";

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

  async function enregistrer(evenement: FormEvent) {
    evenement.preventDefault();
    if (!complete || source === null || mutation.isPending) return;
    const corps = {
      cle: cle.trim(),
      titre: titre.trim(),
      description: description.trim() || null,
      source,
      format,
    };
    onEnCours(true);
    try {
      const enregistree = balise
        ? await modification.mutateAsync({ id: balise.id, corps })
        : await creation.mutateAsync(corps);
      onEnCours(false);
      onEnregistree(enregistree);
    } catch {
      // Le refus s'affiche sous le champ qu'il vise, ou en bandeau.
      onEnCours(false);
    }
  }

  return (
    <>
      <form
        id={idFormulaire}
        onSubmit={(e) => void enregistrer(e)}
        noValidate
        className="flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto px-4"
      >
        <ErrorBanner erreur={bandeau} />
        <fieldset disabled={mutation.isPending} className="contents">
          {/* Sans titres de section : ils n'auraient couvert qu'une partie des champs, et
              « Donnée » ou « Format » répéteraient le libellé du champ qu'ils annoncent. */}
          <FormSection>
            <FormField libelle="Titre" obligatoire erreur={refusTitre ?? undefined}>
              <Input
                // Le focus d'ouverture du tiroir (`initialFocus`) : le premier champ.
                ref={premierChamp}
                value={titre}
                autoComplete="off"
                maxLength={200}
                onChange={(e) => {
                  effacerRefus();
                  setTitre(e.target.value);
                }}
              />
            </FormField>
            <FormField libelle="Clé" obligatoire erreur={refusCle ?? undefined}>
              <InputGroup>
                <InputGroupAddon>
                  <InputGroupText className="font-mono">{"{{"}</InputGroupText>
                </InputGroupAddon>
                <InputGroupInput
                  value={cle}
                  autoComplete="off"
                  spellCheck={false}
                  maxLength={100}
                  className="font-mono"
                  onChange={(e) => {
                    effacerRefus();
                    setCle(nettoyerCle(e.target.value));
                  }}
                />
                <InputGroupAddon align="inline-end">
                  <InputGroupText className="font-mono">{"}}"}</InputGroupText>
                </InputGroupAddon>
              </InputGroup>
            </FormField>
            <FormField libelle="Description">
              <Textarea
                value={description}
                maxLength={1000}
                rows={2}
                onChange={(e) => {
                  effacerRefus();
                  setDescription(e.target.value);
                }}
              />
            </FormField>

            <ChampChoix
              libelle="Provenance"
              obligatoire
              options={optionsProvenance}
              valeur={saisie.provenance}
              placeholder="Choisir…"
              onChange={(provenance) =>
                changerSource({ provenance, propriete: null, chemin: null, rang: "" })
              }
            />

            {saisie.provenance !== null && (
              <ChampDonnee
                // Une autre provenance repart d'une recherche vide.
                key={saisie.provenance}
                saisie={saisie}
                sources={sources}
                libelleProvenance={provenance?.libelle ?? ""}
                hubspot={provenance?.hubspot ?? false}
                proprietes={proprietes}
                erreur={refusSource}
                onChoisir={(option) =>
                  option === null
                    ? changerSource({ ...saisie, propriete: null, chemin: null, rang: "" })
                    : option.chemin !== null
                      ? changerSource({ ...saisie, propriete: null, chemin: option.chemin, rang: "" })
                      : changerSource(
                          { ...saisie, propriete: option.nom, chemin: null, rang: "" },
                          option.propriete,
                        )
                }
                onSaisirPropriete={(nom) =>
                  changerSource({ ...saisie, propriete: nom, chemin: null, rang: "" })
                }
              />
            )}

            {entree?.indexable && (
              <FormField
                libelle="Rang"
                description="Vide&nbsp;: toute la liste."
                erreur={rangValide(saisie.rang) ? undefined : "Un entier à partir de 1."}
              >
                <Input
                  value={saisie.rang}
                  inputMode="numeric"
                  autoComplete="off"
                  placeholder="Toute la liste"
                  className="max-w-40"
                  onChange={(e) => changerSource({ ...saisie, rang: e.target.value })}
                />
              </FormField>
            )}

            <ChampChoix
              libelle="Format"
              erreur={refusFormat}
              options={optionsFormat}
              valeur={format}
              desactive={admis.length === 0}
              onChange={(choisi) => {
                effacerRefus();
                setFormat(choisi);
                setFormatChoisi(true);
              }}
            />

            {/* La liste les tait au téléphone : ils se lisent ici. */}
            {balise && <TypesEmployeurs balise={balise} />}
          </FormSection>
        </fieldset>
      </form>
      <SheetFooter className="flex-row justify-end border-t">
        <Button
          variant="outline"
          disabled={mutation.isPending}
          focusableWhenDisabled
          onClick={onAnnuler}
        >
          Annuler
        </Button>
        <Button
          type="submit"
          form={idFormulaire}
          enCours={mutation.isPending}
          disabled={!complete || !modifie}
          focusableWhenDisabled
        >
          {balise ? "Enregistrer" : "Créer"}
        </Button>
      </SheetFooter>
    </>
  );
}

/** Les types qui emploient la balise : ils se rattachent depuis la page de chaque type. */
function TypesEmployeurs({ balise }: { balise: Balise }) {
  const parId = useTypesParId();
  return (
    <Field>
      <FieldTitle>Types qui l'emploient</FieldTitle>
      {balise.types_document_ids.length === 0 ? (
        <FieldDescription>Aucun : elle ne remplit encore aucun document.</FieldDescription>
      ) : (
        <BadgesTypes types={typesDe(balise, parId)} />
      )}
    </Field>
  );
}

/** En regard d'une propriété retenue que le portail ne sert plus. */
const ABSENTE_DU_PORTAIL = "absente du portail";

/**
 * La donnée d'une provenance, cherchée au clavier : ses données préparées, puis, pour un objet
 * HubSpot, les propriétés du portail — souvent plusieurs centaines. La liste du portail est
 * attendue par la recherche (elle est en cache après la première lecture) ; si HubSpot ne la
 * sert pas, le nom interne de la propriété se saisit à la main, vérifié dans sa forme.
 */
function ChampDonnee({
  saisie,
  sources,
  libelleProvenance,
  hubspot,
  proprietes,
  erreur,
  onChoisir,
  onSaisirPropriete,
}: {
  saisie: SaisieSource;
  sources: SourcesBalises;
  /** Déjà choisie au-dessus : retirée du libellé des données qui la répètent. */
  libelleProvenance: string;
  hubspot: boolean;
  proprietes: ReturnType<typeof useProprietesHubSpot>;
  erreur: string | null;
  onChoisir: (option: OptionDonnee | null) => void;
  onSaisirPropriete: (nom: string) => void;
}) {
  const queryClient = useQueryClient();
  const catalogue = useMemo(
    () => sourcesDeProvenance(sources.sources, saisie.provenance),
    [sources.sources, saisie.provenance],
  );
  const optionSource = useCallback(
    (chemin: string, libelle: string): OptionDonnee => ({
      id: `donnee:${chemin}`,
      libelle: sansProvenance(libelle, libelleProvenance),
      chemin,
      nom: null,
    }),
    [libelleProvenance],
  );
  const optionPropriete = (propriete: ProprieteHubSpot): OptionDonnee => ({
    id: `propriete:${propriete.nom}`,
    libelle: propriete.libelle,
    chemin: null,
    nom: propriete.nom,
    propriete,
  });

  const rechercher = async (texte: string) => {
    const preparees = filtrerSources(catalogue, texte).map((source) =>
      optionSource(source.chemin, source.libelle),
    );
    if (!hubspot || saisie.provenance === null) return preparees;
    let duPortail: ProprieteHubSpot[] = [];
    try {
      duPortail = await queryClient.fetchQuery(optionsProprietesHubSpot(saisie.provenance));
    } catch {
      // HubSpot muet : la saisie libre, plus bas, prend le relais.
    }
    return [...preparees, ...filtrerProprietes(duPortail, texte).map(optionPropriete)];
  };

  // La donnée retenue, nommée même hors des résultats : le libellé du catalogue ou du portail,
  // sinon (portail pas encore lu, ou propriété qu'il ne sert plus) le nom tel quel.
  let valeur: OptionDonnee | null = null;
  if (saisie.chemin !== null) {
    const entree = entreeCatalogue(saisie.chemin, sources.sources);
    valeur = optionSource(saisie.chemin, entree?.libelle ?? saisie.chemin);
  } else if (saisie.propriete) {
    const connue = proprietes.data?.find((propriete) => propriete.nom === saisie.propriete);
    valeur = connue
      ? optionPropriete(connue)
      : {
          id: `propriete:${saisie.propriete}`,
          libelle: saisie.propriete,
          chemin: null,
          nom: saisie.propriete,
          absente: proprietes.data !== undefined,
        };
  }

  const saisieLibre = hubspot && proprietes.error !== null;
  const nom = (saisie.propriete ?? "").trim();

  return (
    <>
      <FormField libelle="Donnée" obligatoire erreur={erreur ?? undefined}>
        <SearchSelect<OptionDonnee>
          valeur={valeur}
          onValeurChange={onChoisir}
          rechercher={rechercher}
          delai={150}
          libelleElement={(option) =>
            option.absente ? `${option.libelle} (${ABSENTE_DU_PORTAIL})` : option.libelle
          }
          idElement={(option) => option.id}
          rendreOption={(option) => (
            <span className="flex w-full min-w-0 items-center gap-3">
              <span className="min-w-0 flex-1 truncate">{option.libelle}</span>
              {option.nom && (
                <span className="shrink-0 font-mono text-xs text-muted-foreground">
                  {option.nom}
                </span>
              )}
            </span>
          )}
          placeholder={hubspot ? "Rechercher une donnée ou une propriété" : "Rechercher une donnée"}
          vide="Aucune donnée ne correspond."
        />
      </FormField>
      {saisieLibre && proprietes.error && (
        <div className="flex flex-col gap-3 rounded-lg border p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-muted-foreground">
              {proprietes.error.serviceIndisponible
                ? "HubSpot ne répond pas."
                : proprietes.error.message}
            </p>
            <Button
              size="sm"
              variant="outline"
              enCours={proprietes.isFetching}
              onClick={() => void proprietes.refetch()}
            >
              Réessayer
            </Button>
          </div>
          <FormField
            libelle="Nom interne de la propriété"
            erreur={
              nom !== "" && !nomProprieteValide(nom)
                ? "Minuscules, chiffres et _, une lettre en tête."
                : undefined
            }
          >
            <Input
              value={saisie.propriete ?? ""}
              autoComplete="off"
              spellCheck={false}
              className="font-mono"
              onChange={(e) => onSaisirPropriete(e.target.value)}
            />
          </FormField>
        </div>
      )}
    </>
  );
}
