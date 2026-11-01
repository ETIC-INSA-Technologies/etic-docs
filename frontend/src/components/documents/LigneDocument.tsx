import type { MouseEvent, ReactNode } from "react";
import type { Colonne } from "../../hooks/useColonnes";
import { useExporterPdf } from "../../hooks/useGeneration";
import { formaterDate } from "../../lib/format";
import { libelleStatut } from "../../lib/libelles";
import { LIBELLES_SIGNATURE, ORDRE_SIGNATURE } from "../../lib/signature";
import { estActivationLigne } from "../../lib/ligne";
import type {
  ActionSignature,
  Document,
  SignatureDocument,
  StatutDocument,
} from "../../types/api";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { CellulesColonnes } from "../Colonnes";
import { ErrorState } from "../ErrorState";
import { IconeExterne } from "../Icones";
import { LienExterne } from "../LienExterne";
import { Td, Tr } from "../Table";

/**
 * SIG-09 — suivi de la signature électronique, sous le nom du fichier : où en est chaque
 * signataire, une ligne chacun dans l'ordre de signature (« Président : signé le … »,
 * « Signataire : à signer »), le motif d'un retour en brouillon (refus, expiration,
 * annulation) et le lien du PDF signé.
 */
function SuiviSignature({ signature }: { signature: SignatureDocument }) {
  const signataires = [...signature.signataires].sort((a, b) => a.ordre - b.ordre);
  if (signataires.length === 0 && !signature.motif_fin && !signature.lien_pdf_signe) {
    return null;
  }
  return (
    <div className="mt-1 grid gap-0.5 text-xs font-normal text-muted">
      {signataires.map((signataire) => (
        <p key={signataire.ordre}>
          {`${signataire.role_libelle} : ${signataire.statut_libelle}`}
          {signataire.statut === "signe" && signataire.horodatage
            ? ` le ${formaterDate(signataire.horodatage)}`
            : ""}
        </p>
      ))}
      {signature.motif_fin && (
        <p>
          {signature.statut_libelle ? `${signature.statut_libelle} : ` : ""}
          {signature.motif_fin}
        </p>
      )}
      {signature.lien_pdf_signe && (
        <p>
          <LienExterne href={signature.lien_pdf_signe}>PDF signé</LienExterne>
        </p>
      )}
    </div>
  );
}

/**
 * Une ligne de l'explorateur. Un clic dessus ouvre le fichier sur le Drive
 * partagé, dans un autre onglet (INT-04 : le contenu n'est jamais servi par l'API).
 *
 * Le lien vient de `lien_drive`, calculé par le serveur à partir de `drive_file_id` :
 * le front ne fabrique AUCUNE URL Drive — un repli codé ici dupliquerait une règle du
 * backend et survivrait en silence à un changement de mode de partage. Le champ est
 * nullable au contrat : un lien absent se dit à côté du nom, la ligne n'étant alors
 * pas cliquable.
 *
 * Les boutons de statut viennent de `transitions_possibles`, calculé par le
 * serveur : l'interface ne recopie pas la machine à états. Un document signé
 * (état final) n'en porte aucun. De même, les actions de signature électronique
 * viennent de `signature.actions`, et son suivi s'affiche sous le nom du fichier.
 */
export function LigneDocument({
  document,
  colonnes,
  onChangerStatut,
  rang = null,
  actions,
  onRattacherLivrable,
  onSignature,
  onSupprimer,
}: {
  document: Document;
  colonnes: Colonne<Document>[];
  onChangerStatut: (vers: StatutDocument) => void;
  /** SIG-04, SIG-08 — ouvre la confirmation d'une action de signature ; la boîte est rendue
   *  par l'écran, hors du tableau. */
  onSignature?: (action: ActionSignature) => void;
  /** MET-20 — ouvre le rattachement d'un document de livrable à un autre livrable ; la
   *  fenêtre est rendue par l'écran, hors du tableau. */
  onRattacherLivrable?: () => void;
  /** DATA-04 — ouvre la confirmation de la suppression ; la boîte est rendue par l'écran. */
  onSupprimer?: () => void;
  /** Rang d'un avenant affiché sous son document d'origine (`AV1`) : la ligne est en retrait. */
  rang?: string | null;
  /** Actions propres à l'écran qui affiche la ligne, après les siennes. */
  actions?: ReactNode;
}) {
  const lien = document.lien_drive;
  const pdf = useExporterPdf();
  // La réponse de l'export porte le document à jour : le PDF qui vient d'être produit
  // s'affiche sans attendre la relecture de la liste.
  const lienPdf = pdf.data?.lien_pdf ?? document.lien_pdf;

  function ouvrir(evenement: MouseEvent<HTMLTableRowElement>) {
    if (!lien || !estActivationLigne(evenement)) return;
    window.open(lien, "_blank", "noopener,noreferrer");
  }

  return (
    <Tr onClick={lien ? ouvrir : undefined} title={lien ? "Ouvrir sur le Drive" : undefined}>
      <Td className={`font-medium text-ink ${rang ? "pl-8" : ""}`}>
        <span className="inline-flex flex-wrap items-center gap-1.5">
          {rang && <Badge ton="neutre">{rang}</Badge>}
          {document.nom_fichier}
          {lien ? (
            <IconeExterne className="text-muted" />
          ) : (
            <span className="text-xs font-normal text-muted">(lien indisponible)</span>
          )}
          {/* GEN-05 — le PDF se lit À CÔTÉ du document, pas à sa place : les deux fichiers
              existent dans le même dossier Drive et s'ouvrent l'un comme l'autre. */}
          {lienPdf && (
            <LienExterne href={lienPdf} className="text-xs font-normal">
              PDF
            </LienExterne>
          )}
        </span>
        {document.signature && <SuiviSignature signature={document.signature} />}
        {pdf.error && (
          <div className="mt-2 max-w-md">
            <ErrorState erreur={pdf.error} compact />
          </div>
        )}
      </Td>
      <CellulesColonnes colonnes={colonnes} ligne={document} />
      <Td>
        <div className="flex flex-wrap justify-end gap-1">
          {/* Réservé aux documents GÉNÉRÉS : un fichier importé par un membre n'est pas un
              document natif Google et le serveur refuse l'export. Il reste proposé après un
              premier export — un document corrigé à la main se réexporte, le PDF précédent
              partant à la corbeille du Drive. */}
          {document.origine === "genere" && (
            <Button
              taille="sm"
              variante="discret"
              className="whitespace-nowrap"
              occupe={pdf.isPending}
              onClick={() => pdf.mutate(document.id)}
            >
              {lienPdf ? "Réexporter en PDF" : "Exporter en PDF"}
            </Button>
          )}
          {document.transitions_possibles.map((vers) => (
            <Button
              key={vers}
              taille="sm"
              variante="discret"
              className="whitespace-nowrap"
              onClick={() => onChangerStatut(vers)}
            >
              Passer à « {libelleStatut(vers)} »
            </Button>
          ))}
          {/* SIG-04, SIG-08 — les seules actions de signature que le serveur sert ; chacune se
              confirme dans une boîte rendue par l'écran. */}
          {onSignature &&
            ORDRE_SIGNATURE.filter((action) => document.signature?.actions.includes(action)).map(
              (action) => (
                <Button
                  key={action}
                  taille="sm"
                  variante="discret"
                  className="whitespace-nowrap"
                  onClick={() => onSignature(action)}
                >
                  {LIBELLES_SIGNATURE[action].bouton}
                </Button>
              ),
            )}
          {/* MET-20 — un document de livrable se rattache à un autre livrable de son étude. */}
          {document.livrable && onRattacherLivrable && (
            <Button
              taille="sm"
              variante="discret"
              className="whitespace-nowrap"
              onClick={onRattacherLivrable}
            >
              Rattacher à un autre livrable
            </Button>
          )}
          {/* DATA-04 — ni signé ni en cours de signature, ce que le serveur dit `supprimable`. */}
          {document.supprimable && onSupprimer && (
            <Button
              taille="sm"
              variante="discret"
              className="whitespace-nowrap"
              onClick={onSupprimer}
            >
              Supprimer
            </Button>
          )}
          {actions}
        </div>
      </Td>
    </Tr>
  );
}
