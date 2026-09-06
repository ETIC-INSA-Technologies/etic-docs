import { useState } from "react";
import { RequirePermission } from "../auth/RequirePermission";
import { PERMISSION_MANAGE, PERMISSION_READ } from "../auth/permissions";
import { useAuth } from "../auth/context";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ErrorState } from "../components/ErrorState";
import { EtatRequete } from "../components/EtatRequete";
import { Input } from "../components/Field";
import { PageHeader } from "../components/PageHeader";
import { Table, Td, Th, Tr } from "../components/Table";
import { useEnregistrerParametre, useParametres } from "../hooks/useParametres";
import { formaterDateHeure } from "../lib/format";
import type { Parametre } from "../types/api";

/**
 * ADM-04 — Paramètres applicatifs persistés, page volontairement extensible :
 * elle rend la table `parametres` telle qu'elle est, sans liste codée en dur.
 * Ajouter un paramètre côté backend suffit à le voir apparaître ici.
 */
export function ParametresPage() {
  return (
    <RequirePermission anyOf={[PERMISSION_READ, PERMISSION_MANAGE]}>
      <Parametres />
    </RequirePermission>
  );
}

function Parametres() {
  const parametres = useParametres();

  return (
    <>
      <PageHeader
        titre="Paramètres"
        description="Valeurs de configuration modifiables par un administrateur. Une valeur enregistrée ici est relue au redémarrage de l'application."
      />

      <Card>
        <EtatRequete
          chargement={parametres.isPending}
          erreur={parametres.error}
          vide={(parametres.data?.length ?? 0) === 0}
          onReessayer={() => void parametres.refetch()}
          titreVide="Aucun paramètre enregistré"
          descriptionVide="Les paramètres apparaissent ici dès qu'une clé est écrite en base. Les valeurs par défaut proviennent du fichier .env du backend."
          lignesSquelette={4}
        >
          <Table>
            <thead>
              <tr>
                <Th>Clé</Th>
                <Th>Valeur (JSON)</Th>
                <Th>Modifié le</Th>
                <Th />
              </tr>
            </thead>
            <tbody>
              {(parametres.data ?? []).map((parametre) => (
                <LigneParametre key={parametre.cle} parametre={parametre} />
              ))}
            </tbody>
          </Table>
        </EtatRequete>
      </Card>

      {/* TODO(Lot 1 — §15.8) : valeurs par défaut des taux et lieu de configuration non tranchés. */}
      <p className="mt-4 text-xs text-muted">
        Les taux (frais de gestion, éco-participation) ne sont pas encore configurables depuis cet
        écran.
      </p>
    </>
  );
}

function LigneParametre({ parametre }: { parametre: Parametre }) {
  const { hasPermission } = useAuth();
  const peutEditer = hasPermission(PERMISSION_MANAGE);
  const enregistrement = useEnregistrerParametre();

  const valeurInitiale = JSON.stringify(parametre.valeur);
  const [texte, setTexte] = useState(valeurInitiale);
  const modifie = texte !== valeurInitiale;

  // La valeur est un JSON typé (scalaire ou objet, DATABASE.md §4.8) : on
  // refuse localement ce qui n'est pas parsable plutôt que d'envoyer une
  // chaîne au hasard que le backend rejetterait de toute façon.
  let erreurLocale: string | null = null;
  let valeurAnalysee: unknown;
  try {
    valeurAnalysee = JSON.parse(texte);
  } catch {
    erreurLocale = 'JSON invalide (exemples : 12, "texte", true, {"a":1}).';
  }

  return (
    <>
      <Tr>
        <Td className="font-mono font-medium text-ink">{parametre.cle}</Td>
        <Td>
          {peutEditer ? (
            <Input
              value={texte}
              spellCheck={false}
              aria-label={`Valeur de ${parametre.cle}`}
              onChange={(e) => setTexte(e.target.value)}
              className="font-mono"
            />
          ) : (
            <span className="font-mono text-sm">{valeurInitiale}</span>
          )}
        </Td>
        <Td className="text-muted">{formaterDateHeure(parametre.updated_at)}</Td>
        <Td>
          {peutEditer ? (
            <Button
              taille="sm"
              variante="primaire"
              disabled={!modifie || erreurLocale !== null}
              occupe={enregistrement.isPending}
              onClick={() =>
                enregistrement.mutate({ cle: parametre.cle, valeur: valeurAnalysee })
              }
            >
              Enregistrer
            </Button>
          ) : (
            <Badge ton="neutre">Lecture seule</Badge>
          )}
        </Td>
      </Tr>
      {(erreurLocale || enregistrement.error) && (
        <tr>
          <Td className="bg-canvas" />
          <td className="border-b border-line px-4 py-2" colSpan={3}>
            {erreurLocale ? (
              <p role="alert" className="text-sm text-danger">
                {erreurLocale}
              </p>
            ) : (
              <ErrorState erreur={enregistrement.error} compact />
            )}
          </td>
        </tr>
      )}
    </>
  );
}
