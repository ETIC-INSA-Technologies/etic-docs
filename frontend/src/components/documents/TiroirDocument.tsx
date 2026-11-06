import {
  Badge,
  Button,
  ButtonLink,
  DetailItem,
  DetailList,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuTrigger,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  StatusBadge,
  TooltipButton,
  formaterDate,
  formaterDateHeure,
} from "@etic-insa/ui";
import { EllipsisIcon } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { BlocTitre } from "../BlocTitre";
import { DetailsTechniques } from "../DetailsTechniques";
import { LienExterne } from "../LienExterne";
import { CorpsTiroir, Tiroir } from "../Tiroir";
import { useDocumentsEtude } from "../../hooks/useDocuments";
import { libelleEtude } from "../../lib/etudes";
import { capitaliser } from "../../lib/format";
import { libelleLivrableDesigne } from "../../lib/livrables";
import type { Document, SignatureDocument } from "../../types/api";
import type { ActionsDocument } from "./actionsDocument";
import { AnnonceDocument } from "./AnnonceDocument";
import { gestesDocument, type GesteDocument } from "./gestesDocument";
import { CelluleIntervenant } from "./CelluleIntervenant";
import { EntreesGestes } from "./MenuLigneDocument";
import { BadgeStatutDocument } from "./BadgeStatutDocument";
import { TONS_SIGNATAIRE, TONS_SIGNATURE, codeTypeDocument } from "./presentation";

const AUCUN: Document[] = [];

export interface TiroirDocumentProps {
  /** Le document affiché : `undefined` tant qu'il se charge, `null` s'il est introuvable. Le
   *  tiroir relit lui-même sa version à jour parmi les documents de son étude. */
  document: Document | null | undefined;
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
  /** Gestes et dialogues de la page (`useActionsDocument`). */
  actions: ActionsDocument;
  /** Ouvre un autre document de l'étude dans le tiroir (avenant, document d'origine). */
  onOuvrirDocument?: (document: Document) => void;
}

/** Le geste mis en avant selon l'état du document (R1), et celui qui l'accompagne. */
function gestesEnAvant(gestes: readonly GesteDocument[]): {
  principal?: GesteDocument;
  secondaire?: GesteDocument;
  aide?: string;
} {
  const actif = (cle: string) => gestes.find((g) => g.cle === cle && !g.verrou);
  const envoyer = actif("signature:envoyer");
  if (envoyer) {
    const marquer = actif("statut:envoye");
    return {
      principal: envoyer,
      secondaire: marquer,
      aide: marquer
        ? "« Marquer comme envoyé » change seulement le statut, sans signature électronique\xa0: pour un document envoyé autrement."
        : undefined,
    };
  }
  const relancer = actif("signature:relancer");
  if (relancer) return { principal: relancer };
  const avenant = gestes.find((g) => g.cle.startsWith("avenant:"));
  if (avenant) return { principal: avenant };
  return { principal: gestes.find((g) => g.cle.startsWith("statut:")) };
}

function SuiviSignature({ signature }: { signature: SignatureDocument }) {
  const signataires = [...signature.signataires].sort((a, b) => a.ordre - b.ordre);
  return (
    <BlocTitre
      titre="Signature électronique"
      className="gap-3"
      aCote={
        signature.statut &&
        signature.statut_libelle && (
          <StatusBadge ton={TONS_SIGNATURE[signature.statut]}>{signature.statut_libelle}</StatusBadge>
        )
      }
    >
      {signataires.length > 0 && (
        <ol aria-label="Signataires" className="flex flex-col divide-y rounded-lg border">
          {signataires.map((signataire) => (
            <li
              key={signataire.ordre}
              className="flex flex-wrap items-center justify-between gap-2 px-3 py-2"
            >
              <span>
                {signataire.ordre}. {signataire.role_libelle}
              </span>
              <span className="flex items-center gap-2">
                {signataire.statut === "signe" && signataire.horodatage && (
                  <span className="text-xs text-muted-foreground">
                    le {formaterDate(signataire.horodatage)}
                  </span>
                )}
                <StatusBadge ton={TONS_SIGNATAIRE[signataire.statut]}>
                  {capitaliser(signataire.statut_libelle)}
                </StatusBadge>
              </span>
            </li>
          ))}
        </ol>
      )}
      {signature.motif_fin && <p className="text-muted-foreground">{signature.motif_fin}</p>}
    </BlocTitre>
  );
}

function Contenu({
  document,
  documentsEtude,
  actions,
  onOuvrirDocument,
}: {
  document: Document;
  documentsEtude: readonly Document[];
  actions: ActionsDocument;
  onOuvrirDocument?: (document: Document) => void;
}) {
  const naviguer = useNavigate();
  const avenants = documentsEtude
    .filter((d) => d.document_parent_id === document.id)
    .sort((a, b) => (a.rang_avenant ?? Infinity) - (b.rang_avenant ?? Infinity));
  const origine = documentsEtude.find((d) => d.id === document.document_parent_id);

  const gestes = gestesDocument(document, actions, (adresse) => void naviguer(adresse));
  const { principal, secondaire, aide } = gestesEnAvant(gestes);
  // Les liens (PDF) sont visibles plus bas : un signal, un endroit (R6).
  const autres = gestes.filter((g) => g !== principal && g !== secondaire && !g.href);
  const lienPdfSigne = document.signature?.lien_pdf_signe;

  return (
    <CorpsTiroir>
      <AnnonceDocument actions={actions} />

      {/* Une seule rangée : gestes, liens, puis « Plus d'actions ». Un document sans geste
          principal (signé) n'y laisse pas « … » seul sur sa ligne. */}
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {principal && (
            <Button onClick={principal.onChoisir}>{principal.libelle}</Button>
          )}
          {secondaire && (
            <Button variant="outline" onClick={secondaire.onChoisir}>
              {secondaire.libelle}
            </Button>
          )}
          {document.lien_drive ? (
            <LienExterne variant="outline" href={document.lien_drive}>
              Ouvrir sur le Drive
            </LienExterne>
          ) : (
            <span className="text-muted-foreground">Lien Drive indisponible.</span>
          )}
          {document.lien_pdf && (
            <LienExterne variant="outline" href={document.lien_pdf}>
              Ouvrir le PDF
            </LienExterne>
          )}
          {lienPdfSigne && (
            <LienExterne variant="outline" href={lienPdfSigne}>
              PDF signé
            </LienExterne>
          )}
          {autres.length > 0 && (
            <DropdownMenu>
              <DropdownMenuTrigger
                render={
                  <TooltipButton
                    variant="outline"
                    size="icon"
                    infobulle="Plus d'actions"
                  />
                }
              >
                <EllipsisIcon />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="min-w-48">
                <EntreesGestes gestes={autres} />
              </DropdownMenuContent>
            </DropdownMenu>
          )}
        </div>
        {aide && <p className="text-xs text-muted-foreground">{aide}</p>}
      </div>

      {document.signature &&
        (document.signature.signataires.length > 0 || document.signature.motif_fin) && (
          <SuiviSignature signature={document.signature} />
        )}

      <DetailList disposition="pile">
        <DetailItem libelle="Étude">
          <ButtonLink href={`/etudes/${document.etude_id}`} variant="link" size="inline">
            {libelleEtude(document.etude_numero, document.etude_id)}
          </ButtonLink>
        </DetailItem>
        {document.hubspot_contact_id && (
          <DetailItem libelle="Intervenant">
            <CelluleIntervenant hubspotContactId={document.hubspot_contact_id} />
          </DetailItem>
        )}
        {document.livrable && (
          <DetailItem libelle="Livrable">{libelleLivrableDesigne(document.livrable)}</DetailItem>
        )}
        {document.document_parent_id != null && (
          <DetailItem libelle="Document d'origine">
            {origine && onOuvrirDocument ? (
              <Button variant="link" size="inline" onClick={() => onOuvrirDocument(origine)}>
                {origine.nom_fichier}
              </Button>
            ) : (
              origine?.nom_fichier
            )}
          </DetailItem>
        )}
        <DetailItem libelle="Origine">{document.origine_libelle}</DetailItem>
        <DetailItem libelle="Référencé le">{formaterDateHeure(document.created_at)}</DetailItem>
        <DetailItem libelle="Modifié le">{formaterDateHeure(document.updated_at)}</DetailItem>
      </DetailList>

      {avenants.length > 0 && (
        <BlocTitre titre="Avenants">
          <ul className="flex flex-col divide-y rounded-lg border">
            {avenants.map((avenant) => (
              <li
                key={avenant.id}
                className="flex flex-wrap items-center justify-between gap-2 px-3 py-2"
              >
                <span className="flex min-w-0 items-center gap-2">
                  {avenant.rang_avenant != null && (
                    <Badge variant="outline">AV{avenant.rang_avenant}</Badge>
                  )}
                  {onOuvrirDocument ? (
                    <Button
                      variant="link"
                      size="inline"
                      className="min-w-0 truncate"
                      onClick={() => onOuvrirDocument(avenant)}
                    >
                      {avenant.nom_fichier}
                    </Button>
                  ) : (
                    <span className="truncate">{avenant.nom_fichier}</span>
                  )}
                </span>
                <BadgeStatutDocument document={avenant} />
              </li>
            ))}
          </ul>
        </BlocTitre>
      )}

      <DetailsTechniques>
        <DetailList disposition="ligne">
          <DetailItem libelle="Identifiant du document">{document.id}</DetailItem>
          <DetailItem libelle="Identifiant Drive">
            <span className="font-mono break-all">{document.drive_file_id}</span>
          </DetailItem>
          {document.pdf_drive_file_id && (
            <DetailItem libelle="Identifiant Drive du PDF">
              <span className="font-mono break-all">{document.pdf_drive_file_id}</span>
            </DetailItem>
          )}
        </DetailList>
      </DetailsTechniques>
    </CorpsTiroir>
  );
}

/** En-tête et contenu du document ouvert, dans sa version à jour. */
function DocumentOuvert({
  document: affiche,
  actions,
  onOuvrirDocument,
}: {
  document: Document;
  actions: ActionsDocument;
  onOuvrirDocument?: (document: Document) => void;
}) {
  // La version à jour, relue avec les documents de l'étude après chaque geste — même pour un
  // document qui n'est pas dans la page de la liste —, et ses voisins : avenants et document
  // d'origine. Même requête que l'onglet Documents de la fiche d'étude.
  const etude = useDocumentsEtude(affiche.etude_id);
  const documentsEtude = etude.data?.items ?? AUCUN;
  const document = documentsEtude.find((d) => d.id === affiche.id) ?? affiche;
  return (
    <>
      <SheetHeader>
        <SheetTitle className="break-words">{document.nom_fichier}</SheetTitle>
        <SheetDescription className="flex flex-wrap items-center gap-2">
          <BadgeStatutDocument document={document} />
          <Badge variant="outline">{codeTypeDocument(document)}</Badge>
        </SheetDescription>
      </SheetHeader>
      <Contenu
        document={document}
        documentsEtude={documentsEtude}
        actions={actions}
        onOuvrirDocument={onOuvrirDocument}
      />
    </>
  );
}

/**
 * Tiroir de détail d'un document (concept B de la liste des documents) : où en est-il et que
 * faire — une action principale selon son état (envoyer en signature, relancer, faire un
 * avenant, changer le statut), le reste sous « Plus d'actions » ; liens Drive et PDF ; suivi
 * de la signature (SIG-09) ; étude, intervenant, livrable, dates ; avenants. Partagé par la
 * liste des documents et la fiche d'étude.
 */
export function TiroirDocument({
  document,
  ouvert,
  onOuvertChange,
  actions,
  onOuvrirDocument,
}: TiroirDocumentProps) {
  return (
    <Tiroir
      element={document}
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      largeur="lg"
      absent={{
        titre: "Document introuvable",
        message: "Ce document n'est pas dans la liste affichée",
        description:
          "Il a pu être supprimé, ou la liste a changé depuis que le lien a été copié.",
      }}
    >
      {(document) => (
        <DocumentOuvert
          document={document}
          actions={actions}
          onOuvrirDocument={onOuvrirDocument}
        />
      )}
    </Tiroir>
  );
}
