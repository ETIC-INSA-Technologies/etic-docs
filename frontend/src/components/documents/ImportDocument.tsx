import { useState } from "react";
import { ApiError } from "../../api/client";
import { estIdentifiantEtude } from "../../api/etudes";
import { useDocumentsEtude, useImporterDocument } from "../../hooks/useDocuments";
import { useEtudeJson, useEtudeParNumero, useIntervenants } from "../../hooks/useEtudes";
import { erreursChamps, refusChamp } from "../../lib/erreurs";
import { libelleIntervenant, nomsIndisponibles } from "../../lib/intervenants";
import { STATUTS_DOCUMENT, libelleRole, libelleStatut } from "../../lib/libelles";
import { libelleOptionLivrable, livrablesDuJson } from "../../lib/livrables";
import { estTypeAvenant, estTypeIntervenant, estTypeLivrable } from "../../lib/typesDocument";
import type { StatutDocument, TypeDocument } from "../../types/api";
import { Button } from "../Button";
import { ChampFichier } from "../ChampFichier";
import { ChampTypeDocument } from "../ChampTypeDocument";
import { ErrorState } from "../ErrorState";
import { Field, Input, Select } from "../Field";
import { Modal } from "../Modal";

/**
 * ADM-02 — Import d'un document non généré par ETIC Docs.
 *
 * Le formulaire ne porte que ce que l'exigence demande : un fichier, l'étude de
 * rattachement, le type et le STATUT.
 *
 * Le statut est choisi **obligatoirement**, sans valeur présélectionnée (décision §15.3) :
 * aucune option n'est cochée d'avance et l'import ne part pas tant qu'aucune ne l'est. Le
 * serveur refuserait de toute façon en `422` ; le dire ici évite un aller-retour et un
 * message technique.
 *
 * L'étude est désignée par son IDENTIFIANT (MET-13, §5.1.1) : c'est ainsi que
 * les membres la connaissent. La résolution numéro → identifiant se fait par la
 * liste des études, pas par une saisie d'identifiant technique.
 *
 * MET-16 — l'INTERVENANT est demandé quand, et seulement quand, le type choisi appartient
 * à la famille `intervenant` (RM, RMAV) : le champ apparaît au choix du type et disparaît
 * dès qu'un autre type est choisi, la valeur retenue partant avec lui. Le serveur refuse
 * en effet les deux erreurs symétriques — un document intervenant sans intervenant, un
 * intervenant posé sur une autre famille — et le formulaire ne peut donc en produire
 * aucune. Les options sont les intervenants CONNUS, toutes études confondues : ceux de
 * l'étude ne sont pas filtrables ici sans relire son JSON, que le serveur resynchronise
 * de toute façon avant de trancher — un contact que HubSpot vient d'associer à la
 * transaction passe ainsi du premier coup.
 *
 * Un type d'AVENANT demande à la place son document d'origine : un document signé de l'étude,
 * d'un type que l'avenant complète. L'intervenant d'un RMAV est celui de son RM.
 *
 * `types` : les types ACTIFS du référentiel, seuls à pouvoir recevoir un document.
 */
export function FormulaireImport({
  onFermer,
  numeroEtudePrerempli,
  types,
}: {
  onFermer: () => void;
  numeroEtudePrerempli: string;
  types: TypeDocument[];
}) {
  const [numero, setNumero] = useState(numeroEtudePrerempli);
  const [typeId, setTypeId] = useState("");
  // Aucune présélection : `""` n'est pas un statut, c'est l'absence de choix.
  const [statut, setStatut] = useState<StatutDocument | "">("");
  const [intervenantId, setIntervenantId] = useState("");
  const [fichier, setFichier] = useState<File | null>(null);
  const [parentId, setParentId] = useState("");
  const [livrableId, setLivrableId] = useState("");
  const typeChoisi = types.find((type) => String(type.id) === typeId);
  const avenant = estTypeAvenant(typeChoisi);
  // MET-20 — un PVFR désigne un livrable de l'étude, choisi parmi ceux de son JSON.
  const documentLivrable = estTypeLivrable(typeChoisi);
  // Un avenant reprend l'intervenant du document qu'il complète : il n'en désigne pas.
  const documentIntervenant = !avenant && estTypeIntervenant(typeChoisi);
  const intervenants = useIntervenants();
  const optionsIntervenants = intervenants.data?.items ?? [];
  // L'étude désignée est celle qui porte EXACTEMENT l'identifiant saisi, résolue pour
  // cette saisie-là : ni « la première étude » quand la saisie est incomplète, ni l'étude
  // de la saisie précédente pendant la frappe.
  const saisieNumero = numero.trim();
  const numeroValide = estIdentifiantEtude(saisieNumero);
  const recherche = useEtudeParNumero(saisieNumero);
  const etude = numeroValide && recherche.isSuccess ? recherche.data : null;
  const importation = useImporterDocument();
  // Documents d'origine possibles : ceux de l'étude que le serveur dit prêts à recevoir ce
  // type d'avenant (`types_avenant_acceptes`). Seul un document signé en accepte : la liste
  // se borne aux signés, sans rien trancher de plus.
  const signes = useDocumentsEtude(avenant && etude ? etude.id : null, { statut: "signe" });
  const parentsPossibles = (signes.data?.items ?? []).filter((document) =>
    (document.types_avenant_acceptes ?? []).some((accepte) => accepte.id === typeChoisi?.id),
  );
  const parentChoisi = parentsPossibles.some((document) => String(document.id) === parentId);
  const refusParent = refusDocumentParent(importation.error);
  const json = useEtudeJson(documentLivrable && etude ? String(etude.id) : "");
  const livrablesPossibles = livrablesDuJson(json.data?.payload);
  const livrableChoisi = livrablesPossibles.some((livrable) => livrable.id === livrableId);
  const refusLivrable = refusChamp(importation.error, "livrable_id");

  const pret =
    fichier !== null &&
    typeId !== "" &&
    statut !== "" &&
    etude !== null &&
    (!documentIntervenant || intervenantId !== "") &&
    (!documentLivrable || livrableChoisi) &&
    (!avenant || parentChoisi);

  function indiceEtude(): string {
    if (saisieNumero === "") {
      return "Identifiant de l'étude, tel qu'il figure en tête du nom de la transaction (3732, ou 41171 pour le BC 1 de la convention cadre 4117).";
    }
    if (!numeroValide) {
      return "Identifiant incomplet ou invalide : 4 chiffres, suivis du numéro de bon de commande pour un BC.";
    }
    if (recherche.isError) return "Impossible de vérifier cet identifiant pour le moment.";
    if (!recherche.isSuccess) return "Recherche de l'étude…";
    if (etude === null) return "Aucune étude ne porte ce numéro.";
    return `Étude ${etude.numero} — transaction ${etude.hubspot_deal_id}`;
  }

  /** Le type commande le champ « Intervenant » : changer de type oublie la personne
   *  choisie, pour qu'un intervenant retenu sur un RM ne parte jamais avec une convention
   *  d'étude — ce que le serveur refuserait, à raison. */
  function choisirType(valeur: string) {
    setTypeId(valeur);
    setIntervenantId("");
    setParentId("");
    setLivrableId("");
  }

  function indiceLivrable(): string | undefined {
    if (etude === null) return "Choisissez d'abord l'étude.";
    if (json.isError) return "Les livrables de l'étude n'ont pas pu être lus.";
    if (json.isSuccess && livrablesPossibles.length === 0) {
      return "Cette étude n'a encore aucun livrable : ils viennent du phasage technique.";
    }
    return undefined;
  }

  function indiceParent(): string | undefined {
    if (etude === null) return "Choisissez d'abord l'étude.";
    if (signes.isSuccess && parentsPossibles.length === 0) {
      return "Aucun document signé de cette étude ne peut recevoir cet avenant.";
    }
    return undefined;
  }

  function indiceIntervenant(): string {
    if (intervenants.isError) {
      return "La liste des intervenants n'a pas pu être lue : réessayez dans quelques instants.";
    }
    if (nomsIndisponibles(intervenants.data)) {
      return "HubSpot n'a pas répondu : les intervenants sont proposés sans leur nom.";
    }
    if (intervenants.isSuccess && optionsIntervenants.length === 0) {
      return `Aucun intervenant n'est connu pour le moment. Associez le contact à la transaction dans HubSpot avec le libellé « ${libelleRole("intervenant")} », puis resynchronisez l'étude depuis sa fiche.`;
    }
    return `La liste réunit les intervenants connus de toutes les études : choisissez celui de cette étude-ci, le fichier est déposé dans son dossier. S'il n'y figure pas, associez-le à la transaction dans HubSpot avec le libellé « ${libelleRole("intervenant")} », puis resynchronisez l'étude depuis sa fiche.`;
  }

  function envoyer() {
    if (!fichier || !etude || statut === "") return;
    const formulaire = new FormData();
    formulaire.append("fichier", fichier);
    formulaire.append("etude_id", String(etude.id));
    formulaire.append("type_document_id", typeId);
    // Valeur SANS accent (`envoye`, `signe`) : le libellé accentué est un affichage.
    formulaire.append("statut", statut);
    // Le champ n'est ENVOYÉ que pour la famille qui l'attend : sur une autre, même vide,
    // il vaudrait un intervenant fourni et ferait refuser l'import.
    if (documentIntervenant) formulaire.append("hubspot_contact_id", intervenantId);
    // De même pour le document d'origine : attendu d'un avenant, refusé de tout autre type.
    if (avenant) formulaire.append("document_parent_id", parentId);
    // De même pour le livrable : attendu d'un document de livrable, refusé de tout autre type.
    if (documentLivrable) formulaire.append("livrable_id", livrableId);
    importation.mutate(formulaire, { onSuccess: onFermer });
  }

  return (
    <Modal
      titre="Importer un document"
      description="Le fichier est déposé dans le dossier Drive de l'étude, créé s'il n'existe pas encore."
      onFermer={onFermer}
      actions={
        <>
          <Button variante="secondaire" onClick={onFermer}>
            Annuler
          </Button>
          <Button
            variante="primaire"
            disabled={!pret || importation.isPending}
            onClick={envoyer}
          >
            {importation.isPending ? "Import en cours…" : "Importer"}
          </Button>
        </>
      }
    >
      <div className="grid gap-3">
        <Field libelle="Étude de rattachement" indice={indiceEtude()}>
          {(id) => (
            <Input
              id={id}
              value={numero}
              aria-invalid={(saisieNumero !== "" && !numeroValide) || undefined}
              inputMode="numeric"
              maxLength={8}
              placeholder="0421"
              onChange={(e) => setNumero(e.target.value)}
            />
          )}
        </Field>

        <ChampTypeDocument types={types} valeur={typeId} onChoisir={choisirType} />

        {/* Demandé quand, et seulement quand, le type choisi appartient à la famille
            « intervenant » : un document d'une autre famille n'en désigne aucun. */}
        {documentIntervenant && (
          <Field libelle="Intervenant de l'étude" indice={indiceIntervenant()}>
            {(id) => (
              <Select
                id={id}
                value={intervenantId}
                onChange={(e) => setIntervenantId(e.target.value)}
              >
                <option value="">Choisir un intervenant…</option>
                {optionsIntervenants.map((intervenant) => (
                  <option
                    key={intervenant.hubspot_contact_id}
                    value={intervenant.hubspot_contact_id}
                  >
                    {libelleIntervenant(intervenant)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}

        {documentLivrable && (
          <Field libelle="Livrable" indice={indiceLivrable()} erreur={refusLivrable}>
            {(id) => (
              <Select
                id={id}
                value={livrableChoisi ? livrableId : ""}
                disabled={etude === null}
                aria-invalid={refusLivrable !== null || undefined}
                onChange={(e) => setLivrableId(e.target.value)}
              >
                <option value="">Choisir un livrable…</option>
                {livrablesPossibles.map((livrable) => (
                  <option key={livrable.id} value={livrable.id}>
                    {libelleOptionLivrable(livrable)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}

        {avenant && (
          <Field libelle="Document d'origine" indice={indiceParent()} erreur={refusParent}>
            {(id) => (
              <Select
                id={id}
                value={parentChoisi ? parentId : ""}
                disabled={etude === null}
                aria-invalid={refusParent !== null || undefined}
                onChange={(e) => setParentId(e.target.value)}
              >
                <option value="">Choisir un document signé…</option>
                {parentsPossibles.map((document) => (
                  <option key={document.id} value={String(document.id)}>
                    {document.nom_fichier}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}

        {/* Liste des statuts existants, dans l'ordre du cycle de vie, libellés accentués
            (« Envoyé », « Signé ») pour des valeurs qui ne le sont jamais. Aucune option
            n'est présélectionnée : le statut atteste l'état réel du document importé, il ne
            se devine pas. */}
        <Field
          libelle="Statut du document"
          indice={
            statut === ""
              ? "À choisir : un document ne s'importe pas sans son statut."
              : "Modifiable ensuite depuis la liste, statut par statut."
          }
        >
          {(id) => (
            <Select
              id={id}
              value={statut}
              onChange={(e) => setStatut(e.target.value as StatutDocument | "")}
            >
              <option value="">Choisir un statut…</option>
              {STATUTS_DOCUMENT.map((valeur) => (
                <option key={valeur} value={valeur}>
                  {libelleStatut(valeur)}
                </option>
              ))}
            </Select>
          )}
        </Field>

        <ChampFichier
          libelle="Fichier"
          // Confort seulement : la liste blanche fait foi côté serveur (FORMATS_IMPORT).
          accept=".pdf,.docx,.xlsx,.pptx,.odt,.ods,.odp,.doc,.xls,.ppt,.png,.jpg,.jpeg"
          onChoisir={setFichier}
        />

        {importation.error && refusParent === null && refusLivrable === null && (
          <ErreurImport erreur={importation.error} documentIntervenant={documentIntervenant} />
        )}
      </div>
    </Modal>
  );
}

/**
 * Refus d'un import portant sur l'intervenant (MET-16), dits en langage métier.
 *
 * Le serveur répond `422` sur le champ `hubspot_contact_id` avec un motif machine ; ce
 * motif, et non le texte, décide du message — un libellé change, un code est un contrat.
 * Chaque message dit OÙ se fait la correction : dans le formulaire pour un choix manquant
 * ou de trop, DANS HUBSPOT quand le contact n'intervient pas sur l'étude ou n'a pas de
 * nom — ETIC Docs ne peut rien y faire, et réessayer à l'identique échouerait.
 */
const REFUS_INTERVENANT: Record<string, { titre: string; message: string }> = {
  intervenant_obligatoire: {
    titre: "Intervenant à choisir",
    message:
      "Un récapitulatif de mission, comme son avenant, est le document d'un intervenant " +
      "de l'étude : choisissez-le avant d'importer.",
  },
  intervenant_non_attendu: {
    titre: "Ce type de document ne désigne pas d'intervenant",
    message:
      "Seuls les récapitulatifs de mission et leurs avenants sont rattachés à une " +
      "personne. Choisissez un type de cette famille, ou importez ce document sans " +
      "intervenant.",
  },
  intervenant_hors_etude: {
    titre: "Ce contact n'est pas intervenant de cette étude",
    message:
      "HubSpot ne le compte pas parmi les intervenants de l'étude. La correction se fait " +
      `dans HubSpot : associez-le à la transaction avec le libellé « ${libelleRole("intervenant")} », ` +
      "puis relancez l'import. Rien n'a été déposé.",
  },
  intervenant_sans_nom: {
    titre: "Fiche HubSpot incomplète",
    message:
      "Ce contact n'a ni prénom ni nom dans HubSpot : son dossier ne désignerait " +
      "personne. Complétez sa fiche dans HubSpot, puis relancez l'import. Rien n'a été " +
      "déposé.",
  },
};

/**
 * Refus qui tient au document d'origine d'un avenant, message du serveur : `422` sur le champ,
 * `409 document_parent_non_signe`, ou `404` sur un document qui n'est pas de l'étude.
 */
function refusDocumentParent(erreur: unknown): string | null {
  const refus = refusChamp(erreur, "document_parent_id", ["document_parent_non_signe"]);
  if (refus !== null) return refus;
  return erreur instanceof ApiError &&
    erreur.status === 404 &&
    erreur.details?.["document_parent_id"] !== undefined
    ? erreur.message
    : null;
}

function ErreurImport({
  erreur,
  documentIntervenant,
}: {
  erreur: unknown;
  documentIntervenant: boolean;
}) {
  if (erreur instanceof ApiError) {
    const motif = erreursChamps(erreur).find(
      (champ) => champ.chemin === "body.hubspot_contact_id" && champ.type !== null,
    );
    const refus = motif?.type ? REFUS_INTERVENANT[motif.type] : undefined;
    if (refus) return <AlerteRefus titre={refus.titre} message={refus.message} />;
    // Un import intervenant lit le prénom et le nom dans HubSpot, le temps de nommer le
    // dossier de dépôt : le CRM muet, l'import s'arrête AVANT tout dépôt. Pour un autre
    // document, ou le Drive indisponible, l'état commun le dit sans se tromper de cause.
    if (
      documentIntervenant &&
      erreur.estServiceExterneIndisponible &&
      erreur.details?.["service"] === "hubspot"
    ) {
      return (
        <AlerteRefus
          titre="HubSpot est injoignable"
          message={
            "Le dossier de l'intervenant porte son prénom et son nom, lus dans HubSpot, " +
            "qui ne répond pas. Rien n'a été déposé : réessayez dans quelques instants."
          }
        />
      );
    }
  }
  return <ErrorState erreur={erreur} compact />;
}

function AlerteRefus({ titre, message }: { titre: string; message: string }) {
  return (
    <div role="alert" className="rounded-lg border border-danger/30 bg-danger/5 px-4 py-3">
      <p className="text-sm font-semibold text-danger">{titre}</p>
      <p className="mt-1 max-w-prose text-sm text-ink">{message}</p>
    </div>
  );
}
