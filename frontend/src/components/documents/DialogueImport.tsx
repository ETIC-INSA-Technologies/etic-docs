import {
  Alert,
  AlertDescription,
  AlertTitle,
  DatePicker,
  FileDropZone,
  FormDialog,
  FormField,
  Input,
  NO_AUTOFILL,
  SearchSelect,
  SelectField,
  SelectedFile,
  ecrireDateIso,
  lireDateIso,
} from "@etic-insa/ui";
import { ErreurApi, erreursChamps } from "@etic-insa/auth";
import { useState } from "react";
import { useDocumentsEtude, useImporterDocument } from "../../hooks/useDocuments";
import { useEtudeJson, useIntervenants } from "../../hooks/useEtudes";
import { refusChamp } from "../../lib/erreurs";
import { nomEtude } from "../../lib/etudes";
import { nomsIndisponibles } from "../../lib/intervenants";
import { STATUTS_DOCUMENT, libelleRole, libelleStatut } from "../../lib/libelles";
import { libelleOptionLivrable, livrablesDuJson } from "../../lib/livrables";
import {
  estTypeAvenant,
  estTypeIntervenant,
  estTypeLivrable,
  libelleTypeDocument,
  typesPourImport,
} from "../../lib/typesDocument";
import type { Document, IntervenantConnu, StatutDocument, TypeDocument } from "../../types/api";
import { ChampIntervenant } from "./ChampIntervenant";
import { rechercherEtudes, type EtudeDesignee } from "./recherches";

/** Une étude désignée à l'import : ce que la liste des études et la fiche en connaissent. */
export type EtudeImport = EtudeDesignee;

/** Formats proposés au choix du fichier : un confort, la liste blanche du serveur fait foi. */
const FORMATS = {
  "application/pdf": [".pdf"],
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": [".docx"],
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [".xlsx"],
  "application/vnd.openxmlformats-officedocument.presentationml.presentation": [".pptx"],
  "application/vnd.oasis.opendocument.text": [".odt"],
  "application/vnd.oasis.opendocument.spreadsheet": [".ods"],
  "application/vnd.oasis.opendocument.presentation": [".odp"],
  "application/msword": [".doc"],
  "application/vnd.ms-excel": [".xls"],
  "application/vnd.ms-powerpoint": [".ppt"],
  "image/png": [".png"],
  "image/jpeg": [".jpg", ".jpeg"],
};

/**
 * Refus d'un import portant sur l'intervenant (MET-16), dits en langage métier. Le motif
 * machine du serveur, et non son texte, décide du message ; chacun dit OÙ se fait la
 * correction : dans le formulaire, ou dans HubSpot quand le contact n'intervient pas sur
 * l'étude ou n'a pas de nom.
 */
const REFUS_INTERVENANT: Record<string, { titre: string; message: string }> = {
  intervenant_obligatoire: {
    titre: "Intervenant à choisir",
    message:
      "Un récapitulatif de mission, comme son avenant, est le document d'un intervenant " +
      "de l'étude\xa0: choisissez-le avant d'importer.",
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
      `dans HubSpot\xa0: associez-le à la transaction avec le libellé « ${libelleRole("intervenant")} », ` +
      "puis relancez l'import. Rien n'a été déposé.",
  },
  intervenant_sans_nom: {
    titre: "Fiche HubSpot incomplète",
    message:
      "Ce contact n'a ni prénom ni nom dans HubSpot\xa0: son dossier ne désignerait " +
      "personne. Complétez sa fiche dans HubSpot, puis relancez l'import. Rien n'a été " +
      "déposé.",
  },
};

/** Le refus d'un import qui tient à l'intervenant, traduit, ou `null`. */
function refusIntervenant(
  erreur: unknown,
  documentIntervenant: boolean,
): { titre: string; message: string } | null {
  if (!(erreur instanceof ErreurApi)) return null;
  const motif = erreursChamps(erreur).find(
    (champ) => champ.chemin === "body.hubspot_contact_id" && champ.type !== null,
  );
  const refus = motif?.type ? REFUS_INTERVENANT[motif.type] : undefined;
  if (refus) return refus;
  // Le dossier d'un intervenant porte son nom, lu dans HubSpot : le CRM muet, l'import s'arrête
  // AVANT tout dépôt. Pour un autre document, le bandeau commun le dit sans se tromper de cause.
  if (documentIntervenant && erreur.serviceIndisponible && erreur.details?.["service"] === "hubspot") {
    return {
      titre: "HubSpot est injoignable",
      message:
        "Le dossier de l'intervenant porte son prénom et son nom, lus dans HubSpot, qui ne " +
        "répond pas. Rien n'a été déposé\xa0: réessayez dans quelques instants.",
    };
  }
  return null;
}

/** Refus qui tient au document d'origine d'un avenant : `422` sur le champ, `409
 *  document_parent_non_signe`, ou `404` sur un document qui n'est pas de l'étude. */
/** Ce qui reste du nom saisi sans l'extension du fichier déposé ni point ou espace final : vide,
 *  le serveur retomberait sur le nom standard (`nommage.nom_saisi_vide`). */
function nomSansExtension(nom: string, depose: string): string {
  const extension = /\.[^.]*$/.exec(depose)?.[0] ?? "";
  const base =
    extension && nom.toLowerCase().endsWith(extension.toLowerCase())
      ? nom.slice(0, -extension.length)
      : nom;
  return base.replace(/[\s.]+$/, "").trim();
}

function refusDocumentParent(erreur: unknown): string | null {
  const refus = refusChamp(erreur, "document_parent_id", ["document_parent_non_signe"]);
  if (refus !== null) return refus;
  return erreur instanceof ErreurApi &&
    erreur.status === 404 &&
    erreur.details?.["document_parent_id"] !== undefined
    ? erreur.message
    : null;
}

/**
 * ADM-02 — import d'un document non généré par ETIC Docs : le fichier est déposé dans le dossier
 * Drive de l'étude, créé s'il n'existe pas encore.
 *
 * Le fichier d'abord, puis l'étude (cherchée par son numéro ou son nom, jamais tapée), le type,
 * le champ que le type demande, et le statut, choisi sans présélection (décision §15.3) : le
 * statut atteste l'état réel du document importé, il ne se devine pas. Signé, il demande sa
 * date de signature (§15.16), celle que citeront ses avenants : ni future, ni présumée.
 *
 * Selon le type : l'INTERVENANT pour la famille intervenant hors avenant (MET-16), le LIVRABLE
 * pour un document de livrable (MET-20), le DOCUMENT D'ORIGINE pour un avenant (§5.3). Changer
 * de type les oublie, et chacun n'est envoyé que pour le type qui l'attend : le serveur refuse
 * les deux erreurs symétriques.
 *
 * `types` : les types non archivés, seuls à recevoir un document. `etude` : l'étude préremplie
 * (filtre de la liste, fiche d'étude).
 */
export function DialogueImport({
  ouvert,
  onOuvertChange,
  types,
  etude: etudeInitiale = null,
  onImporte,
}: {
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
  types: readonly TypeDocument[];
  etude?: EtudeImport | null;
  onImporte?: (document: Document) => void;
}) {
  const [fichier, setFichier] = useState<File | null>(null);
  // `undefined` tant que rien n'est choisi : l'étude préremplie, qui peut arriver après
  // l'ouverture (étude du filtre encore en lecture), s'applique alors.
  const [etudeChoisie, setEtude] = useState<EtudeImport | null | undefined>(undefined);
  const etude = etudeChoisie === undefined ? etudeInitiale : etudeChoisie;
  const [typeId, setTypeId] = useState("");
  // Aucune présélection : `""` n'est pas un statut, c'est l'absence de choix.
  const [statut, setStatut] = useState<StatutDocument | "">("");
  // Date ISO (`2026-03-02`), `""` sans date ; une saisie illisible ou future bloque l'envoi.
  const [signeLe, setSigneLe] = useState("");
  const [aujourdhui] = useState(() => new Date());
  const signe = statut === "signe";
  const [intervenant, setIntervenant] = useState<IntervenantConnu | null>(null);
  const [parentId, setParentId] = useState("");
  const [livrableId, setLivrableId] = useState("");
  // Vide : le serveur nomme le fichier comme un document généré du même type.
  const [nom, setNom] = useState("");
  const nomSaisi = nom.trim();

  const typeChoisi = types.find((type) => String(type.id) === typeId);
  const avenant = estTypeAvenant(typeChoisi);
  const documentLivrable = estTypeLivrable(typeChoisi);
  // Un avenant reprend l'intervenant du document qu'il complète : il n'en désigne pas.
  const documentIntervenant = !avenant && estTypeIntervenant(typeChoisi);
  // L'autre document n'a pas de nom standard : le nom saisi est le seul à dire ce qu'il est.
  const horsCategorie = typeChoisi?.hors_categorie === true;
  // Le nom standard n'est montré que là où il ne dépend que de l'étude et du type : le numéro
  // d'un RM ou le rang d'un avenant, le serveur seul les connaît.
  const nomStandard =
    etude && typeChoisi && !(avenant || documentLivrable || documentIntervenant)
      ? `${etude.numero} - ${libelleTypeDocument(typeChoisi)}`
      : "Nom standard d'ETIC Docs";

  const intervenants = useIntervenants();
  const importation = useImporterDocument();
  // Documents d'origine possibles : ceux de l'étude que le serveur dit prêts à recevoir ce
  // type d'avenant (`types_avenant_acceptes`) ; seul un document signé en accepte.
  // Rien n'est lu dialogue fermé : il reste monté, et ses lectures suivraient chaque geste.
  const signes = useDocumentsEtude(ouvert && avenant && etude ? etude.id : null, {
    statut: "signe",
  });
  const parentsPossibles = (signes.data?.items ?? []).filter((document) =>
    (document.types_avenant_acceptes ?? []).some((accepte) => accepte.id === typeChoisi?.id),
  );
  const parentChoisi = parentsPossibles.some((document) => String(document.id) === parentId);
  const json = useEtudeJson(ouvert && documentLivrable && etude ? String(etude.id) : "");
  const livrablesPossibles = livrablesDuJson(json.data?.payload);
  const livrableChoisi = livrablesPossibles.some((livrable) => livrable.id === livrableId);

  // Refus traduits, dits sur leur champ ou dans l'encadré de l'intervenant ; tout autre échec va
  // au bandeau d'erreur du dialogue.
  const refusParent = refusDocumentParent(importation.error);
  const refusLivrable = refusChamp(importation.error, "livrable_id");
  const refusPersonne = refusIntervenant(importation.error, documentIntervenant);
  const refusSigneLe = refusChamp(importation.error, "signe_le");
  const refusNom = refusChamp(importation.error, "nom");
  const estRefusTraduit = (erreur: unknown) =>
    refusDocumentParent(erreur) !== null ||
    refusChamp(erreur, "livrable_id") !== null ||
    refusChamp(erreur, "signe_le") !== null ||
    refusChamp(erreur, "nom") !== null ||
    refusIntervenant(erreur, documentIntervenant) !== null;

  const modifie =
    fichier !== null ||
    (etudeChoisie !== undefined && etudeChoisie?.id !== etudeInitiale?.id) ||
    typeId !== "" ||
    statut !== "" ||
    (signe && signeLe !== "") ||
    intervenant !== null ||
    nomSaisi !== "";

  function verrou(): string | undefined {
    if (!fichier) return "Choisissez le fichier à importer.";
    if (!etude) return "Choisissez l'étude.";
    if (!typeChoisi) return "Choisissez le type de document.";
    if (documentIntervenant && !intervenant) return "Choisissez l'intervenant.";
    if (documentLivrable && !livrableChoisi) return "Choisissez le livrable.";
    if (avenant && !parentChoisi) return "Choisissez le document d'origine.";
    if (statut === "") return "Choisissez le statut du document.";
    if (signe && signeLe === "") return "Indiquez la date de signature.";
    if (horsCategorie && nomSansExtension(nomSaisi, fichier.name) === "") {
      return "Nommez le document.";
    }
    return undefined;
  }

  /** Le type commande les champs qui suivent : en changer oublie ce qui y était choisi, pour
   *  qu'un intervenant retenu sur un RM ne parte jamais avec une convention d'étude. */
  function choisirType(valeur: string) {
    setTypeId(valeur);
    setIntervenant(null);
    setParentId("");
    setLivrableId("");
  }

  function choisirEtude(valeur: EtudeImport | null) {
    setEtude(valeur);
    setParentId("");
    setLivrableId("");
  }

  async function envoyer() {
    if (!fichier || !etude || statut === "" || !typeChoisi) return false;
    const formulaire = new FormData();
    formulaire.append("fichier", fichier);
    formulaire.append("etude_id", String(etude.id));
    formulaire.append("type_document_id", typeId);
    // Valeur SANS accent (`envoye`, `signe`) : le libellé accentué est un affichage.
    formulaire.append("statut", statut);
    if (signe) formulaire.append("signe_le", signeLe);
    // Chaque champ conditionnel n'est ENVOYÉ que pour le type qui l'attend : sur un autre,
    // même vide, il ferait refuser l'import.
    if (documentIntervenant && intervenant) {
      formulaire.append("hubspot_contact_id", intervenant.hubspot_contact_id);
    }
    if (avenant) formulaire.append("document_parent_id", parentId);
    if (documentLivrable) formulaire.append("livrable_id", livrableId);
    if (nomSaisi !== "") formulaire.append("nom", nomSaisi);
    let importe: Document;
    try {
      importe = await importation.mutateAsync(formulaire);
    } catch (erreur) {
      if (estRefusTraduit(erreur)) return false;
      throw erreur;
    }
    onImporte?.(importe);
  }

  function descriptionIntervenant(): string {
    if (intervenants.isError) {
      return "La liste des intervenants n'a pas pu être lue\xa0: réessayez dans quelques instants.";
    }
    if (nomsIndisponibles(intervenants.data)) {
      return "HubSpot n'a pas répondu\xa0: les intervenants sont proposés sans leur nom.";
    }
    const consigneHubspot = `associez-le à la transaction dans HubSpot avec le libellé « ${libelleRole("intervenant")} », puis synchronisez l'étude depuis sa fiche.`;
    if (intervenants.isSuccess && intervenants.data.items.length === 0) {
      return `Aucun intervenant n'est connu pour le moment\xa0: ${consigneHubspot}`;
    }
    return `Famille « ${typeChoisi?.famille_libelle ?? ""} »\xa0: le document d'un intervenant, déposé dans son dossier. La liste réunit les intervenants connus de toutes les études\xa0: choisissez celui de cette étude-ci. S'il n'y figure pas, ${consigneHubspot}`;
  }

  function descriptionLivrable(): string | undefined {
    if (etude === null) return "Choisissez d'abord l'étude.";
    if (json.isError) return "Les livrables de l'étude n'ont pas pu être lus.";
    if (json.isSuccess && livrablesPossibles.length === 0) {
      return "Cette étude n'a encore aucun livrable\xa0: ils viennent de l'analyse d'un document.";
    }
    return undefined;
  }

  function descriptionParent(): string | undefined {
    if (etude === null) return "Choisissez d'abord l'étude.";
    if (signes.isSuccess && parentsPossibles.length === 0) {
      return "Aucun document signé de cette étude ne peut recevoir cet avenant.";
    }
    return undefined;
  }

  return (
    <FormDialog
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      modifie={modifie}
      titre="Importer un document"
      description="Le fichier est déposé dans le dossier Drive de l'étude, créé s'il n'existe pas encore."
      libelleEnvoyer="Importer"
      verrouEnvoi={verrou()}
      taille="lg"
      onEnvoyer={envoyer}
    >
      <FormField libelle="Fichier" obligatoire>
        {fichier ? (
          <SelectedFile fichier={fichier} onChanger={() => setFichier(null)} />
        ) : (
          <FileDropZone
            accepter={FORMATS}
            onChoisir={(fichiers) => setFichier(fichiers[0] ?? null)}
          />
        )}
      </FormField>

      <FormField
        libelle="Étude"
        obligatoire
        description={etude ? undefined : "Par son numéro ou le nom de sa transaction."}
      >
        <SearchSelect<EtudeImport>
          valeur={etude}
          onValeurChange={choisirEtude}
          rechercher={rechercherEtudes}
          libelleElement={nomEtude}
          idElement={(choisie) => String(choisie.id)}
          placeholder="Numéro ou nom de l'étude"
          vide="Aucune étude ne correspond."
        />
      </FormField>

      <SelectField
        libelle="Type de document"
        obligatoire
        valeur={typeId || null}
        onValeurChange={choisirType}
        options={typesPourImport(types).map((type) => ({
          valeur: String(type.id),
          libelle: libelleTypeDocument(type),
        }))}
        placeholder="Choisir un type…"
      />

      {documentIntervenant && (
        <FormField libelle="Intervenant de l'étude" obligatoire description={descriptionIntervenant()}>
          <ChampIntervenant
            valeur={intervenant}
            onValeurChange={setIntervenant}
            placeholder="Nom de l'intervenant"
          />
        </FormField>
      )}

      {documentLivrable && (
        <SelectField
          libelle="Livrable"
          obligatoire
          description={descriptionLivrable()}
          erreur={refusLivrable}
          valeur={livrableChoisi ? livrableId : null}
          onValeurChange={setLivrableId}
          desactive={etude === null}
          options={livrablesPossibles.map((livrable) => ({
            valeur: livrable.id,
            libelle: libelleOptionLivrable(livrable),
          }))}
          placeholder="Choisir un livrable…"
        />
      )}

      {avenant && (
        <SelectField
          libelle="Document d'origine"
          obligatoire
          description={descriptionParent()}
          erreur={refusParent}
          valeur={parentChoisi ? parentId : null}
          onValeurChange={setParentId}
          desactive={etude === null}
          options={parentsPossibles.map((document) => ({
            valeur: String(document.id),
            libelle: document.nom_fichier,
          }))}
          placeholder="Choisir un document signé…"
        />
      )}

      <SelectField
        libelle="Statut du document"
        obligatoire
        description={
          statut === "" ? "À choisir\xa0: un document ne s'importe pas sans son statut." : undefined
        }
        valeur={statut || null}
        onValeurChange={setStatut}
        options={STATUTS_DOCUMENT.map((valeur) => ({ valeur, libelle: libelleStatut(valeur) }))}
        placeholder="Choisir un statut…"
      />

      {signe && (
        <FormField libelle="Date de signature" obligatoire erreur={refusSigneLe}>
          <DatePicker
            valeur={lireDateIso(signeLe)}
            dateMax={aujourdhui}
            listesMoisAnnee
            onValeurChange={(date, details) =>
              setSigneLe(details.invalide ? "" : (ecrireDateIso(date) ?? ""))
            }
          />
        </FormField>
      )}

      <FormField
        libelle="Nom du fichier"
        obligatoire={horsCategorie}
        description={
          horsCategorie
            ? "L'extension est ajoutée."
            : "Vide : nommé comme un document généré. L'extension est ajoutée."
        }
        erreur={refusNom}
      >
        <Input
          value={nom}
          maxLength={255}
          {...NO_AUTOFILL}
          placeholder={horsCategorie ? "Nom du document" : nomStandard}
          onChange={(e) => setNom(e.target.value)}
        />
      </FormField>

      {refusPersonne && (
        <Alert variant="destructive">
          <AlertTitle>{refusPersonne.titre}</AlertTitle>
          <AlertDescription>{refusPersonne.message}</AlertDescription>
        </Alert>
      )}
    </FormDialog>
  );
}
