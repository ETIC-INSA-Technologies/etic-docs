import { useMemo, useState } from "react";
import { useDocumentsEtude } from "../../hooks/useDocuments";
import { ordonnerAvecAvenants, type AvenantDemande } from "../../lib/avenants";
import { Card, CardHeader } from "../Card";
import { COLONNE_AUTEUR, COLONNE_STATUT, COLONNE_TYPE } from "../documents/colonnesDocument";
import { LigneDocument } from "../documents/LigneDocument";
import { MenuAvenant } from "../documents/MenuAvenant";
import { ModaleLivrable } from "../documents/ModaleLivrable";
import { ModaleSignature, type DemandeSignature } from "../documents/ModaleSignature";
import { ModaleStatut, type DemandeStatut } from "../documents/ModaleStatut";
import { ModaleSuppressionDocument } from "../documents/ModaleSuppressionDocument";
import { EtatRequete } from "../EtatRequete";
import { Table, Th } from "../Table";
import type { Document } from "../../types/api";

const COLONNES = [COLONNE_TYPE, COLONNE_STATUT, COLONNE_AUTEUR];

/**
 * Documents de l'étude, chacun suivi de ses avenants. Un document signé auquel un avenant
 * peut s'ajouter porte « + » : le choix lance la génération de l'avenant, rattaché à lui.
 * Rien n'est lu tant que la liste n'est pas affichée (`actif`).
 */
export function DocumentsEtude({
  etudeId,
  actif,
  onFaireAvenant,
}: {
  etudeId: string;
  actif: boolean;
  onFaireAvenant: (demande: AvenantDemande) => void;
}) {
  const documents = useDocumentsEtude(actif ? Number(etudeId) : null);
  const [demandeStatut, setDemandeStatut] = useState<DemandeStatut | null>(null);
  const [aRattacher, setARattacher] = useState<Document | null>(null);
  const [demandeSignature, setDemandeSignature] = useState<DemandeSignature | null>(null);
  const [aSupprimer, setASupprimer] = useState<Document | null>(null);
  const lignes = useMemo(
    () => ordonnerAvecAvenants(documents.data?.items ?? []),
    [documents.data],
  );

  return (
    <Card>
      <CardHeader titre="Documents de l'étude" />
      <EtatRequete
        chargement={documents.isPending}
        erreur={documents.error}
        vide={lignes.length === 0}
        onReessayer={() => void documents.refetch()}
        titreVide="Aucun document"
        lignesSquelette={3}
      >
        <Table>
          <thead>
            <tr>
              <Th>Fichier</Th>
              {COLONNES.map((colonne) => (
                <Th key={colonne.cle}>{colonne.libelle}</Th>
              ))}
              <Th />
            </tr>
          </thead>
          <tbody>
            {lignes.map(({ document, rang }) => (
              <LigneDocument
                key={document.id}
                document={document}
                colonnes={COLONNES}
                rang={rang}
                onChangerStatut={(vers) => setDemandeStatut({ document, vers })}
                onRattacherLivrable={() => setARattacher(document)}
                onSignature={(action) => setDemandeSignature({ document, action })}
                onSupprimer={() => setASupprimer(document)}
                actions={
                  <MenuAvenant
                    document={document}
                    onFaireAvenant={(type) => onFaireAvenant({ parent: document, type })}
                  />
                }
              />
            ))}
          </tbody>
        </Table>
      </EtatRequete>

      {demandeStatut && (
        <ModaleStatut
          key={`${demandeStatut.document.id}-${demandeStatut.vers}`}
          demande={demandeStatut}
          onFermer={() => setDemandeStatut(null)}
          onApplique={() => setDemandeStatut(null)}
        />
      )}

      {demandeSignature && (
        <ModaleSignature
          key={`${demandeSignature.document.id}-${demandeSignature.action}`}
          demande={demandeSignature}
          onFermer={() => setDemandeSignature(null)}
        />
      )}

      {aRattacher && (
        <ModaleLivrable
          key={aRattacher.id}
          document={aRattacher}
          onFermer={() => setARattacher(null)}
        />
      )}

      {aSupprimer && (
        <ModaleSuppressionDocument
          key={aSupprimer.id}
          document={aSupprimer}
          onFermer={() => setASupprimer(null)}
        />
      )}
    </Card>
  );
}
