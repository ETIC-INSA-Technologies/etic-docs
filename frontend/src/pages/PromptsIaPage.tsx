import { useId, useState } from "react";
import {
  Button,
  ConfirmDialog,
  ErrorBanner,
  FieldError,
  QueryBoundary,
  SaveBar,
  SectionCard,
  SkeletonCard,
  StatusBadge,
  Textarea,
  UnsavedChangesDialog,
} from "@etic-insa/ui";
import { useEnregistrementParCle } from "../hooks/useEnregistrementParCle";
import { useGardeNavigation } from "../hooks/useGardeNavigation";
import {
  useEnregistrerPromptIa,
  usePromptsIa,
  useReinitialiserPromptIa,
} from "../hooks/usePromptsIa";
import { refusChamp, saisieRefusee } from "../lib/erreurs";
import type { PromptIA } from "../types/api";

const TEXTE_VIDE = "Le texte ne peut pas être vide.";

/**
 * Textes envoyés à l'IA, une section par analyse. Chacun vaut son texte par défaut tant qu'il
 * n'est pas modifié, et se rétablit seul. Comme les autres onglets des paramètres, la page est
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
  const reinitialisation = useReinitialiserPromptIa();
  const [saisies, setSaisies] = useState<Record<string, string>>({});
  const { refus, panne, enCours, enregistre, enregistrer: envoyer, ...suivi } =
    useEnregistrementParCle<string>();
  const [aRetablir, setARetablir] = useState<PromptIA | null>(null);

  const groupes = [...new Set(prompts.map((prompt) => prompt.groupe))];
  const saisie = (prompt: PromptIA) => saisies[prompt.cle] ?? prompt.valeur;
  const modifies = prompts.filter((prompt) => saisie(prompt) !== prompt.valeur);
  const videDe = (prompt: PromptIA) => saisie(prompt) !== prompt.valeur && saisie(prompt).trim() === "";
  const vide = modifies.some(videDe);
  const modifie = modifies.length > 0;
  const blocage = useGardeNavigation(modifie);

  const sansSaisie = (cle: string) => setSaisies(({ [cle]: _oublie, ...reste }) => reste);

  function oublier(cle: string) {
    sansSaisie(cle);
    suivi.oublierRefus(cle);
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
                      onSaisie={(suivant) => changer(prompt.cle, suivant)}
                      onRetablir={() => setARetablir(prompt)}
                    />
                  ))}
              </div>
            </SectionCard>
          ))}
        </fieldset>
        <ErrorBanner erreur={panne} />
        <SaveBar
          collante
          masqueeAuRepos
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
        />
      </form>

      <ConfirmDialog
        ouvert={aRetablir !== null}
        onOuvertChange={(ouvert) => {
          if (!ouvert) setARetablir(null);
        }}
        titre="Rétablir le texte par défaut"
        description={`Le texte modifié de « ${aRetablir?.libelle ?? ""} » sera remplacé par le texte par défaut.`}
        libelleConfirmer="Rétablir"
        destructif
        onConfirmer={async () => {
          if (!aRetablir) return;
          await reinitialisation.mutateAsync(aRetablir.cle);
          oublier(aRetablir.cle);
        }}
      >
        {aRetablir && saisie(aRetablir) !== aRetablir.valeur && (
          <p className="text-sm text-muted-foreground">La saisie non enregistrée sera aussi perdue.</p>
        )}
      </ConfirmDialog>

      <UnsavedChangesDialog
        blocage={blocage}
        description="Un prompt a été modifié et n'est pas enregistré. Si vous quittez la page, la saisie sera perdue."
      />
    </>
  );
}

/**
 * Un prompt : son nom, qui est le libellé du champ, sa description, puis son texte. « Rétablir
 * le défaut » n'apparaît que pour un texte modifié, en haut à droite.
 */
function ChampPrompt({
  prompt,
  saisie,
  erreur,
  onSaisie,
  onRetablir,
}: {
  prompt: PromptIA;
  saisie: string;
  erreur: string | null;
  onSaisie: (texte: string) => void;
  onRetablir: () => void;
}) {
  const id = useId();
  const idDescription = `${id}-description`;
  const idErreur = `${id}-erreur`;
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="flex min-w-0 flex-col gap-1">
          <h3 className="flex flex-wrap items-center gap-2 font-medium">
            <label htmlFor={id}>{prompt.libelle}</label>
            {prompt.modifie && <StatusBadge ton="info">Modifié</StatusBadge>}
          </h3>
          <p id={idDescription} className="text-sm text-muted-foreground">
            {prompt.description}
          </p>
        </div>
        {prompt.modifie && (
          <Button type="button" variant="outline" size="sm" onClick={onRetablir}>
            Rétablir le défaut
          </Button>
        )}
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
