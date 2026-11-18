import { useId, type ReactNode } from "react";
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldError,
  FieldLabel,
  FormField,
  Input,
  InputGroup,
  InputGroupAddon,
  InputGroupButton,
  InputGroupInput,
  NO_AUTOFILL,
  ResetButton,
  SelectField,
  Spinner,
  StatusBadge,
  Switch,
  UnitInput,
} from "@etic-insa/ui";
import { useEssayerCanalAlertes, useModelesIa } from "../../hooks/useParametres";
import { messageErreur } from "../../lib/erreurs";
import {
  EFFORTS_IA,
  canalSlackValide,
  normaliserCanalSlack,
  LONGUEUR_MAX_CLE_API,
  adressePresidentDepuisValeur,
  apercuSecret,
  secretARessaisir,
} from "../../lib/parametres";
import type { Parametre, ReglageParametre } from "../../types/api";
import {
  defautAffiche,
  effortEnregistre,
  defautNombre,
  valeurInexploitable,
  texteEnregistre,
  type ReglageNombre,
  type SaisieAdresse,
} from "./reglages";

/** L'erreur d'un champ : la saisie d'abord (tant qu'elle est fautive, rien n'est parti), puis
 *  le refus du serveur, en lignes. */
export type ErreurReglage = string | string[] | null;

/** Le ↶ d'un réglage qui a un défaut : toujours rendu (l'ajouter pendant la frappe ferait
 *  perdre le focus au champ), masqué tant que la saisie vaut le défaut. */
function retour(valeur: string, auDefaut: boolean, onRetablir: () => void) {
  return <ResetButton valeur={valeur} masque={auDefaut} onRetablir={onRetablir} />;
}

/** La place du ↶ (bouton `icon-sm`) pour un champ qui n'en a pas : tous les champs de la page
 *  s'arrêtent au même bord. */
const PLACE_DU_RETOUR = <span aria-hidden className="size-7 shrink-0" />;

/** Un réglage chiffré, avec son unité dans le champ. */
export function ChampNombre({
  reglage,
  regle,
  texte,
  parametre,
  auDefaut,
  erreur,
  onChange,
}: {
  reglage: ReglageNombre;
  /** Ce que le registre du serveur en dit : défaut (`null` : ni défaut, ni ↶), bornes. */
  regle: ReglageParametre;
  texte: string;
  parametre: Parametre | undefined;
  /** La saisie vaut le défaut : le ↶ est masqué. */
  auDefaut: boolean;
  erreur: ErreurReglage;
  onChange: (texte: string) => void;
}) {
  // Une valeur enregistrée inexploitable laisse le champ vide : le dire, plutôt que de faire
  // croire à un réglage absent. Le serveur refuse cette écriture ; il n'en subsiste qu'une
  // posée hors de l'API, qu'il ignore. Sans réglage, le champ montre le défaut du serveur.
  const inexploitable = parametre !== undefined && valeurInexploitable(regle, parametre.valeur);
  const defaut = defautNombre(regle);
  return (
    <FormField
      libelle={reglage.libelle}
      description={inexploitable ? reglage.indiceInexploitable : undefined}
      erreur={erreur}
      action={
        defaut === null
          ? undefined
          : retour(defautAffiche(reglage, defaut), auDefaut, () => onChange(reglage.depuis(defaut)))
      }
    >
      <UnitInput
        unite={reglage.unite.pluriel}
        value={texte}
        inputMode={reglage.inputMode}
        onChange={(e) => onChange(e.target.value)}
      />
    </FormField>
  );
}

/** Canal Slack des alertes : son identifiant, vide pour couper les alertes. Le bouton d'essai
 *  poste un message dans le canal saisi, même pas encore enregistré.
 *
 *  Il occupe les deux colonnes de la grille des cartes (`gap-5`), pour que son aide tienne sur
 *  une ligne ; la ligne du champ, elle, n'a que la largeur de la première (moitié de la ligne
 *  moins la demi-gouttière), comme le modèle. */
export function ChampCanal({
  texte,
  erreur,
  onChange,
}: {
  texte: string;
  erreur: ErreurReglage;
  onChange: (texte: string) => void;
}) {
  const essai = useEssayerCanalAlertes();
  const canal = normaliserCanalSlack(texte);
  // Le résultat d'un essai ne vaut que pour le canal essayé ; un essai en cours se laisse finir.
  const issue = essai.variables === canal ? essai : undefined;
  return (
    <div className="flex flex-col gap-3 sm:col-span-2">
      <FormField
        libelle="Canal des alertes"
        description="Identifiant du canal (C0123ABCD…), dans ses détails sur Slack. Vide&nbsp;: aucune alerte."
        erreur={erreur}
        className="sm:[&>[data-slot=form-field-ligne]]:w-[calc(50%-0.625rem)]"
        action={PLACE_DU_RETOUR}
      >
        {/* Le bouton d'essai dans le champ, toujours rendu : l'ajouter pendant la frappe ferait
            perdre le focus au champ. */}
        <InputGroup>
          <InputGroupInput
            value={texte}
            {...NO_AUTOFILL}
            spellCheck={false}
            onChange={(e) => onChange(e.target.value)}
          />
          <InputGroupAddon align="inline-end">
            <span role="status">
              {issue?.isSuccess && <StatusBadge ton="success">Message envoyé</StatusBadge>}
            </span>
            <InputGroupButton
              variant="secondary"
              title="Envoyer un message d'essai dans ce canal"
              disabled={canal === "" || !canalSlackValide(canal) || essai.isPending}
              onClick={() => essai.mutate(canal)}
            >
              {essai.isPending && <Spinner />}
              Tester
            </InputGroupButton>
          </InputGroupAddon>
        </InputGroup>
      </FormField>
      {issue?.isError && (
        <p role="alert" className="text-sm text-destructive">
          {messageErreur(issue.error)}
        </p>
      )}
    </div>
  );
}

/**
 * Clé API du fournisseur d'IA — **écriture seule** (NFR-02). L'API n'en rend qu'un aperçu,
 * affiché comme un état ; le champ part toujours vide et ce qu'on y écrit REMPLACE la clé
 * enregistrée. Renvoyer l'aperçu effacerait la clé par sa propre représentation (le serveur
 * refuse d'ailleurs cette écriture, 422).
 */
export function ChampCleApi({
  texte,
  parametre,
  erreur,
  onChange,
}: {
  texte: string;
  parametre: Parametre | undefined;
  erreur: ErreurReglage;
  onChange: (texte: string) => void;
}) {
  const apercu = apercuSecret(parametre?.valeur);
  const absente = parametre === undefined;
  const aRessaisir = !absente && secretARessaisir(parametre.valeur);
  return (
    <FormField
      libelle={absente ? "Clé API" : "Remplacer la clé API"}
      description={
        <span className="flex flex-wrap items-center gap-2">
          {absente || aRessaisir ? (
            <>
              <StatusBadge ton="warning">
                {absente ? "Aucune clé enregistrée" : "Clé à ressaisir"}
              </StatusBadge>
              Sans clé, l'analyse ne peut pas être lancée.
            </>
          ) : (
            <>
              <StatusBadge ton="success">Clé enregistrée</StatusBadge>
              {apercu && <code className="font-mono">{apercu}</code>}
            </>
          )}
        </span>
      }
      erreur={erreur}
      action={PLACE_DU_RETOUR}
    >
      <Input
        // Écriture seule : le champ ne porte JAMAIS la valeur enregistrée, et le navigateur
        // n'a rien à préremplir ici.
        type="password"
        value={texte}
        maxLength={LONGUEUR_MAX_CLE_API}
        {...NO_AUTOFILL}
        spellCheck={false}
        placeholder="Coller la clé API Claude"
        onChange={(e) => onChange(e.target.value)}
      />
    </FormField>
  );
}

/**
 * Modèle de l'analyse : choisi dans la liste que le fournisseur rend pour la clé enregistrée.
 * Sans cette liste — pas de clé, clé refusée, fournisseur injoignable —, l'identifiant se
 * saisit à la main. Sans clé lisible, la liste n'est pas demandée : le fournisseur la refuserait.
 */
export function ChampModele({
  texte,
  parametre,
  defaut,
  auDefaut,
  cleLisible,
  erreur,
  onChange,
}: {
  texte: string;
  parametre: Parametre | undefined;
  /** Le modèle par défaut du serveur ; `null` : ni défaut, ni ↶. */
  defaut: string | null;
  /** La saisie vaut le défaut : le ↶ est masqué. */
  auDefaut: boolean;
  /** Une clé API est enregistrée, et le serveur sait la lire. */
  cleLisible: boolean;
  erreur: ErreurReglage;
  onChange: (texte: string) => void;
}) {
  const modeles = useModelesIa(cleLisible);
  const saisieLibre = !cleLisible || modeles.isError;
  const enregistre = texteEnregistre(parametre);
  const description =
    parametre !== undefined && typeof parametre.valeur !== "string"
      ? "La valeur enregistrée n'est pas un modèle\xa0: elle est ignorée tant qu'elle n'est pas corrigée ici."
      : undefined;

  // Le modèle enregistré reste affiché même quand le fournisseur ne le propose plus : l'écran
  // dit ce qui est réglé. De même pour un identifiant saisi à la main avant que la liste
  // n'arrive : la liste montre ce qu'« Enregistrer » enverrait.
  const options = modeles.data ?? [];
  const horsListe = [...new Set([enregistre, texte])].filter(
    (valeur) => valeur !== "" && !options.some((modele) => modele.id === valeur),
  );
  // L'infobulle dit le modèle comme la liste le nomme, sinon par son identifiant.
  const action =
    defaut === null
      ? undefined
      : retour(options.find((modele) => modele.id === defaut)?.nom ?? defaut, auDefaut, () =>
          onChange(defaut),
        );

  if (saisieLibre) {
    return (
      <FormField libelle="Modèle" description={description} erreur={erreur} action={action}>
        <Input
          value={texte}
          {...NO_AUTOFILL}
          spellCheck={false}
          onChange={(e) => onChange(e.target.value)}
        />
      </FormField>
    );
  }

  const choix = [
    ...horsListe.map((valeur) => ({
      valeur,
      libelle: modeles.isPending ? valeur : `${valeur} (indisponible)`,
    })),
    ...options.map((modele) => ({ valeur: modele.id, libelle: modele.nom })),
  ];
  return (
    <SelectField
      libelle="Modèle"
      description={description}
      erreur={erreur}
      options={choix}
      // Une valeur enregistrée qui n'est pas un modèle : rien n'est présélectionné.
      valeur={texte || null}
      placeholder="Choisir un modèle"
      desactive={modeles.isPending}
      onValeurChange={onChange}
      action={action}
    />
  );
}

/** Effort de Claude : la profondeur de sa réflexion, donc la durée de l'analyse. */
export function ChampEffort({
  choix,
  parametre,
  defaut,
  auDefaut,
  erreur,
  onChange,
}: {
  choix: string;
  parametre: Parametre | undefined;
  /** L'effort par défaut du serveur ; `null` : ni défaut, ni ↶. */
  defaut: string | null;
  /** Le choix vaut le défaut : le ↶ est masqué. */
  auDefaut: boolean;
  erreur: ErreurReglage;
  onChange: (choix: string) => void;
}) {
  const inexploitable = parametre !== undefined && effortEnregistre(parametre) === null;
  const libelleDefaut = EFFORTS_IA.find((effort) => effort.valeur === defaut)?.court;
  return (
    <SelectField
      libelle="Effort"
      description={
        inexploitable
          ? "La valeur enregistrée n'est pas un effort admis\xa0: l'effort par défaut s'applique."
          : "Un effort plus élevé rend l'analyse plus lente, pas forcément plus juste."
      }
      erreur={erreur}
      options={EFFORTS_IA}
      valeur={choix || null}
      onValeurChange={onChange}
      action={
        defaut === null
          ? undefined
          : retour(libelleDefaut ?? defaut, auDefaut, () => onChange(defaut))
      }
    />
  );
}

/**
 * Adresse de signature du président : activée, sa demande de signature part à cette adresse,
 * toujours la même, au lieu de celle d'ETIC Members ; il signe toujours sous son nom. Désactivée,
 * la demande part à la sous-adresse `+signature` de celle d'ETIC Members. Le champ n'apparaît
 * qu'activé.
 */
export function ChampAdressePresident({
  saisie,
  parametre,
  erreur,
  onChange,
}: {
  saisie: SaisieAdresse;
  parametre: Parametre | undefined;
  erreur: ErreurReglage;
  onChange: (saisie: SaisieAdresse) => void;
}) {
  const id = useId();
  const inexploitable =
    parametre !== undefined && adressePresidentDepuisValeur(parametre.valeur) === null;
  const description: ReactNode = inexploitable
    ? "La valeur enregistrée est inexploitable\xa0: les demandes partent à l'adresse d'ETIC Members."
    : saisie.active
      ? undefined
      : "Les demandes du président partent à son adresse dans ETIC Members, avec +signature avant l'@.";

  return (
    <div className="flex flex-col gap-4 sm:col-span-2">
      <Field orientation="horizontal">
        <Switch
          id={id}
          checked={saisie.active}
          onCheckedChange={(active) => onChange({ ...saisie, active })}
        />
        <FieldContent>
          <FieldLabel htmlFor={id}>Adresse de signature fixe pour le président</FieldLabel>
          {description && <FieldDescription>{description}</FieldDescription>}
        </FieldContent>
      </Field>
      {saisie.active && (
        <FormField
          libelle="Adresse de signature"
          description="Les demandes du président partent à cette adresse."
          erreur={erreur}
        >
          <Input
            type="email"
            value={saisie.texte}
            {...NO_AUTOFILL}
            spellCheck={false}
            onChange={(e) => onChange({ ...saisie, texte: e.target.value })}
          />
        </FormField>
      )}
      {!saisie.active && erreur !== null && (
        // Un refus du serveur sur l'adresse désactivée : il reste visible.
        <FieldError errors={[erreur].flat().map((message) => ({ message }))} />
      )}
    </div>
  );
}
