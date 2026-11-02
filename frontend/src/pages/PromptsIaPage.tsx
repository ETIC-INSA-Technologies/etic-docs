import { useState } from "react";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card, CardBody, CardHeader } from "../components/Card";
import { ErrorState } from "../components/ErrorState";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Textarea, idErreur } from "../components/Field";
import { ModaleConfirmation } from "../components/ModaleConfirmation";
import { PageHeader } from "../components/PageHeader";
import { useBlocageNavigation } from "../hooks/useBlocageNavigation";
import {
  useEnregistrerPromptIa,
  usePromptsIa,
  useReinitialiserPromptIa,
} from "../hooks/usePromptsIa";
import { refusChamp } from "../lib/erreurs";
import type { PromptIA } from "../types/api";

/** Hauteur de la zone de saisie : le texte entier, dans des bornes raisonnables. */
function lignes(texte: string): number {
  return Math.min(30, Math.max(4, texte.split("\n").length + 1));
}

/**
 * Textes envoyés à l'IA, regroupés par analyse. Chacun vaut son texte par défaut
 * tant qu'il n'est pas modifié, et se rétablit individuellement. Une modification
 * vaut pour la prochaine analyse lancée.
 */
export function PromptsIaPage() {
  const prompts = usePromptsIa();

  return (
    <>
      <PageHeader
        titre="Prompts IA"
        description="Textes envoyés à l'IA par chaque analyse. Une modification vaut pour la prochaine analyse lancée."
      />
      <EtatRequete
        chargement={prompts.isPending}
        erreur={prompts.error}
        onReessayer={() => void prompts.refetch()}
        lignesSquelette={8}
      >
        {prompts.data && <Liste prompts={prompts.data} />}
      </EtatRequete>
    </>
  );
}

function Liste({ prompts }: { prompts: PromptIA[] }) {
  const [saisies, setSaisies] = useState<Record<string, string>>({});
  const groupes = [...new Set(prompts.map((prompt) => prompt.groupe))];
  const modifie = prompts.some(
    (prompt) => saisies[prompt.cle] !== undefined && saisies[prompt.cle] !== prompt.valeur,
  );

  useBlocageNavigation(
    modifie,
    "Un prompt a été modifié et n'est pas enregistré. Quitter cette page perdra la saisie.",
  );

  function oublier(cle: string) {
    setSaisies((avant) => Object.fromEntries(Object.entries(avant).filter(([c]) => c !== cle)));
  }

  return (
    <div className="grid gap-6">
      {groupes.map((groupe) => (
        <section key={groupe} className="grid gap-4">
          <h2 className="text-base font-semibold text-ink">{groupe}</h2>
          {prompts
            .filter((prompt) => prompt.groupe === groupe)
            .map((prompt) => (
              <CartePrompt
                key={prompt.cle}
                prompt={prompt}
                saisie={saisies[prompt.cle] ?? prompt.valeur}
                onSaisie={(texte) => setSaisies((avant) => ({ ...avant, [prompt.cle]: texte }))}
                onOublier={() => oublier(prompt.cle)}
              />
            ))}
        </section>
      ))}
    </div>
  );
}

function CartePrompt({
  prompt,
  saisie,
  onSaisie,
  onOublier,
}: {
  prompt: PromptIA;
  saisie: string;
  onSaisie: (texte: string) => void;
  onOublier: () => void;
}) {
  const enregistrement = useEnregistrerPromptIa();
  const reinitialisation = useReinitialiserPromptIa();
  const [confirmation, setConfirmation] = useState(false);

  const change = saisie !== prompt.valeur;
  const vide = saisie.trim() === "";
  // Une saisie modifiée depuis l'envoi n'est plus celle que le serveur a refusée.
  const refusee = enregistrement.variables?.texte === saisie;
  const erreurChamp = refusee ? refusChamp(enregistrement.error, "texte") : null;
  const erreur = vide ? "Le texte ne peut pas être vide." : (erreurChamp ?? undefined);
  const erreurGenerale = refusee && enregistrement.error && !erreurChamp;

  function enregistrer() {
    enregistrement.mutate({ cle: prompt.cle, texte: saisie }, { onSuccess: onOublier });
  }

  function reinitialiser() {
    reinitialisation.mutate(prompt.cle, {
      onSuccess: () => {
        onOublier();
        setConfirmation(false);
      },
    });
  }

  return (
    <Card>
      <CardHeader
        titre={
          <span className="flex flex-wrap items-center gap-2">
            {prompt.libelle}
            {prompt.modifie && <Badge ton="warn">Modifié</Badge>}
          </span>
        }
        description={prompt.description}
      />
      <CardBody className="grid gap-3">
        <Field libelle="Texte" erreur={erreur}>
          {(id) => (
            <Textarea
              id={id}
              value={saisie}
              rows={lignes(saisie)}
              spellCheck={false}
              // Figé pendant l'envoi : sa réussite efface la saisie, une frappe y serait perdue.
              readOnly={enregistrement.isPending}
              className="text-xs leading-relaxed"
              aria-invalid={erreur !== undefined || undefined}
              aria-describedby={erreur ? idErreur(id) : undefined}
              onChange={(e) => onSaisie(e.target.value)}
            />
          )}
        </Field>
        {erreurGenerale && <ErrorState erreur={enregistrement.error} compact />}
        <div className="flex flex-wrap justify-end gap-2">
          <Button
            variante="secondaire"
            disabled={!prompt.modifie || reinitialisation.isPending}
            onClick={() => setConfirmation(true)}
          >
            Rétablir le défaut
          </Button>
          <Button
            variante="secondaire"
            disabled={!change || enregistrement.isPending}
            onClick={onOublier}
          >
            Annuler
          </Button>
          <Button
            variante="primaire"
            disabled={!change || vide}
            occupe={enregistrement.isPending}
            onClick={enregistrer}
          >
            Enregistrer
          </Button>
        </div>
      </CardBody>
      {confirmation && (
        <ModaleConfirmation
          titre="Rétablir le texte par défaut"
          message={`Le texte modifié de « ${prompt.libelle} » sera remplacé par le texte par défaut.`}
          details={
            change ? (
              <p className="text-sm text-muted">La saisie non enregistrée sera aussi perdue.</p>
            ) : undefined
          }
          libelleConfirmer="Rétablir"
          occupe={reinitialisation.isPending}
          erreur={reinitialisation.error}
          onConfirmer={reinitialiser}
          onAnnuler={() => {
            reinitialisation.reset();
            setConfirmation(false);
          }}
        />
      )}
    </Card>
  );
}
