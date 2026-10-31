import { useMemo, useState } from "react";
import { useBalises } from "../../hooks/useBalises";
import { useLibelleDonnee } from "../../hooks/useLibellesBalises";
import { useClesEcritesTemplates, useRemplacerBalisesType } from "../../hooks/useTypesDocument";
import { filtrerBalises } from "../../lib/balises";
import { templatesAComparer } from "../../lib/typesDocument";
import type { TypeDocument } from "../../types/api";
import { ModaleBalise } from "../balises/ModaleBalise";
import { ResumeSource } from "../balises/SourceBalise";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { Card } from "../Card";
import { EtatRequete } from "../EtatRequete";
import { ErrorState } from "../ErrorState";
import { Field, Input } from "../Field";
import { IconeCroix } from "../Icones";
import { Table, Td, Th, Tr } from "../Table";
import { ComparaisonTemplate } from "./ComparaisonTemplate";
import { ModaleAjoutBalises } from "./ModaleAjoutBalises";

/**
 * Balises qu'un type emploie. Elles se définissent une fois, dans le référentiel des balises ;
 * ici, on choisit seulement celles que les documents du type remplissent — par lots
 * (« Ajouter des balises »), ou d'après le template lui-même (« Comparer au template »), qui
 * dit ce qu'il écrit et que le type n'emploie pas encore. La liste peut être longue : elle se
 * filtre, triée par clé, et chaque ligne n'a qu'une commande, la retirer — refusée tant qu'un
 * template du type l'écrit. Les templates sont lus à l'ouverture de l'onglet : une balise
 * qu'aucun n'écrit est signalée.
 *
 * La sélection se lit sur le type (`balises_ids`), les définitions dans le référentiel, déjà
 * chargé pour l'ajout. Chaque ajout ou retrait est enregistré aussitôt.
 */
export function OngletBalises({ type }: { type: TypeDocument }) {
  const referentiel = useBalises();
  const remplacement = useRemplacerBalisesType(type.id);
  const [recherche, setRecherche] = useState("");
  const [ajoutOuvert, setAjoutOuvert] = useState(false);
  const [comparaisonOuverte, setComparaisonOuverte] = useState(false);
  // `undefined` : pas de création en cours ; une chaîne : la clé proposée (vide : aucune).
  const [creation, setCreation] = useState<string | undefined>(undefined);

  const employees = type.balises_ids;
  const balisesType = useMemo(() => {
    const ids = new Set(employees);
    return (referentiel.data ?? []).filter((balise) => ids.has(balise.id));
  }, [referentiel.data, employees]);
  const libelleDonnee = useLibelleDonnee(balisesType);
  const lignes = filtrerBalises(balisesType, { recherche, provenance: null }, libelleDonnee).sort(
    (a, b) => a.cle.localeCompare(b.cle, "fr-FR"),
  );
  // Une balise écrite dans un template ne se retire pas (le serveur le refuse) ; une balise
  // qu'aucun ne l'écrit est signalée. `undefined` : on ne sait pas encore, rien n'est dit.
  const ecrites = useClesEcritesTemplates(type);
  // Les balises du type valent pour tous ses templates : le sien et ceux de ses contrats.
  const sansTemplate = templatesAComparer(type).length === 0;

  function remplacer(ids: number[], apres?: () => void) {
    remplacement.mutate(ids, { onSuccess: apres });
  }
  const ajouter = (ids: number[], apres?: () => void) =>
    remplacer([...employees, ...ids.filter((id) => !employees.includes(id))], apres);
  const retirer = (ids: number[]) => remplacer(employees.filter((id) => !ids.includes(id)));

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="w-full max-w-xs">
          <Field libelle="Filtrer les balises" invisible>
            {(id) => (
              <Input
                id={id}
                type="search"
                value={recherche}
                placeholder="Filtrer les balises…"
                onChange={(e) => setRecherche(e.target.value)}
              />
            )}
          </Field>
        </div>
        <div className="ml-auto flex flex-wrap gap-2">
          <Button
            variante="secondaire"
            disabled={sansTemplate}
            title={sansTemplate ? "Associez d'abord un template au type" : undefined}
            onClick={() => setComparaisonOuverte(true)}
          >
            Comparer au template
          </Button>
          <Button variante="primaire" onClick={() => setAjoutOuvert(true)}>
            Ajouter des balises
          </Button>
        </div>
      </div>

      {remplacement.error && !ajoutOuvert && (
        <div className="mb-3">
          <ErrorState erreur={remplacement.error} compact />
        </div>
      )}

      {comparaisonOuverte && (
        <ComparaisonTemplate
          type={type}
          balisesType={balisesType}
          occupe={remplacement.isPending}
          onAjouter={(ids) => ajouter(ids)}
          onRetirer={retirer}
          onCreer={(cle) => setCreation(cle)}
          onFermer={() => setComparaisonOuverte(false)}
        />
      )}

      <Card>
        <EtatRequete
          chargement={referentiel.isPending}
          erreur={referentiel.error}
          vide={lignes.length === 0}
          onReessayer={() => void referentiel.refetch()}
          titreVide={recherche.trim() !== "" ? "Aucune balise pour ce filtre" : "Aucune balise"}
          descriptionVide={
            recherche.trim() !== ""
              ? undefined
              : "Ajoutez celles que le template de ce type contient."
          }
          lignesSquelette={5}
        >
          <Table>
            <thead>
              <tr>
                <Th>Balise</Th>
                <Th>Donnée</Th>
                <Th>Format</Th>
                <Th className="w-12">
                  <span className="sr-only">Retirer</span>
                </Th>
              </tr>
            </thead>
            <tbody>
              {lignes.map((balise) => {
                // `undefined` : on ne sait pas encore.
                const ecrite = ecrites?.has(balise.cle);
                return (
                  <Tr key={balise.id}>
                    <Td>
                      <span className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-ink">{`{{${balise.cle}}}`}</span>
                        {ecrite === false && (
                          <Badge
                            ton="warn"
                            title="Aucun template du type ne l'écrit : elle ne sert à rien ici."
                          >
                            Dans aucun template
                          </Badge>
                        )}
                      </span>
                    </Td>
                    <Td>
                      <ResumeSource balise={balise} />
                    </Td>
                    <Td className="text-muted">{balise.format_libelle}</Td>
                    <Td className="text-right">
                      <Button
                        taille="sm"
                        variante="discret"
                        aria-label={`Retirer {{${balise.cle}}} de ce type`}
                        aria-describedby={ecrite ? `balise-ecrite-${balise.id}` : undefined}
                        title={
                          ecrite
                            ? "Écrite dans un template du type : retirez-la d'abord du template"
                            : "Retirer de ce type"
                        }
                        disabled={remplacement.isPending || ecrite === true}
                        onClick={() => retirer([balise.id])}
                      >
                        <IconeCroix />
                      </Button>
                      {ecrite && (
                        <span id={`balise-ecrite-${balise.id}`} className="sr-only">
                          Écrite dans un template du type : retirez-la d'abord du template.
                        </span>
                      )}
                    </Td>
                  </Tr>
                );
              })}
            </tbody>
          </Table>
        </EtatRequete>
      </Card>

      {ajoutOuvert && (
        <ModaleAjoutBalises
          type={type}
          occupe={remplacement.isPending}
          erreur={remplacement.error ? <ErrorState erreur={remplacement.error} compact /> : null}
          onAjouter={(ids) => ajouter(ids, () => setAjoutOuvert(false))}
          onCreer={() => {
            setAjoutOuvert(false);
            setCreation("");
          }}
          onFermer={() => setAjoutOuvert(false)}
        />
      )}

      {creation !== undefined && (
        <ModaleBalise
          balise={null}
          cleInitiale={creation || undefined}
          onFermer={() => setCreation(undefined)}
          onEnregistree={(balise) => ajouter([balise.id])}
        />
      )}
    </>
  );
}
