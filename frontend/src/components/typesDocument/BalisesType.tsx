import { useMemo, useState } from "react";
import {
  useBalises,
  useRemplacerBalises,
  useSourcesBalises,
} from "../../hooks/useTypesDocument";
import {
  clesAConfigurer,
  corpsBalises,
  formatApresChangementDeSource,
  formatsAdmis,
  grouperSources,
  memesBalises,
  saisieDepuisBalise,
  saisieVide,
  sourceDuCatalogue,
  sourcesProposables,
  type SaisieBalise,
} from "../../lib/balises";
import type { Groupe } from "../../lib/grouper";
import { libelleFormat } from "../../lib/libelles";
import { estTypeIntervenant } from "../../lib/typesDocument";
import type { FormatBalise, SourceBalise, TypeDocument } from "../../types/api";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { Card, CardBody, CardHeader } from "../Card";
import { ErrorState } from "../ErrorState";
import { EtatRequete } from "../EtatRequete";
import { Field, Input, Select } from "../Field";

/**
 * Balises d'un type : liste éditable et persistée, chacune avec sa SOURCE et son FORMAT
 * (ADM-03, GEN-02).
 *
 * La source n'est pas un chemin libre : c'est une entrée du catalogue servi par l'API, avec
 * son libellé lisible et les formats qu'elle admet. D'où une liste déroulante et non un
 * champ texte — une source hors catalogue est refusée à l'enregistrement, et la laisser
 * saisir ne ferait que reporter le refus. Le catalogue est nécessaire pour éditer : l'écran
 * attend donc qu'il soit là plutôt que de proposer un choix incomplet.
 *
 * Une balise SANS source est « à configurer » : le serveur l'accepte — c'est l'état de
 * toutes celles créées avant que les sources existent — mais aucun document de ce type ne se
 * génère tant qu'il en reste une. L'écran le dit en tête plutôt que de le laisser découvrir
 * à la première génération refusée.
 *
 * L'enregistrement est un remplacement INTÉGRAL de la liste : c'est le contrat, et il évite
 * les états intermédiaires incohérents entre deux appels.
 */
export function BalisesType({ type }: { type: TypeDocument }) {
  const balises = useBalises(type.id);
  const catalogue = useSourcesBalises();
  const remplacement = useRemplacerBalises(type.id);

  // GEN-07 — les données de l'intervenant n'existent que sur un document intervenant :
  // ailleurs, elles ne seraient jamais remplies.
  const documentIntervenant = estTypeIntervenant(type);
  // Le catalogue compte près de cent entrées et ne bouge pas d'une frappe à l'autre : filtrer
  // et regrouper à chaque caractère saisi reconstruirait toutes les options de toutes les
  // lignes. Le regroupement est celui de la PAGE, passé aux lignes — pas un par ligne.
  const proposables = useMemo(
    () => sourcesProposables(catalogue.data, { documentIntervenant }),
    [catalogue.data, documentIntervenant],
  );
  const groupes = useMemo(() => grouperSources(proposables), [proposables]);

  const lignesServeur = useMemo(
    () =>
      (balises.data ?? [])
        .slice()
        .sort((a, b) => a.ordre - b.ordre)
        .map((balise) => saisieDepuisBalise(balise, catalogue.data)),
    [balises.data, catalogue.data],
  );

  // `null` tant que rien n'est saisi : l'écran montre alors la version du serveur et suit
  // d'elle-même un enregistrement. Une saisie en cours, elle, n'est jamais écrasée.
  const [saisies, setSaisies] = useState<SaisieBalise[] | null>(null);
  const lignes = saisies ?? lignesServeur;
  // Comparaison des valeurs ANALYSÉES et non du texte saisi : le serveur rogne les espaces,
  // et « Enregistrer » ne doit pas rester actif sur une liste qu'il vient d'enregistrer.
  const modifie = !memesBalises(lignes, balises.data ?? []);
  const aConfigurer = clesAConfigurer(lignes);

  function modifierLigne(index: number, ligne: SaisieBalise) {
    setSaisies(lignes.map((actuelle, rang) => (rang === index ? ligne : actuelle)));
  }

  return (
    <Card>
      <CardHeader
        titre={`Balises du type ${type.code}`}
        description="Une balise s'écrit « {{clé}} » dans le template. Chacune porte la donnée qu'elle affiche et son format de rendu ; l'ordre des lignes est l'ordre d'affichage."
        actions={
          aConfigurer.length > 0 ? (
            <Badge ton="warn">
              {aConfigurer.length} balise{aConfigurer.length > 1 ? "s" : ""} à configurer
            </Badge>
          ) : undefined
        }
      />
      <CardBody>
        {/* Jamais d'état vide : la liste doit s'afficher même sans balise — c'est par
            « Ajouter une balise » qu'on crée la première. */}
        <EtatRequete
          chargement={balises.isPending || catalogue.isPending}
          erreur={balises.error ?? catalogue.error}
          onReessayer={() => {
            void balises.refetch();
            void catalogue.refetch();
          }}
          lignesSquelette={3}
        >
          <div className="space-y-3">
            {aConfigurer.length > 0 && (
              <p
                role="status"
                className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2 text-sm text-ink"
              >
                Aucun document de ce type ne peut être généré tant qu'une balise n'a pas de
                donnée associée : la génération refuse le document en les nommant.
              </p>
            )}

            {lignes.length === 0 ? (
              <p className="text-sm text-muted">
                Ce type n'a aucune balise : son template est copié tel quel à la génération.
              </p>
            ) : (
              <ul className="space-y-3">
                {lignes.map((ligne, index) => (
                  <li key={index}>
                    <LigneBalise
                      ligne={ligne}
                      groupes={groupes}
                      catalogue={catalogue.data}
                      onChanger={(nouvelle) => modifierLigne(index, nouvelle)}
                      onSupprimer={() =>
                        setSaisies(lignes.filter((_, rang) => rang !== index))
                      }
                    />
                  </li>
                ))}
              </ul>
            )}

            <div className="flex flex-wrap items-center gap-2">
              <Button
                variante="secondaire"
                taille="sm"
                onClick={() => setSaisies([...lignes, saisieVide()])}
              >
                Ajouter une balise
              </Button>
              <Button
                variante="primaire"
                taille="sm"
                disabled={!modifie || remplacement.isPending}
                onClick={() =>
                  remplacement.mutate(corpsBalises(lignes), { onSuccess: () => setSaisies(null) })
                }
              >
                {remplacement.isPending ? "Enregistrement…" : "Enregistrer les balises"}
              </Button>
              {modifie && (
                <Button variante="discret" taille="sm" onClick={() => setSaisies(null)}>
                  Annuler
                </Button>
              )}
              {remplacement.isSuccess && !modifie && (
                <span className="text-xs text-ok">Balises enregistrées.</span>
              )}
            </div>

            {remplacement.error && <ErrorState erreur={remplacement.error} compact />}
          </div>
        </EtatRequete>
      </CardBody>
    </Card>
  );
}

/**
 * Une balise en cours d'édition.
 *
 * Le rang n'apparaît que pour une donnée qui est une LISTE : il désigne alors un élément
 * précis, compté à partir de 1 — « phase 1 » est la première phase du document, quel que
 * soit son numéro. Laissé vide, la balise porte la liste entière, une ligne par élément.
 *
 * Le format suit la source : changer de donnée retient le format de celle-ci, sauf si celui
 * déjà choisi lui convient encore — le remplacer sans nécessité serait une surprise.
 */
function LigneBalise({
  ligne,
  groupes,
  catalogue,
  onChanger,
  onSupprimer,
}: {
  ligne: SaisieBalise;
  /** Sources proposables, déjà groupées par la page : les options sont les mêmes pour toutes
   *  les lignes, et les regrouper ici les reconstruirait à chaque frappe. */
  groupes: Groupe<SourceBalise>[];
  catalogue: SourceBalise[] | undefined;
  onChanger: (ligne: SaisieBalise) => void;
  onSupprimer: () => void;
}) {
  const source = sourceDuCatalogue(ligne.chemin, catalogue);
  // Une source enregistrée que le catalogue ne connaît pas reste affichée : la faire
  // disparaître du menu la remplacerait en silence à l'enregistrement suivant.
  const inconnue = ligne.chemin !== "" && source === undefined;
  const admis = formatsAdmis(ligne, catalogue);

  /** Chaque changement de source ou de rang revalide le format : c'est la source qui décide
   *  de ce qui a du sens, et un format devenu inadmissible serait refusé à l'écriture. */
  function changer(modifications: Partial<SaisieBalise>) {
    const suivante = { ...ligne, ...modifications };
    onChanger({ ...suivante, format: formatApresChangementDeSource(suivante, catalogue) });
  }

  return (
    <div className="rounded-md border border-line px-3 py-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field libelle="Clé" indice="Telle qu'elle est écrite dans le template, sans accolades.">
          {(id) => (
            <Input
              id={id}
              value={ligne.cle}
              maxLength={100}
              spellCheck={false}
              className="font-mono"
              onChange={(e) => onChanger({ ...ligne, cle: e.target.value })}
            />
          )}
        </Field>
        <Field libelle="Description" indice="Facultative : à quoi sert cette balise.">
          {(id) => (
            <Input
              id={id}
              value={ligne.description}
              maxLength={1000}
              onChange={(e) => onChanger({ ...ligne, description: e.target.value })}
            />
          )}
        </Field>
      </div>

      <div className="mt-3 grid gap-3 sm:grid-cols-[minmax(0,2fr)_5rem_minmax(0,1fr)]">
        <Field
          libelle="Donnée affichée"
          indice={
            inconnue
              ? "Cette donnée ne figure pas dans la liste : choisissez-en une, sinon l'enregistrement sera refusé."
              : source?.liste && ligne.rang.trim() === ""
                ? "Liste : une ligne par élément, dans le style du paragraphe où la balise est posée."
                : undefined
          }
        >
          {(id) => (
            <Select
              id={id}
              value={ligne.chemin}
              aria-invalid={inconnue || undefined}
              onChange={(e) => changer({ chemin: e.target.value, rang: "" })}
            >
              <option value="">À configurer…</option>
              {groupes.map((groupe) => (
                <optgroup key={groupe.cle} label={groupe.libelle}>
                  {groupe.elements.map((entree) => (
                    <option key={entree.chemin} value={entree.chemin}>
                      {entree.libelle}
                    </option>
                  ))}
                </optgroup>
              ))}
              {inconnue && <option value={ligne.chemin}>{ligne.chemin} (donnée inconnue)</option>}
            </Select>
          )}
        </Field>

        {/* Rang d'un élément de liste : laissé vide, la balise porte la liste entière. */}
        {source?.indexable ? (
          <Field libelle="Rang" indice="Vide : toute la liste.">
            {(id) => (
              <Input
                id={id}
                value={ligne.rang}
                inputMode="numeric"
                maxLength={3}
                placeholder="—"
                onChange={(e) => changer({ rang: e.target.value.replace(/\D/g, "") })}
              />
            )}
          </Field>
        ) : (
          <div aria-hidden="true" />
        )}

        <Field
          libelle="Format"
          indice={
            ligne.rang !== ""
              ? "Le format admis par un élément désigné est confirmé à l'enregistrement."
              : undefined
          }
        >
          {(id) => (
            <Select
              id={id}
              value={ligne.format}
              onChange={(e) => onChanger({ ...ligne, format: e.target.value as FormatBalise })}
            >
              {admis.map((format) => (
                <option key={format} value={format}>
                  {libelleFormat(format)}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>

      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        {ligne.chemin === "" ? (
          <Badge ton="warn">À configurer</Badge>
        ) : (
          <span className="font-mono text-xs text-muted">{ligne.chemin}</span>
        )}
        <Button variante="discret" taille="sm" onClick={onSupprimer}>
          Supprimer
        </Button>
      </div>
    </div>
  );
}
