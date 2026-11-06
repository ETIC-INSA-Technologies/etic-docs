import { useParams } from "react-router-dom";
import {
  ButtonLink,
  DetailHeader,
  PageContainer,
  QueryBoundary,
  SkeletonPage,
  useDocumentTitle,
} from "@etic-insa/ui";
import { ArrowLeftIcon } from "lucide-react";
import { GenerationEtude } from "../components/GenerationEtude";
import { useEtude } from "../hooks/useEtudes";
import { adresseOnglet, nomEtude } from "../lib/etudes";

/**
 * Nouveau document d'une étude (`/etudes/:id/documents/nouveau`) : la génération, tâche en
 * étapes, a sa propre page (R14). « Nouveau document » de la fiche et « Faire un
 * avenant » d'un document y mènent ; le résultat ramène aux documents de l'étude, le nouveau
 * mis en évidence.
 */
export function NouveauDocumentPage() {
  const { id = "" } = useParams();
  const etude = useEtude(id);
  useDocumentTitle(
    etude.data ? `Nouveau document · ${nomEtude(etude.data)} | ETIC Docs` : "Nouveau document | ETIC Docs",
  );

  return (
    <PageContainer>
      <QueryBoundary
        requete={etude}
        squelette={<SkeletonPage />}
        introuvable={
          <div className="flex flex-col items-start gap-4">
            <p>Étude introuvable&nbsp;: elle a peut-être été supprimée.</p>
            <ButtonLink variant="outline" href="/etudes">
              <ArrowLeftIcon data-icon="inline-start" />
              Retour aux études
            </ButtonLink>
          </div>
        }
      >
        {(donnees) => (
          <>
            <DetailHeader
              chemin={[
                { libelle: "Études", href: "/etudes" },
                { libelle: nomEtude(donnees), href: adresseOnglet(donnees.id, "apercu") },
                { libelle: "Documents", href: adresseOnglet(donnees.id, "documents") },
              ]}
              titre="Nouveau document"
            />
            <GenerationEtude
              // Une autre étude, rejointe sans quitter la route (fiche déjà en cache), repart
              // d'une génération vierge : l'aperçu et le document d'une étude ne valent pas
              // pour une autre. Une relecture de l'étude, elle, ne démonte rien
              // (`QueryBoundary` garde ses enfants tant qu'il a des données).
              key={id}
              etudeId={id}
              // Le type de contrat de l'étude elle-même, celui que le serveur lit pour choisir
              // le template — pas sa copie dans le JSON.
              typeContrat={donnees.type_contrat}
            />
          </>
        )}
      </QueryBoundary>
    </PageContainer>
  );
}
