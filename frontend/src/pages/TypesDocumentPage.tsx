import { useState } from "react";
import { PermissionGate } from "../auth/PermissionGate";
import { RequirePermission } from "../auth/RequirePermission";
import { PERMISSION_MANAGE, PERMISSION_READ } from "../auth/permissions";
import { useAuth } from "../auth/context";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card, CardBody, CardHeader } from "../components/Card";
import { ErrorState } from "../components/ErrorState";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Input, Select, Textarea } from "../components/Field";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { Table, Td, Th, Tr } from "../components/Table";
import {
  useBalises,
  useCreerTypeDocument,
  useModifierTypeDocument,
  useRemplacerBalises,
  useTypesDocument,
} from "../hooks/useTypesDocument";
import {
  FAMILLES_DOCUMENT,
  ROLES_DESTINATAIRE,
  libelleFamille,
  libelleRole,
} from "../lib/libelles";
import { analyserBalises } from "../lib/balises";
import type { FamilleDocument, RoleDestinataire, TypeDocument } from "../types/api";

/**
 * ADM-03 — Référentiel des types de documents : propriétés du type, template
 * Drive associé, balises.
 *
 * Deux règles structurent l'écran :
 *   • un type ne se supprime pas, il se DÉSACTIVE (`actif: false`). L'API
 *     n'expose aucune route de suppression et cette page n'en propose pas ;
 *   • le rôle destinataire est un rôle MÉTIER (§5.2). Les noms internes HubSpot
 *     (`signataire`, `signataire_decideur`) n'apparaissent jamais côté front —
 *     la traduction est le monopole du backend (MET-03).
 */
export function TypesDocumentPage() {
  return (
    <RequirePermission anyOf={[PERMISSION_READ, PERMISSION_MANAGE]}>
      <Referentiel />
    </RequirePermission>
  );
}

/** Formulaire de type, partagé par la création et la modification. */
interface SaisieType {
  code: string;
  libelle: string;
  famille: FamilleDocument;
  role_destinataire: RoleDestinataire;
  template_drive_file_id: string;
}

const SAISIE_VIDE: SaisieType = {
  code: "",
  libelle: "",
  famille: "contractuel",
  role_destinataire: "signataire",
  template_drive_file_id: "",
};

function Referentiel() {
  // Référentiel entier, actifs ET désactivés : la page affiche l'état de chacun,
  // sans quoi une désactivation serait irréversible depuis l'interface.
  const types = useTypesDocument();
  const [typeSelectionne, setTypeSelectionne] = useState<number | null>(null);
  const [creationOuverte, setCreationOuverte] = useState(false);
  const [typeEnEdition, setTypeEnEdition] = useState<TypeDocument | null>(null);

  return (
    <>
      <PageHeader
        titre="Types de documents"
        description="Référentiel configurable : code, libellé, famille, rôle destinataire par défaut, template Drive et balises de génération."
        actions={
          <PermissionGate
            anyOf={[PERMISSION_MANAGE]}
            sinon={
              <span className="text-xs text-muted">
                La configuration du référentiel requiert le droit eticdocs.manage.
              </span>
            }
          >
            <Button variante="primaire" onClick={() => setCreationOuverte(true)}>
              Nouveau type
            </Button>
          </PermissionGate>
        }
      />

      <Card>
        <EtatRequete
          chargement={types.isPending}
          erreur={types.error}
          vide={(types.data?.length ?? 0) === 0}
          onReessayer={() => void types.refetch()}
          titreVide="Référentiel vide"
          descriptionVide="Aucun type de document n'est enregistré. Le référentiel en contient six par défaut : CE, CC, BC, FA, FI et FS."
          lignesSquelette={6}
        >
          <Table>
            <thead>
              <tr>
                <Th>Code</Th>
                <Th>Libellé</Th>
                <Th>Famille</Th>
                <Th>Rôle destinataire</Th>
                <Th>Template Drive</Th>
                <Th>État</Th>
                <Th />
              </tr>
            </thead>
            <tbody>
              {(types.data ?? []).map((type) => (
                <LigneType
                  key={type.id}
                  type={type}
                  balisesOuvertes={typeSelectionne === type.id}
                  onBasculerBalises={() =>
                    setTypeSelectionne((actuel) => (actuel === type.id ? null : type.id))
                  }
                  onEditer={() => setTypeEnEdition(type)}
                />
              ))}
            </tbody>
          </Table>
        </EtatRequete>
      </Card>

      {typeSelectionne !== null && (
        <div className="mt-4">
          <Balises typeId={typeSelectionne} />
        </div>
      )}

      <ModaleType
        ouvert={creationOuverte}
        type={null}
        onFermer={() => setCreationOuverte(false)}
      />
      <ModaleType
        ouvert={typeEnEdition !== null}
        type={typeEnEdition}
        onFermer={() => setTypeEnEdition(null)}
      />
    </>
  );
}

function LigneType({
  type,
  balisesOuvertes,
  onBasculerBalises,
  onEditer,
}: {
  type: TypeDocument;
  balisesOuvertes: boolean;
  onBasculerBalises: () => void;
  onEditer: () => void;
}) {
  const { hasPermission } = useAuth();
  const peutEcrire = hasPermission(PERMISSION_MANAGE);
  const modification = useModifierTypeDocument();

  return (
    <Tr>
      <Td className="font-mono font-medium text-ink">{type.code}</Td>
      <Td>{type.libelle}</Td>
      <Td>{libelleFamille(type.famille)}</Td>
      {/* §5.2 : rôle MÉTIER. Le nom interne HubSpot n'apparaît jamais côté front. */}
      <Td>{libelleRole(type.role_destinataire)}</Td>
      <Td className="font-mono text-xs text-muted">{type.template_drive_file_id ?? "aucun"}</Td>
      <Td>
        {type.actif ? <Badge ton="ok">Actif</Badge> : <Badge ton="neutre">Désactivé</Badge>}
      </Td>
      <Td>
        <div className="flex flex-wrap justify-end gap-1">
          <Button taille="sm" variante="discret" onClick={onBasculerBalises}>
            {balisesOuvertes ? "Masquer les balises" : "Balises"}
          </Button>
          {peutEcrire && (
            <>
              <Button taille="sm" variante="discret" onClick={onEditer}>
                Modifier
              </Button>
              {/* Désactivation LOGIQUE : les documents déjà classés continuent de
                  désigner leur type. Aucune suppression n'existe au contrat. */}
              <Button
                taille="sm"
                variante="discret"
                disabled={modification.isPending}
                onClick={() =>
                  modification.mutate({ id: type.id, corps: { actif: !type.actif } })
                }
              >
                {type.actif ? "Désactiver" : "Réactiver"}
              </Button>
            </>
          )}
        </div>
        {modification.error && (
          <div className="mt-2">
            <ErrorState erreur={modification.error} compact />
          </div>
        )}
      </Td>
    </Tr>
  );
}

/**
 * Création et modification partagent le même formulaire : les champs sont les
 * mêmes, seul `code` est figé après création (le changer romprait la lecture des
 * documents déjà classés — il est d'ailleurs absent du schéma de modification).
 */
function ModaleType({
  ouvert,
  type,
  onFermer,
}: {
  ouvert: boolean;
  type: TypeDocument | null;
  onFermer: () => void;
}) {
  const creation = useCreerTypeDocument();
  const modification = useModifierTypeDocument();
  const mutation = type === null ? creation : modification;

  const [saisie, setSaisie] = useState<SaisieType>(SAISIE_VIDE);
  // Réinitialise la saisie à chaque ouverture : une modale rouverte ne doit pas
  // reproposer le contenu de la précédente.
  const [cleOuverture, setCleOuverture] = useState<string | null>(null);
  const cle = `${ouvert}-${type?.id ?? "nouveau"}`;
  if (ouvert && cleOuverture !== cle) {
    setCleOuverture(cle);
    setSaisie(
      type === null
        ? SAISIE_VIDE
        : {
            code: type.code,
            libelle: type.libelle,
            famille: type.famille,
            role_destinataire: type.role_destinataire,
            template_drive_file_id: type.template_drive_file_id ?? "",
          },
    );
    mutation.reset();
  }

  const complet = saisie.libelle.trim() !== "" && (type !== null || saisie.code.trim() !== "");

  function enregistrer() {
    // Le template est facultatif : une chaîne vide vaut « aucun template », donc
    // `null` au contrat — et non la chaîne vide, que le backend stockerait.
    const template = saisie.template_drive_file_id.trim() || null;
    if (type === null) {
      creation.mutate(
        {
          code: saisie.code.trim(),
          libelle: saisie.libelle.trim(),
          famille: saisie.famille,
          role_destinataire: saisie.role_destinataire,
          template_drive_file_id: template,
        },
        { onSuccess: onFermer },
      );
    } else {
      modification.mutate(
        {
          id: type.id,
          corps: {
            libelle: saisie.libelle.trim(),
            famille: saisie.famille,
            role_destinataire: saisie.role_destinataire,
            template_drive_file_id: template,
          },
        },
        { onSuccess: onFermer },
      );
    }
  }

  return (
    <Modal
      ouvert={ouvert}
      titre={type === null ? "Nouveau type de document" : `Modifier le type ${type.code}`}
      description="Le code identifie le type dans l'explorateur et la carte HubSpot ; il n'est plus modifiable après création."
      onFermer={onFermer}
      actions={
        <>
          <Button variante="secondaire" onClick={onFermer}>
            Annuler
          </Button>
          <Button
            variante="primaire"
            disabled={!complet || mutation.isPending}
            onClick={enregistrer}
          >
            {mutation.isPending ? "Enregistrement…" : "Enregistrer"}
          </Button>
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field libelle="Code" indice="Court, en majuscules : CE, CC, BC, FA…">
          {(id) => (
            <Input
              id={id}
              value={saisie.code}
              maxLength={20}
              disabled={type !== null}
              onChange={(e) => setSaisie({ ...saisie, code: e.target.value })}
            />
          )}
        </Field>

        <Field libelle="Libellé affiché">
          {(id) => (
            <Input
              id={id}
              value={saisie.libelle}
              maxLength={200}
              onChange={(e) => setSaisie({ ...saisie, libelle: e.target.value })}
            />
          )}
        </Field>

        <Field libelle="Famille" indice="Détermine la section de la carte HubSpot.">
          {(id) => (
            <Select
              id={id}
              value={saisie.famille}
              onChange={(e) =>
                setSaisie({ ...saisie, famille: e.target.value as FamilleDocument })
              }
            >
              {FAMILLES_DOCUMENT.map((famille) => (
                <option key={famille} value={famille}>
                  {libelleFamille(famille)}
                </option>
              ))}
            </Select>
          )}
        </Field>

        <Field libelle="Rôle destinataire par défaut">
          {(id) => (
            <Select
              id={id}
              value={saisie.role_destinataire}
              onChange={(e) =>
                setSaisie({ ...saisie, role_destinataire: e.target.value as RoleDestinataire })
              }
            >
              {ROLES_DESTINATAIRE.map((role) => (
                <option key={role} value={role}>
                  {libelleRole(role)}
                </option>
              ))}
            </Select>
          )}
        </Field>

        <div className="sm:col-span-2">
          <Field
            libelle="Template Drive"
            indice="Identifiant du fichier de ETIC Docs/Templates. Laisser vide pour n'associer aucun template."
          >
            {(id) => (
              <Input
                id={id}
                value={saisie.template_drive_file_id}
                spellCheck={false}
                className="font-mono"
                onChange={(e) =>
                  setSaisie({ ...saisie, template_drive_file_id: e.target.value })
                }
              />
            )}
          </Field>
        </div>
      </div>

      {mutation.error && (
        <div className="mt-3">
          <ErrorState erreur={mutation.error} compact />
        </div>
      )}
    </Modal>
  );
}

/**
 * Balises d'un type : liste éditable et persistée (ADM-03).
 *
 * Le Lot 1 stocke la DÉFINITION des balises ; leur résolution en valeurs à la
 * génération relève du Lot 2 (§8.3). La saisie est volontairement textuelle —
 * une ligne « clé = description » — parce que l'édition porte sur une liste
 * courte, et que le contrat impose un remplacement intégral.
 */
function Balises({ typeId }: { typeId: number }) {
  const { hasPermission } = useAuth();
  const peutEcrire = hasPermission(PERMISSION_MANAGE);
  const balises = useBalises(typeId);
  const remplacement = useRemplacerBalises(typeId);

  const texteInitial = (balises.data ?? [])
    .slice()
    .sort((a, b) => a.ordre - b.ordre)
    .map((balise) => (balise.description ? `${balise.cle} = ${balise.description}` : balise.cle))
    .join("\n");

  const [texte, setTexte] = useState<string | null>(null);
  const [cleType, setCleType] = useState(typeId);
  if (cleType !== typeId) {
    setCleType(typeId);
    setTexte(null);
    remplacement.reset();
  }

  const valeur = texte ?? texteInitial;
  const modifie = valeur !== texteInitial;

  return (
    <Card>
      <CardHeader
        titre="Balises du type"
        description="Une balise par ligne, sous la forme « cle = description ». La description est facultative ; l'ordre des lignes est l'ordre d'affichage."
      />
      <CardBody>
        <EtatRequete
          chargement={balises.isPending}
          erreur={balises.error}
          // L'état vide ne vaut qu'en lecture : en édition, la zone de saisie doit
          // s'afficher même vide — c'est par elle qu'on ajoute la première balise.
          vide={!peutEcrire && (balises.data?.length ?? 0) === 0}
          onReessayer={() => void balises.refetch()}
          titreVide="Aucune balise définie"
          descriptionVide="Les balises seront saisies avec le template associé au type."
          lignesSquelette={3}
        >
          {peutEcrire ? (
            <div className="space-y-3">
              <Textarea
                rows={6}
                value={valeur}
                spellCheck={false}
                aria-label="Balises du type"
                onChange={(e) => setTexte(e.target.value)}
              />
              <div className="flex items-center gap-2">
                <Button
                  variante="primaire"
                  taille="sm"
                  disabled={!modifie || remplacement.isPending}
                  onClick={() => remplacement.mutate(analyserBalises(valeur))}
                >
                  {remplacement.isPending ? "Enregistrement…" : "Enregistrer les balises"}
                </Button>
                {modifie && (
                  <Button variante="discret" taille="sm" onClick={() => setTexte(null)}>
                    Annuler
                  </Button>
                )}
                {remplacement.isSuccess && !modifie && (
                  <span className="text-xs text-ok">Balises enregistrées.</span>
                )}
              </div>
              {remplacement.error && <ErrorState erreur={remplacement.error} compact />}
            </div>
          ) : (
            <ul className="space-y-2">
              {(balises.data ?? [])
                .slice()
                .sort((a, b) => a.ordre - b.ordre)
                .map((balise) => (
                  <li key={balise.id} className="rounded-md border border-line px-3 py-2">
                    <p className="font-mono text-sm text-ink">{balise.cle}</p>
                    {balise.description && (
                      <p className="mt-0.5 text-xs text-muted">{balise.description}</p>
                    )}
                  </li>
                ))}
            </ul>
          )}
        </EtatRequete>
      </CardBody>
    </Card>
  );
}
