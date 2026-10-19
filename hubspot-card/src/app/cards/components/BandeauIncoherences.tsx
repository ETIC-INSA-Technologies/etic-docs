/**
 * Bandeau des incohérences entre l'étude et sa transaction HubSpot (cahier §5.1.1).
 *
 * Affiché tant qu'une incohérence est ouverte : identifiant en double, transaction renommée,
 * type de contrat contradictoire. Chacune montre côte à côte ce qui se compare (ETIC Docs /
 * HubSpot) puis le message : ce qui n'a qu'un côté (le nom de la transaction, une phase mal
 * répartie), et quoi corriger ; tout est rédigé par le serveur. Quand HubSpot
 * est déjà juste, le serveur propose aussi une **correction** — faire suivre l'étude (identifiant,
 * type de contrat) ou la rattacher à cette transaction — dont il rédige le libellé : la carte se
 * contente d'afficher le bouton. Sinon, l'incohérence disparaît au rechargement qui suit la
 * correction de la transaction.
 *
 * Titre (la nature), écart et message sont servis rédigés : la carte n'a aucune table de libellés.
 * Le bloc porte aussi l'échec de la dernière correction, affiché sous le bouton qui l'a
 * déclenchée — dans l'état vide comme sur une étude existante.
 */

import {
  Alert,
  Flex,
  LoadingButton,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Text,
} from '@hubspot/ui-extensions';

import type { ErreurApi } from '../api/client.ts';
import type { CorrectionCarte, Incoherence } from '../api/types.ts';
import { AlerteErreur } from './erreurs.tsx';

interface ProprietesBandeauIncoherences {
  incoherences: Incoherence[];
  /**
   * Correction proposée par le serveur. AUTH-06 : c'est une écriture, servie aux seuls comptes
   * `eticdocs.write`.
   */
  correction: CorrectionCarte | null;
  correctionEnCours: boolean;
  /** Échec de la dernière correction, avec la conduite à tenir. */
  erreurCorrection: ErreurApi | null;
  onCorriger: () => void;
}

export function BandeauIncoherences({
  incoherences,
  correction,
  correctionEnCours,
  erreurCorrection,
  onCorriger,
}: ProprietesBandeauIncoherences) {
  if (incoherences.length === 0 && !erreurCorrection) {
    return null;
  }
  return (
    <Flex direction="column" gap="extra-small">
      {incoherences.map((incoherence) => (
        <Alert
          key={incoherence.id}
          title={incoherence.nature_libelle}
          variant="error"
        >
          <Flex direction="column" gap="extra-small">
            {incoherence.comparaison.length > 0 ? (
              <Table bordered={false} density="compact" flush>
                <TableHead>
                  <TableRow>
                    <TableHeader>Donnée</TableHeader>
                    <TableHeader>ETIC Docs</TableHeader>
                    <TableHeader>HubSpot</TableHeader>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {incoherence.comparaison.map((ligne) => (
                    <TableRow key={ligne.libelle}>
                      <TableCell>
                        <Text format={{ fontWeight: 'demibold' }}>
                          {ligne.libelle}
                        </Text>
                      </TableCell>
                      <TableCell>{ligne.etic_docs}</TableCell>
                      <TableCell>{ligne.hubspot}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : null}
            <Text>{incoherence.message}</Text>
          </Flex>
        </Alert>
      ))}
      {correction ? (
        <LoadingButton
          variant="primary"
          size="sm"
          loading={correctionEnCours}
          onClick={onCorriger}
        >
          {correction.libelle}
        </LoadingButton>
      ) : null}
      {erreurCorrection ? <AlerteErreur erreur={erreurCorrection} /> : null}
    </Flex>
  );
}
