import { useCallback, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Badge } from "../components/Badge";
import { ErrorState } from "../components/ErrorState";
import { EtatRequete } from "../components/EtatRequete";
import { MenuActions } from "../components/MenuActions";
import { Onglets } from "../components/Onglets";
import { PageHeader } from "../components/PageHeader";
import { CelluleTemplate } from "../components/typesDocument/CelluleTemplate";
import { ModaleSuppressionType } from "../components/typesDocument/ModaleSuppressionType";
import { OngletAvenants } from "../components/typesDocument/OngletAvenants";
import { OngletBalises } from "../components/typesDocument/OngletBalises";
import { OngletGeneral } from "../components/typesDocument/OngletGeneral";
import { useBlocageNavigation } from "../hooks/useBlocageNavigation";
import { useModifierTypeDocument, useTypesDocument } from "../hooks/useTypesDocument";

/**
 * Page d'un type de document : tout ce qui le règle, en trois onglets — ses informations
 * (libellé, famille, destinataire, template), sa place parmi les avenants, ses balises. Les
 * actions rares et définitives (archiver, supprimer) sont dans le menu de l'en-tête.
 *
 * Le type est lu dans la liste du référentiel, déjà en cache depuis la page précédente : les
 * onglets en ont besoin de toute façon (codes des autres types pour les avenants).
 */
export function TypeDocumentPage() {
  const { id = "" } = useParams();
  const naviguer = useNavigate();
  const types = useTypesDocument();
  const archivage = useModifierTypeDocument();
  const [suppressionOuverte, setSuppressionOuverte] = useState(false);
  const type = (types.data ?? []).find((candidat) => String(candidat.id) === id);

  // Un seul blocage pour la page (le routeur n'en tient qu'un) : informations ou avenants.
  const [modifies, setModifies] = useState({ general: false, avenants: false });
  const surGeneral = useCallback(
    (general: boolean) => setModifies((actuels) => ({ ...actuels, general })),
    [],
  );
  const surAvenants = useCallback(
    (avenants: boolean) => setModifies((actuels) => ({ ...actuels, avenants })),
    [],
  );
  useBlocageNavigation(
    modifies.general || modifies.avenants,
    "Des modifications du type ne sont pas enregistrées. Quitter cette page les perdra.",
  );

  return (
    <>
      <p className="mb-2 text-sm">
        <Link to="/types-document">← Types de documents</Link>
      </p>
      <EtatRequete
        chargement={types.isPending}
        erreur={types.error}
        vide={type === undefined}
        onReessayer={() => void types.refetch()}
        titreVide="Type introuvable"
        descriptionVide="Ce type de document n'existe pas, ou plus."
        lignesSquelette={6}
      >
        {type && (
          <>
            <PageHeader
              titre={type.libelle}
              badge={
                <>
                  <Badge>
                    <span className="font-mono">{type.code}</span>
                  </Badge>
                  {type.archive && <Badge ton="warn">Archivé</Badge>}
                </>
              }
              description={
                <span className="flex flex-wrap items-center gap-2">
                  {type.famille_libelle} · {type.role_destinataire_libelle} · Template
                  <CelluleTemplate type={type} />
                </span>
              }
              actions={
                <MenuActions
                  libelle={`Actions sur le type ${type.code}`}
                  actions={[
                    {
                      libelle: type.archive ? "Désarchiver" : "Archiver",
                      disabled: archivage.isPending,
                      onChoisir: () =>
                        archivage.mutate({ id: type.id, corps: { archive: !type.archive } }),
                    },
                    {
                      libelle: "Supprimer",
                      danger: true,
                      onChoisir: () => setSuppressionOuverte(true),
                    },
                  ]}
                />
              }
            />
            {archivage.error && (
              <div className="mb-3">
                <ErrorState erreur={archivage.error} compact />
              </div>
            )}

            {/* Remontés à chaque changement de type : une saisie ne passe pas de l'un à
                l'autre. */}
            <Onglets
              key={type.id}
              libelle={`Configuration du type ${type.code}`}
              onglets={[
                {
                  libelle: "Informations",
                  contenu: <OngletGeneral type={type} onModification={surGeneral} />,
                },
                {
                  libelle: `Balises (${type.balises_ids.length})`,
                  contenu: (actif) => (actif ? <OngletBalises type={type} /> : null),
                },
                {
                  libelle: "Avenants",
                  contenu: (
                    <OngletAvenants
                      type={type}
                      types={types.data ?? []}
                      onModification={surAvenants}
                    />
                  ),
                },
              ]}
            />

            {suppressionOuverte && (
              <ModaleSuppressionType
                type={type}
                onFermer={() => setSuppressionOuverte(false)}
                onSupprime={() => naviguer("/types-document")}
              />
            )}
          </>
        )}
      </EtatRequete>
    </>
  );
}
