import { useId, useState } from "react";
import {
  ErrorBanner,
  FieldError,
  QueryBoundary,
  ResetButton,
  SaveBar,
  SectionCard,
  SkeletonCard,
  StatusBadge,
  Textarea,
  UnsavedChangesDialog,
} from "@etic-insa/ui";
import { useEnregistrementParCle } from "../hooks/useEnregistrementParCle";
import { useGardeNavigation } from "../hooks/useGardeNavigation";
import { useEnregistrerPromptIa, usePromptsIa } from "../hooks/usePromptsIa";
import { refusChamp, saisieRefusee } from "../lib/erreurs";
import { retourGeneralMasque } from "../lib/retourDefauts";
import type { PromptIA } from "../types/api";

const TEXTE_VIDE = "Le texte ne peut pas être vide.";

/**
 * Textes envoyés à l'IA, une section par analyse. Chacun vaut son texte par défaut tant qu'il
 * n'est pas modifié ; enregistré égal au défaut, il le suit de nouveau (le serveur supprime le
 * réglage). Comme les autres onglets des paramètres, la page est
 * un seul formulaire : « Enregistrer » écrit chaque texte modifié, l'un après l'autre, et un
 * refus s'affiche sous son champ. Une modification vaut pour la prochaine analyse lancée.
 */
export function PromptsIaPage() {
  const prompts = usePromptsIa();
  return (
    <div className="flex flex-col gap-6">
      <QueryBoundary requete={prompts} squelette={<SkeletonCard />} vide="Aucun prompt réglable">
        {(liste) => <Formulaire prompts={liste} />}
      </QueryBoundary>
    </div>
  );
}

function Formulaire({ prompts }: { prompts: PromptIA[] }) {
  const enregistrement = useEnregistrerPromptIa();
  const [saisies, setSaisies] = useState<Record<string, string>>({});
  const { refus, panne, enCours, enregistre, enregistrer: envoyer, ...suivi } =
    useEnregistrementParCle<string>();

  const groupes = [...new Set(prompts.map((prompt) => prompt.groupe))];
  const saisie = (prompt: PromptIA) => saisies[prompt.cle] ?? prompt.valeur;
  const modifies = prompts.filter((prompt) => saisie(prompt) !== prompt.valeur);
  const videDe = (prompt: PromptIA) => saisie(prompt) !== prompt.valeur && saisie(prompt).trim() === "";
  const vide = modifies.some(videDe);
  const modifie = modifies.length > 0;
  const blocage = useGardeNavigation(modifie);
  // Comme le serveur, qui compare au défaut aux espaces de bord près.
  const auDefaut = (prompt: PromptIA) => saisie(prompt).trim() === prompt.defaut.trim();
  const retourGeneralCache = retourGeneralMasque(prompts, auDefaut, (prompt) => !prompt.modifie);

  const sansSaisie = (cle: string) => setSaisies(({ [cle]: _oublie, ...reste }) => reste);

  /** Rétablir ne fait que remplir le champ : le texte par défaut part avec « Enregistrer ». */
  function retablir(liste: readonly PromptIA[]) {
    for (const prompt of liste) changer(prompt.cle, prompt.defaut);
  }

  function changer(cle: string, texte: string) {
    suivi.saisieChangee(cle);
    setSaisies((avant) => ({ ...avant, [cle]: texte }));
  }

  async function enregistrer() {
    if (!modifie || vide || enCours) return;
    await envoyer(
      modifies,
      async (prompt) => {
        await enregistrement.mutateAsync({ cle: prompt.cle, texte: saisie(prompt) });
        sansSaisie(prompt.cle);
      },
      (erreur) => {
        const motif = refusChamp(erreur, "texte");
        return motif !== null && saisieRefusee(erreur) ? motif : null;
      },
    );
  }

  return (
    <>
      <form
        className="flex flex-col gap-6"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void enregistrer();
        }}
      >
        <fieldset disabled={enCours} className="contents">
          {groupes.map((groupe) => (
            <SectionCard key={groupe} titre={groupe}>
              <div className="flex flex-col gap-8">
                {prompts
                  .filter((prompt) => prompt.groupe === groupe)
                  .map((prompt) => (
                    <ChampPrompt
                      key={prompt.cle}
                      prompt={prompt}
                      saisie={saisie(prompt)}
                      erreur={videDe(prompt) ? TEXTE_VIDE : (refus[prompt.cle] ?? null)}
                      auDefaut={auDefaut(prompt)}
                      onSaisie={(suivant) => changer(prompt.cle, suivant)}
                      onRetablir={() => retablir([prompt])}
                    />
                  ))}
              </div>
            </SectionCard>
          ))}
        </fieldset>
        <ErrorBanner erreur={panne} />
        <SaveBar
          collante
          // Au repos, la barre ne reste que pour offrir le ↶ général.
          masqueeAuRepos={retourGeneralCache}
          modifie={modifie}
          enCours={enCours}
          desactive={!modifie || vide}
          enregistre={enregistre && !modifie}
          onAnnuler={
            modifie
              ? () => {
                  setSaisies({});
                  suivi.oublierTout();
                }
              : undefined
          }
          retablirDefauts={{
            // Seulement ce qui s'en écarte : un texte déjà au défaut garde son refus éventuel.
            onRetablir: () => retablir(prompts.filter((prompt) => !auDefaut(prompt))),
            masque: retourGeneralCache,
          }}
        />
      </form>

      <UnsavedChangesDialog
        blocage={blocage}
        description="Un prompt a été modifié et n'est pas enregistré. Si vous quittez la page, la saisie sera perdue."
      />
    </>
  );
}

/** Longueur du début de texte que cite l'infobulle du ↶ : un prompt entier n'y tiendrait pas. */
const LONGUEUR_EXTRAIT = 60;

/** Le début du texte par défaut, coupé entre deux mots. */
function extrait(texte: string): string {
  const ligne = texte.trim().replace(/\s+/g, " ");
  if (ligne.length <= LONGUEUR_EXTRAIT) return ligne;
  const coupure = ligne.lastIndexOf(" ", LONGUEUR_EXTRAIT);
  return `${ligne.slice(0, coupure > 0 ? coupure : LONGUEUR_EXTRAIT)}…`;
}

/**
 * Un prompt : son nom, qui est le libellé du champ, sa description, puis son texte. Le ↶, en
 * haut à droite, n'apparaît que pour un texte qui s'écarte du défaut.
 */
function ChampPrompt({
  prompt,
  saisie,
  erreur,
  auDefaut,
  onSaisie,
  onRetablir,
}: {
  prompt: PromptIA;
  saisie: string;
  erreur: string | null;
  auDefaut: boolean;
  onSaisie: (texte: string) => void;
  onRetablir: () => void;
}) {
  const id = useId();
  const idLibelle = `${id}-libelle`;
  const idDescription = `${id}-description`;
  const idErreur = `${id}-erreur`;
  return (
    <section className="flex flex-col gap-3">
      <div className="flex items-start justify-between gap-x-4">
        <div className="flex min-w-0 flex-col gap-1">
          <h3 className="flex flex-wrap items-center gap-2 font-medium">
            <label id={idLibelle} htmlFor={id}>
              {prompt.libelle}
            </label>
            {prompt.modifie && <StatusBadge ton="info">Modifié</StatusBadge>}
          </h3>
          <p id={idDescription} className="text-sm text-muted-foreground">
            {prompt.description}
          </p>
        </div>
        {/* Toujours rendu : l'ajouter pendant la frappe ferait perdre le focus au champ. */}
        <ResetButton
          valeur={extrait(prompt.defaut)}
          masque={auDefaut}
          libelleId={idLibelle}
          cible={id}
          onRetablir={onRetablir}
        />
      </div>
      <Textarea
        id={id}
        value={saisie}
        spellCheck={false}
        aria-describedby={erreur ? `${idDescription} ${idErreur}` : idDescription}
        aria-invalid={erreur ? true : undefined}
        // La zone suit son texte (`field-sizing`), dans des bornes raisonnables.
        className="max-h-[36rem] min-h-24 font-mono text-xs leading-relaxed"
        onChange={(e) => onSaisie(e.target.value)}
      />
      {/* Sans `role="alert"`, comme `FormField` : l'erreur est dans la description du champ. */}
      {erreur && (
        <FieldError id={idErreur} role={undefined}>
          {erreur}
        </FieldError>
      )}
    </section>
  );
}
