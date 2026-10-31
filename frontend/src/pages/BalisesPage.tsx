import { useState } from "react";
import { Button } from "../components/Button";
import { Card, CardBody } from "../components/Card";
import { ChampRecherche } from "../components/ChampRecherche";
import { EmptyState } from "../components/EmptyState";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Select } from "../components/Field";
import { MenuActions } from "../components/MenuActions";
import { OutilsListe } from "../components/OutilsListe";
import { PageHeader } from "../components/PageHeader";
import { Table, Td, Th, Tr } from "../components/Table";
import { Cle, SectionBalises } from "../components/balises/ListeBalises";
import { ModaleBalise } from "../components/balises/ModaleBalise";
import { ModaleSuppressionBalise } from "../components/balises/ModaleSuppressionBalise";
import { ResumeSource } from "../components/balises/SourceBalise";
import { useBalises, useSourcesBalises } from "../hooks/useBalises";
import { useLibelleDonnee } from "../hooks/useLibellesBalises";
import { useParametresListe } from "../hooks/useParametresListe";
import { useTypesDocument } from "../hooks/useTypesDocument";
import { filtrerBalises } from "../lib/balises";
import { estActivationLigne } from "../lib/ligne";
import type { Balise, ProvenanceBalise } from "../types/api";

/** La liste est triée par clé, et seulement ainsi : le serveur la sert dans cet ordre. */
const CLES_TRI = ["cle"] as const;

/** Modale ouverte : création, modification ou suppression d'une balise. */
type Ouverte =
  | { mode: "creation" }
  | { mode: "modification"; balise: Balise }
  | { mode: "suppression"; balise: Balise };

/**
 * Référentiel des balises (ADM-03, §15.15) : chaque balise se définit ici une fois — clé,
 * donnée, format — puis se rattache aux types qui l'emploient, depuis leur page.
 *
 * Rien n'est semé : chaque Junior-Entreprise crée les siennes contre son propre portail. La
 * liste est servie d'un bloc (quelques centaines au plus) et filtrée dans le navigateur.
 */
export function BalisesPage() {
  const balises = useBalises();
  const sources = useSourcesBalises();
  const types = useTypesDocument();
  const toutes = balises.data ?? [];
  const libelleDonnee = useLibelleDonnee(toutes);
  // Recherche et provenance dans l'URL, comme toute liste : partageables, gardées au retour.
  const liste = useParametresListe(CLES_TRI, { tri: "cle", sens: "asc" });
  const recherche = liste.params.get("recherche") ?? "";
  const provenance = (liste.params.get("provenance") || null) as ProvenanceBalise | null;
  const [ouverte, setOuverte] = useState<Ouverte | null>(null);

  // Types archivés compris : une balise peut rester employée par un type qui ne sert plus.
  const codeType = new Map((types.data ?? []).map((type) => [type.id, type.code]));
  const codesTypes = (balise: Balise) =>
    balise.types_document_ids
      .map((id) => codeType.get(id))
      .filter((code): code is string => code !== undefined)
      .sort((a, b) => a.localeCompare(b));

  const visibles =filtrerBalises(toutes, { recherche, provenance }, libelleDonnee);
  const filtresActifs = recherche.trim() !== "" || provenance !== null;

  const creer = (
    <Button variante="primaire" onClick={() => setOuverte({ mode: "creation" })}>
      Nouvelle balise
    </Button>
  );

  return (
    <>
      <PageHeader titre="Balises" actions={creer} />

      <EtatRequete
        chargement={balises.isPending}
        erreur={balises.error}
        onReessayer={() => void balises.refetch()}
        vide={toutes.length === 0}
        titreVide="Aucune balise"
        actionVide={creer}
        lignesSquelette={8}
      >
        <EmployeesParAucunType
          balises={toutes}
          onSupprimer={(balise) => setOuverte({ mode: "suppression", balise })}
        />

        <OutilsListe
          sansPagination
          total={visibles.length}
          nombre={visibles.length}
          filtres={
            <ChampRecherche
              liste={liste}
              largeur="w-64"
              placeholder="Clé, donnée, nom interne"
              filtresActifs={filtresActifs}
            >
              <div className="w-52">
                <Field libelle="Provenance" invisible>
                  {(id) => (
                    <Select
                      id={id}
                      value={provenance ?? ""}
                      onChange={(e) => liste.definirFiltre("provenance", e.target.value)}
                    >
                      <option value="">Toutes les provenances</option>
                      {(sources.data?.provenances ?? []).map((element) => (
                        <option key={element.cle} value={element.cle}>
                          {element.libelle}
                        </option>
                      ))}
                    </Select>
                  )}
                </Field>
              </div>
            </ChampRecherche>
          }
        />

        {visibles.length === 0 ? (
          <EmptyState titre="Aucune balise ne correspond" />
        ) : (
          <Card>
            <Table>
              <thead>
                <tr>
                  <Th>Clé</Th>
                  <Th>Donnée</Th>
                  <Th>Format</Th>
                  <Th>Types</Th>
                  <Th>
                    <span className="sr-only">Actions</span>
                  </Th>
                </tr>
              </thead>
              <tbody>
                {visibles.map((balise) => (
                  <LigneBalise
                    key={balise.id}
                    balise={balise}
                    codesTypes={codesTypes(balise)}
                    onModifier={() => setOuverte({ mode: "modification", balise })}
                    onSupprimer={() => setOuverte({ mode: "suppression", balise })}
                  />
                ))}
              </tbody>
            </Table>
          </Card>
        )}
      </EtatRequete>

      {ouverte?.mode === "creation" && <ModaleBalise balise={null} onFermer={() => setOuverte(null)} />}
      {ouverte?.mode === "modification" && (
        <ModaleBalise
          key={ouverte.balise.id}
          balise={ouverte.balise}
          onFermer={() => setOuverte(null)}
        />
      )}
      {ouverte?.mode === "suppression" && (
        <ModaleSuppressionBalise
          balise={ouverte.balise}
          codesTypes={codesTypes(ouverte.balise)}
          onFermer={() => setOuverte(null)}
        />
      )}
    </>
  );
}

/**
 * Les balises qu'aucun type n'emploie : elles ne remplissent aucun document. Nommées en tête de
 * page, quels que soient les filtres, comme la comparaison au template nomme celles qu'aucun
 * template n'écrit ; elles restent aussi dans la liste.
 */
function EmployeesParAucunType({
  balises,
  onSupprimer,
}: {
  balises: Balise[];
  onSupprimer: (balise: Balise) => void;
}) {
  const inutilisees = balises.filter((balise) => balise.types_document_ids.length === 0);
  if (inutilisees.length === 0) return null;
  return (
    <Card className="mb-4">
      <CardBody>
        <SectionBalises titre={`Employées par aucun type (${inutilisees.length})`}>
          {inutilisees.map((balise) => (
            <li key={balise.id} className="flex items-center justify-between gap-3 px-3 py-1.5">
              <Cle cle={balise.cle} />
              <Button taille="sm" variante="discret" onClick={() => onSupprimer(balise)}>
                Supprimer
              </Button>
            </li>
          ))}
        </SectionBalises>
      </CardBody>
    </Card>
  );
}

function LigneBalise({
  balise,
  codesTypes,
  onModifier,
  onSupprimer,
}: {
  balise: Balise;
  codesTypes: string[];
  onModifier: () => void;
  onSupprimer: () => void;
}) {
  return (
    <Tr
      onClick={(evenement) => {
        if (estActivationLigne(evenement)) onModifier();
      }}
    >
      <Td className="font-mono text-sm whitespace-nowrap">{`{{${balise.cle}}}`}</Td>
      <Td className="max-w-md">
        <ResumeSource balise={balise} />
      </Td>
      <Td className="whitespace-nowrap text-muted">{balise.format_libelle}</Td>
      <Td>
        {/* Par les identifiants, servis avec la balise : les codes attendent la liste des types,
            et le tiret ne doit pas paraître le temps qu'elle arrive. */}
        {balise.types_document_ids.length === 0 ? (
          // Nommée en tête de page (`EmployeesParAucunType`).
          <span className="text-muted">—</span>
        ) : (
          <span className="flex flex-wrap gap-1">
            {codesTypes.map((code) => (
              <span
                key={code}
                className="rounded border border-line bg-canvas px-1.5 py-0.5 font-mono text-xs text-ink"
              >
                {code}
              </span>
            ))}
          </span>
        )}
      </Td>
      <Td className="w-12 text-right">
        <MenuActions
          libelle={`Actions sur la balise ${balise.cle}`}
          actions={[
            { libelle: "Modifier", onChoisir: onModifier },
            { libelle: "Supprimer", onChoisir: onSupprimer, danger: true },
          ]}
        />
      </Td>
    </Tr>
  );
}
