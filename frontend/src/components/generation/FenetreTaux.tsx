import { useState } from "react";
import { useIntervenants } from "../../hooks/useEtudes";
import { useConfirmerRetribution } from "../../hooks/useGeneration";
import { formaterNombre } from "../../lib/format";
import { tauxInhabituel, tauxSaisi } from "../../lib/generation";
import { libelleContact } from "../../lib/intervenants";
import type { FenetreRetribution, TauxRetribution } from "../../types/api";
import { Button } from "../Button";
import { ErrorState } from "../ErrorState";
import { Field, Input } from "../Field";

/** Le taux SERVI pour cette ligne, tel que le contrôle l'affiche : vide tant qu'aucun taux
 *  n'a été confirmé. C'est aussi la valeur à laquelle se compare la saisie pour dire si elle
 *  a changé — d'où une seule écriture, et non deux qui pourraient diverger. */
function texteTaux(ligne: TauxRetribution): string {
  return ligne.taux_pourcent === null || ligne.taux_pourcent === undefined
    ? ""
    : String(ligne.taux_pourcent);
}

/**
 * GEN-08 — la fenêtre de rétribution, un contrôle par intervenant, pré-remplie.
 *
 * Trois propriétés à ne pas perdre :
 *   • les SEUILS sont servis : un taux qui en sort avertit avec la phrase du serveur, et
 *     n'empêche jamais de confirmer — il est inhabituel, pas invalide ;
 *   • un intervenant OMIS garde le taux enregistré : seules les lignes renseignées partent,
 *     et la fenêtre ne remet pas à zéro ce qu'elle n'a pas montré ;
 *   • le taux est un entier de 0 à 100 réglé par pas de 1 %, pas une fraction : c'est ce que
 *     le contrôle envoie, et le JSON d'étude reçoit la fraction correspondante.
 */
export function FenetreTaux({
  etudeId,
  fenetre,
  onConfirme,
}: {
  etudeId: string;
  fenetre: FenetreRetribution;
  onConfirme: (fenetre: FenetreRetribution) => void;
}) {
  const confirmation = useConfirmerRetribution(etudeId);
  const connus = useIntervenants();
  const taux = fenetre.taux;
  // `null` tant que rien n'est saisi : les contrôles montrent alors la version du serveur et
  // suivent d'eux-mêmes une confirmation. Une saisie en cours, elle, n'est jamais écrasée.
  const [saisies, setSaisies] = useState<Record<string, string> | null>(null);
  const valeurs =
    saisies ??
    Object.fromEntries(taux.map((ligne) => [ligne.hubspot_contact_id, texteTaux(ligne)]));

  // Vide : l'intervenant garde son taux enregistré. Saisi mais hors de 0 à 100 ou non
  // entier : invalide, et rien ne part tant qu'il le reste.
  const invalide = (contactId: string) => {
    const valeur = valeurs[contactId] ?? "";
    return valeur.trim() !== "" && tauxSaisi(valeur) === null;
  };
  const unInvalide = taux.some((ligne) => invalide(ligne.hubspot_contact_id));
  const aEnvoyer = taux.flatMap((ligne) => {
    const valeur = tauxSaisi(valeurs[ligne.hubspot_contact_id] ?? "");
    return valeur === null
      ? []
      : [{ hubspot_contact_id: ligne.hubspot_contact_id, taux_pourcent: valeur }];
  });
  const modifie = taux.some(
    (ligne) => (valeurs[ligne.hubspot_contact_id] ?? "") !== texteTaux(ligne),
  );

  function confirmer() {
    confirmation.mutate(aEnvoyer, {
      onSuccess: (enregistree) => {
        // La saisie repart de la réponse du serveur, et l'aperçu est revérifié : une donnée
        // manquante « rétribution » disparaît alors d'elle-même de la liste.
        setSaisies(null);
        onConfirme(enregistree);
      },
    });
  }

  return (
    <div className="rounded-lg border border-line px-4 py-3">
      <p className="text-sm font-semibold text-ink">Rétribution des intervenants</p>
      <p className="mt-1 max-w-prose text-sm text-muted">
        Part du prix du JEH qui revient à chaque intervenant, en pourcentage entier.
      </p>

      {taux.length === 0 ? (
        <p className="mt-3 text-sm text-muted">
          Aucun intervenant n'est rattaché à cette étude : il n'y a pas de taux à fixer.
        </p>
      ) : (
        <>
          <ul className="mt-3 space-y-3">
            {taux.map((ligne) => {
              const valeur = valeurs[ligne.hubspot_contact_id] ?? "";
              const enErreur = invalide(ligne.hubspot_contact_id);
              const inhabituel = !enErreur && tauxInhabituel(tauxSaisi(valeur), fenetre);
              // Identifiant STABLE du message : il est posé hors du champ, et
              // l'`aria-describedby` de celui-ci doit le désigner exactement.
              const idMessage = `taux-${ligne.hubspot_contact_id}-message`;
              return (
                <li key={ligne.hubspot_contact_id} className="flex flex-wrap items-start gap-3">
                  <div className="w-28">
                    <Field
                      libelle={libelleContact(ligne.hubspot_contact_id, connus.data?.items)}
                    >
                      {(id) => (
                        <Input
                          id={id}
                          type="text"
                          inputMode="numeric"
                          value={valeur}
                          aria-invalid={enErreur || undefined}
                          aria-describedby={enErreur || inhabituel ? idMessage : undefined}
                          onChange={(e) =>
                            setSaisies({ ...valeurs, [ligne.hubspot_contact_id]: e.target.value })
                          }
                        />
                      )}
                    </Field>
                  </div>
                  <div className="min-w-0 flex-1 pt-5 text-sm">
                    <span className="text-muted">
                      {typeof ligne.nb_jeh === "number"
                        ? `${formaterNombre(ligne.nb_jeh)} JEH sur l'étude`
                        : "Aucune phase ne cite cette personne pour le moment."}
                    </span>
                    {enErreur ? (
                      <p id={idMessage} className="text-danger">
                        Saisissez un nombre entier de 0 à 100.
                      </p>
                    ) : inhabituel ? (
                      <p id={idMessage} className="text-warn">
                        {fenetre.message_inhabituel}
                      </p>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button
              taille="sm"
              variante="secondaire"
              disabled={aEnvoyer.length === 0 || !modifie || unInvalide}
              occupe={confirmation.isPending}
              onClick={confirmer}
            >
              Enregistrer les taux
            </Button>
            {modifie && (
              <Button taille="sm" variante="discret" onClick={() => setSaisies(null)}>
                Annuler
              </Button>
            )}
            {confirmation.isSuccess && !modifie && (
              <span className="text-xs text-ok">Taux enregistrés.</span>
            )}
          </div>
          {confirmation.error && (
            <div className="mt-3">
              <ErrorState erreur={confirmation.error} compact />
            </div>
          )}
        </>
      )}
    </div>
  );
}
