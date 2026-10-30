"""Fondations Drive et Docs/Slides de la génération — GEN-03, GEN-05, GEN-06, INT-05, NFR-06.

Ces tests exercent le **vrai** client contre les services Google simulés de `tests/faux_drive.py` :
ce sont ses requêtes qui sont vérifiées — `supportsAllDrives`, le lot unique de `batchUpdate`, la
corbeille plutôt que la suppression définitive —, pas une doublure de lui-même.

Ce fichier couvre les **gestes** que l'orchestration (§5.5) enchaîne — lire le texte d'un
template, le copier, remplir la copie, l'exporter, mettre un fichier à la corbeille — et le
scénario `copier → remplir → exporter` qui les relie. L'orchestration elle-même est testée
ailleurs.
"""

from __future__ import annotations

import pytest

from app.integrations.base import IntegrationError
from app.integrations.docs_slides import (
    MIMES_TEMPLATE_SUPPORTES,
    SCOPES_DOCS_SLIDES,
    DocsSlidesClient,
    client_docs_slides_partage,
    est_template_supporte,
    reinitialiser_client_docs_slides,
)
from app.integrations.drive import (
    MIME_DOCUMENT,
    MIME_PDF,
    MIME_PRESENTATION,
    SCOPES_DRIVE,
    SOUS_DOSSIER_ETUDES,
    DriveClient,
)
from tests.faux_drive import erreur_http

#: Racine que vise la fixture `client_drive` du `conftest`.
RACINE = "RACINE"


@pytest.fixture
def client_docs_slides(docs_slides_simule) -> DocsSlidesClient:
    """Client de remplissage câblé sur le faux service Docs/Slides (fixture du `conftest`)."""
    return DocsSlidesClient(service_account_json='{"type": "service_account"}')


def _dossier_etude(drive_simule) -> str:
    """Identifiant du dossier `Etudes/0421 - CE`, créé au besoin."""
    return drive_simule.dossier(drive_simule.dossier(RACINE, SOUS_DOSSIER_ETUDES), "0421 - CE")


# --- Copie du template (GEN-03) -----------------------------------------------------------


async def test_gen03_le_template_est_copie_dans_le_dossier_de_l_etude(client_drive, drive_simule):
    """« Le template est copié dans le dossier Drive de l'étude » — premier geste de GEN-03."""
    template = drive_simule.deposer_template("Convention d'étude", racine=RACINE)
    dossier = _dossier_etude(drive_simule)

    copie = await client_drive.copier(
        file_id=template, dossier_id=dossier, nom="Convention d'étude 0421"
    )

    assert copie.nom == "Convention d'étude 0421"
    assert copie.parents == (dossier,)
    assert copie.id != template
    assert drive_simule.parametres("copy")[0]["supportsAllDrives"] is True


async def test_gen03_la_copie_garde_le_type_de_son_template(client_drive, drive_simule):
    """C'est ce type qui désignera l'API de remplissage : Docs ou Slides, jamais deviné."""
    template = drive_simule.deposer_template(
        "Proposition commerciale", racine=RACINE, mime_type=MIME_PRESENTATION
    )

    copie = await client_drive.copier(
        file_id=template, dossier_id=_dossier_etude(drive_simule), nom="PC 0421"
    )

    assert copie.mime_type == MIME_PRESENTATION


async def test_gen03_le_template_reste_intact(client_drive, drive_simule, client_docs_slides):
    """On remplit la copie, jamais le template : il appartient aux membres (ADM-03)."""
    template = drive_simule.deposer_template(
        "Convention", racine=RACINE, texte="Étude {{numero_etude}}"
    )
    copie = await client_drive.copier(
        file_id=template, dossier_id=_dossier_etude(drive_simule), nom="Convention 0421"
    )

    await client_docs_slides.remplacer_balises(
        file_id=copie.id, mime_type=MIME_DOCUMENT, remplacements={"{{numero_etude}}": "0421"}
    )

    assert drive_simule.textes[template] == "Étude {{numero_etude}}"


async def test_nfr06_un_template_introuvable_ne_produit_pas_de_copie(client_drive, drive_simule):
    """Identifiant faux ou template hors du Drive partagé : une panne nommée, pas un `500`."""
    with pytest.raises(IntegrationError) as capture:
        await client_drive.copier(
            file_id="INCONNU", dossier_id=_dossier_etude(drive_simule), nom="Convention"
        )

    assert capture.value.service == "drive"
    assert capture.value.code == "http_404"
    assert drive_simule.fichiers == []


async def test_nfr06_une_copie_en_echec_transitoire_n_est_pas_rejouee(drive_simule):
    """`files.copy` n'est pas idempotent : un `503` rendu après une copie réussie côté Google
    produirait, au rejeu, une seconde copie dont la première resterait orpheline."""
    template = drive_simule.deposer_template("Convention", racine=RACINE)
    drive_simule.erreurs_transitoires = [erreur_http(503)]
    client = DriveClient(
        service_account_json='{"type": "service_account"}',
        shared_drive_id="DRIVE-ETIC",
        racine_id=RACINE,
        max_retries=3,
    )

    with pytest.raises(IntegrationError):
        await client.copier(file_id=template, dossier_id=RACINE, nom="Convention 0421")

    # Une seule copie, jamais rejouée ; la suite des appels est la recherche de la copie
    # incertaine (`tests/test_google_appels.py`).
    assert drive_simule.num_retries_recus[0] == 0
    assert len(drive_simule.parametres("copy")) == 1


# --- Remplacement des balises (GEN-03, GEN-02) --------------------------------------------


async def test_gen03_les_balises_sont_remplacees_dans_le_document(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """Le geste central : `{{cle}}` disparaît, la valeur prend sa place."""
    document = drive_simule.ajouter_fichier(
        "Convention 0421",
        parents=(_dossier_etude(drive_simule),),
        texte="Étude {{numero_etude}} pour {{client}}.",
    )

    occurrences = await client_docs_slides.remplacer_balises(
        file_id=document,
        mime_type=MIME_DOCUMENT,
        remplacements={"{{numero_etude}}": "0421", "{{client}}": "Renault"},
    )

    assert docs_slides_simule.texte(document) == "Étude 0421 pour Renault."
    assert occurrences == {"{{numero_etude}}": 1, "{{client}}": 1}


async def test_gen03_toutes_les_balises_partent_en_un_seul_lot(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """Un `batchUpdate` pour N balises : plus rapide (§14.3), et **atomique** côté Google.

    L'atomicité est la vraie raison : « the updates in your request are guaranteed to be applied
    together atomically ». Envoyer un appel par balise rendrait possible un document à moitié
    rempli, que GEN-04 refuse par principe.
    """
    document = drive_simule.ajouter_fichier(
        "Convention", parents=(_dossier_etude(drive_simule),), texte="{{a}} {{b}} {{c}}"
    )

    await client_docs_slides.remplacer_balises(
        file_id=document,
        mime_type=MIME_DOCUMENT,
        remplacements={"{{a}}": "1", "{{b}}": "2", "{{c}}": "3"},
    )

    lots = drive_simule.parametres("batchUpdate.documentId")
    assert len(lots) == 1
    assert len(lots[0]["body"]["requests"]) == 3


async def test_gen03_une_presentation_passe_par_l_api_slides(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """Même contrat, autre API : le type du fichier décide, l'appelant ne choisit pas."""
    presentation = drive_simule.ajouter_fichier(
        "PC 0421",
        parents=(_dossier_etude(drive_simule),),
        mime_type=MIME_PRESENTATION,
        texte="Proposition pour {{client}}",
    )

    await client_docs_slides.remplacer_balises(
        file_id=presentation, mime_type=MIME_PRESENTATION, remplacements={"{{client}}": "Renault"}
    )

    assert docs_slides_simule.texte(presentation) == "Proposition pour Renault"
    assert drive_simule.parametres("batchUpdate.presentationId")
    assert drive_simule.parametres("batchUpdate.documentId") == []


async def test_gen03_une_balise_absente_du_template_vaut_zero_occurrence(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """Le référentiel (§8.3) peut déclarer une balise que le template ne contient pas.

    Ce n'est **pas** une erreur de l'API : l'appel réussit et rend `0`. Rendre le compte par texte
    cherché est ce qui permet à l'orchestration de le voir — et d'en faire ce qu'elle jugera bon.
    """
    document = drive_simule.ajouter_fichier(
        "Convention", parents=(_dossier_etude(drive_simule),), texte="Étude {{numero_etude}}"
    )

    occurrences = await client_docs_slides.remplacer_balises(
        file_id=document,
        mime_type=MIME_DOCUMENT,
        remplacements={"{{numero_etude}}": "0421", "{{jamais_dans_le_template}}": "x"},
    )

    assert occurrences == {"{{numero_etude}}": 1, "{{jamais_dans_le_template}}": 0}


async def test_gen03_une_balise_repetee_est_remplacee_partout(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """`replaceAllText` : **toutes** les instances, pas la première."""
    document = drive_simule.ajouter_fichier(
        "Convention",
        parents=(_dossier_etude(drive_simule),),
        texte="{{numero_etude}} — annexe {{numero_etude}}",
    )

    occurrences = await client_docs_slides.remplacer_balises(
        file_id=document, mime_type=MIME_DOCUMENT, remplacements={"{{numero_etude}}": "0421"}
    )

    assert docs_slides_simule.texte(document) == "0421 — annexe 0421"
    assert occurrences == {"{{numero_etude}}": 2}


async def test_gen03_les_requetes_sont_ordonnees_de_facon_deterministe(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """Les remplacements d'un lot s'appliquent **dans l'ordre** : il doit être déterministe.

    Conséquence visible ici : un texte de remplacement portant littéralement une autre balise
    est repris par la requête suivante. Le tri ne supprime pas le piège — rien dans l'API ne le
    peut — mais il le rend reproductible, donc diagnosticable.
    """
    document = drive_simule.ajouter_fichier(
        "Convention", parents=(_dossier_etude(drive_simule),), texte="{{a}} et {{z}}"
    )

    await client_docs_slides.remplacer_balises(
        file_id=document, mime_type=MIME_DOCUMENT, remplacements={"{{a}}": "{{z}}", "{{z}}": "fin"}
    )

    requetes = drive_simule.parametres("batchUpdate.documentId")[0]["body"]["requests"]
    assert [r["replaceAllText"]["containsText"]["text"] for r in requetes] == ["{{a}}", "{{z}}"]
    assert docs_slides_simule.texte(document) == "fin et fin"


async def test_gen02_le_texte_cherche_part_tel_quel(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """Ce client ne connaît pas la convention `{{cle}}` : il cherche ce qu'on lui donne.

    La forme du marqueur est rendue par `services/resolution_balises.marqueur`, qui en a besoin
    de toute façon pour relever les balises réellement présentes dans un document. La faire vivre
    **aussi** dans la couche d'intégration la ferait vivre à deux endroits. Conséquence, figée
    ici : une clé nue ne trouve pas `{{cle}}` — l'orchestration branche `remplacements()`, dont
    les clés sont déjà les marqueurs complets.
    """
    document = drive_simule.ajouter_fichier(
        "Convention", parents=(_dossier_etude(drive_simule),), texte="Étude {{numero_etude}}"
    )

    await client_docs_slides.remplacer_balises(
        file_id=document, mime_type=MIME_DOCUMENT, remplacements={"numero_etude": "0421"}
    )

    requete = drive_simule.parametres("batchUpdate.documentId")[0]["body"]["requests"][0]
    assert requete["replaceAllText"]["containsText"]["text"] == "numero_etude"
    assert docs_slides_simule.texte(document) == "Étude {{0421}}"


async def test_gen03_la_recherche_est_sensible_a_la_casse(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """`matchCase` : `{{Client}}` et `{{client}}` sont deux balises, pas une."""
    document = drive_simule.ajouter_fichier(
        "Convention", parents=(_dossier_etude(drive_simule),), texte="{{Client}}"
    )

    occurrences = await client_docs_slides.remplacer_balises(
        file_id=document, mime_type=MIME_DOCUMENT, remplacements={"{{client}}": "Renault"}
    )

    requete = drive_simule.parametres("batchUpdate.documentId")[0]["body"]["requests"][0]
    assert requete["replaceAllText"]["containsText"]["matchCase"] is True
    assert occurrences == {"{{client}}": 0}


async def test_gen04_une_valeur_vide_est_remplacee_telle_quelle(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """Le client remplace ce qu'on lui donne : c'est l'orchestration qui refuse (GEN-04).

    Ce test fige la frontière plutôt qu'un comportement heureux : un document à trous est évité
    **avant** la copie du template, là où la provenance de la donnée manquante est connue.
    """
    document = drive_simule.ajouter_fichier(
        "Convention", parents=(_dossier_etude(drive_simule),), texte="Client : {{client}}."
    )

    await client_docs_slides.remplacer_balises(
        file_id=document, mime_type=MIME_DOCUMENT, remplacements={"{{client}}": ""}
    )

    assert docs_slides_simule.texte(document) == "Client : ."


async def test_aucune_balise_a_remplacer_n_appelle_pas_l_api(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """Un lot vide est un `400` chez Google : rien à faire se règle sans appel."""
    document = drive_simule.ajouter_fichier("Convention", parents=(RACINE,), texte="Rien")

    occurrences = await client_docs_slides.remplacer_balises(
        file_id=document, mime_type=MIME_DOCUMENT, remplacements={}
    )

    assert occurrences == {}
    assert drive_simule.parametres("batchUpdate.documentId") == []


async def test_un_template_d_un_type_non_remplissable_est_refuse(client_docs_slides):
    """Un PDF ou un Sheets rattaché comme template : refus net, avant tout appel."""
    with pytest.raises(ValueError, match="non remplissable"):
        await client_docs_slides.remplacer_balises(
            file_id="QUELCONQUE", mime_type=MIME_PDF, remplacements={"{{a}}": "1"}
        )


async def test_nfr06_une_panne_laisse_le_document_intact(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """Atomicité : « if any request is not valid … nothing will be applied »."""
    document = drive_simule.ajouter_fichier(
        "Convention", parents=(_dossier_etude(drive_simule),), texte="Étude {{numero_etude}}"
    )
    drive_simule.erreur = erreur_http(500)

    with pytest.raises(IntegrationError) as capture:
        await client_docs_slides.remplacer_balises(
            file_id=document, mime_type=MIME_DOCUMENT, remplacements={"{{numero_etude}}": "0421"}
        )

    assert capture.value.service == "drive"
    assert docs_slides_simule.texte(document) == "Étude {{numero_etude}}"


async def test_nfr07_un_echec_transitoire_du_remplissage_n_est_pas_rejoue(
    drive_simule, docs_slides_simule
):
    """Un `batchUpdate` n'est pas idempotent : rejoué après un `503` rendu alors que Google
    l'avait appliqué, il ne remplacerait plus rien (`occurrencesChanged = 0`) et ferait
    accuser le template à tort. Le document reste intact, la génération échoue et se relance."""
    document = drive_simule.ajouter_fichier("Convention", parents=(RACINE,), texte="{{a}}")
    drive_simule.erreurs_transitoires = [erreur_http(503)]
    client = DocsSlidesClient(service_account_json="{}", max_retries=2)

    with pytest.raises(IntegrationError) as capture:
        await client.remplacer_balises(
            file_id=document, mime_type=MIME_DOCUMENT, remplacements={"{{a}}": "1"}
        )

    assert capture.value.code == "http_503"
    assert drive_simule.num_retries_recus == [0]
    assert docs_slides_simule.texte(document) == "{{a}}"


# --- Lecture du texte d'un template (GEN-04) -----------------------------------------------


async def test_gen04_le_texte_du_template_est_lu_avant_toute_copie(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """Relever les balises d'un template, c'est pouvoir refuser **sans rien créer** (GEN-04).

    Un refus après la copie laisserait le fichier orphelin qu'interdit NFR-06.
    """
    template = drive_simule.deposer_template(
        "Convention", racine=RACINE, texte="Étude {{numero_etude}}\nClient : {{client}}"
    )

    texte = await client_docs_slides.texte(file_id=template, mime_type=MIME_DOCUMENT)

    assert texte == "Étude {{numero_etude}}\nClient : {{client}}"
    assert drive_simule.fichiers[-1]["id"] == template  # rien n'a été créé


async def test_gen04_une_balise_coupee_par_la_mise_en_forme_est_retrouvee(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """Le point qui compte : Google coupe un paragraphe en `textRun` à chaque changement de style.

    Une lettre passée en gras dans `{{numero_etude}}` livre la balise en deux morceaux. Le double
    de test coupe **systématiquement** chaque paragraphe en deux, donc en plein milieu de la
    balise : la retrouver entière prouve que les fragments sont recollés avant le relevé.
    """
    template = drive_simule.deposer_template("Convention", racine=RACINE, texte="{{numero_etude}}")

    assert await client_docs_slides.texte(file_id=template, mime_type=MIME_DOCUMENT) == (
        "{{numero_etude}}"
    )


@pytest.mark.parametrize(
    "emplacement",
    ["corps", "tableau", "sommaire", "entete", "pied", "note_de_bas_de_page", "onglet_enfant"],
)
async def test_gen04_une_balise_est_relevee_ou_qu_elle_soit_dans_le_document(
    client_docs_slides, drive_simule, docs_slides_simule, emplacement: str
):
    """Cellule de tableau, en-tête, pied de page, note, second onglet : tout est livré, tout compte.

    Le corps ne porte pas « headers, footers and footnotes », et `replaceAllText` sans
    `tabsCriteria` remplace dans **tous** les onglets : relever moins que ce qu'on remplace
    laisserait passer un `{{…}}` non déclaré.
    """
    template = drive_simule.deposer_template("Convention", racine=RACINE, texte="{{client}}")
    docs_slides_simule.emplacements[template] = emplacement

    assert await client_docs_slides.texte(file_id=template, mime_type=MIME_DOCUMENT) == "{{client}}"


@pytest.mark.parametrize("emplacement", ["forme", "tableau", "groupe"])
async def test_gen04_une_balise_est_relevee_ou_qu_elle_soit_dans_la_presentation(
    client_docs_slides, drive_simule, docs_slides_simule, emplacement: str
):
    """Formes, cellules de tableau et éléments groupés — le groupe est parcouru récursivement."""
    template = drive_simule.deposer_template(
        "PC", racine=RACINE, mime_type=MIME_PRESENTATION, texte="{{client}}"
    )
    docs_slides_simule.emplacements[template] = emplacement

    assert (
        await client_docs_slides.texte(file_id=template, mime_type=MIME_PRESENTATION)
        == "{{client}}"
    )


async def test_gen04_les_notes_du_presentateur_ne_sont_pas_relevees(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """Choix délibéré : une note n'est pas une donnée du document.

    Y relever une balise ferait refuser une génération pour un commentaire de rédaction laissé
    dans le template — un mauvais service rendu, au nom de GEN-04.
    """
    template = drive_simule.deposer_template(
        "PC", racine=RACINE, mime_type=MIME_PRESENTATION, texte="{{a_revoir}}"
    )
    docs_slides_simule.emplacements[template] = "notes"

    assert await client_docs_slides.texte(file_id=template, mime_type=MIME_PRESENTATION) == ""


async def test_nfr06_un_document_sans_onglet_est_une_reponse_inexploitable(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """Avec `includeTabsContent=True`, le contenu vit dans `tabs` — et nulle part ailleurs.

    Rendre « aucune balise » ferait refuser la génération de toutes les balises déclarées, avec un
    message incompréhensible. Une panne nommée vaut mieux qu'un texte vide silencieux.
    """
    template = drive_simule.deposer_template("Convention", racine=RACINE, texte="{{client}}")
    docs_slides_simule.emplacements[template] = "sans_onglet"

    with pytest.raises(IntegrationError) as capture:
        await client_docs_slides.texte(file_id=template, mime_type=MIME_DOCUMENT)

    assert capture.value.service == "drive"
    assert capture.value.code == "reponse_inexploitable"


async def test_gen04_la_lecture_demande_le_contenu_de_tous_les_onglets(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """`includeTabsContent=True` est posé : sans lui, seul le premier onglet serait rendu."""
    template = drive_simule.deposer_template("Convention", racine=RACINE, texte="{{client}}")

    await client_docs_slides.texte(file_id=template, mime_type=MIME_DOCUMENT)

    assert drive_simule.parametres("get.documentId")[0]["includeTabsContent"] is True


async def test_nfr06_un_template_introuvable_a_la_lecture_est_une_panne_nommee(
    client_docs_slides, drive_simule, docs_slides_simule
):
    """Le référentiel peut désigner un template supprimé du Drive depuis son rattachement."""
    with pytest.raises(IntegrationError) as capture:
        await client_docs_slides.texte(file_id="INCONNU", mime_type=MIME_DOCUMENT)

    assert capture.value.code == "http_404"


async def test_un_type_non_lisible_est_refuse_avant_tout_appel(client_docs_slides, drive_simule):
    """Un PDF rattaché comme template : refus net, sans appel réseau."""
    with pytest.raises(ValueError, match="non lisible"):
        await client_docs_slides.texte(file_id="QUELCONQUE", mime_type=MIME_PDF)

    assert drive_simule.appels == []


# --- Export PDF (GEN-05) ------------------------------------------------------------------


async def test_gen05_l_export_pdf_est_cree_dans_le_meme_dossier(client_drive, drive_simule):
    """« L'action Exporter en PDF crée le PDF dans le même dossier » — critère de GEN-05."""
    dossier = _dossier_etude(drive_simule)
    document = drive_simule.ajouter_fichier(
        "Convention 0421", parents=(dossier,), texte="Étude 0421"
    )

    pdf, contenu = await client_drive.exporter_pdf(file_id=document, nom="Convention 0421.pdf")

    assert pdf.nom == "Convention 0421.pdf"
    assert drive_simule.fichiers[-1]["parents"] == [dossier]
    assert drive_simule.contenus[pdf.id] == b"%PDF-1.7 " + "Étude 0421".encode()
    assert contenu == drive_simule.contenus[pdf.id]


async def test_gen05_l_export_reflete_les_balises_deja_remplacees(
    client_drive, client_docs_slides, drive_simule
):
    """Scénario complet de la génération : copier, remplir, exporter — le PDF porte les valeurs."""
    template = drive_simule.deposer_template(
        "Convention", racine=RACINE, texte="Étude {{numero_etude}}"
    )
    copie = await client_drive.copier(
        file_id=template, dossier_id=_dossier_etude(drive_simule), nom="Convention 0421"
    )
    await client_docs_slides.remplacer_balises(
        file_id=copie.id, mime_type=MIME_DOCUMENT, remplacements={"{{numero_etude}}": "0421"}
    )

    pdf, _contenu = await client_drive.exporter_pdf(file_id=copie.id, nom="Convention 0421.pdf")

    assert drive_simule.contenus[pdf.id] == b"%PDF-1.7 " + "Étude 0421".encode()
    assert pdf.parents == copie.parents


async def test_gen05_un_document_disparu_du_drive_est_refuse(client_drive, drive_simule):
    """Export « à la demande », donc longtemps après : le fichier a pu être supprimé à la main."""
    with pytest.raises(ValueError, match="introuvable"):
        await client_drive.exporter_pdf(file_id="INCONNU", nom="Convention.pdf")


async def test_gen05_un_fichier_non_natif_ne_s_exporte_pas(client_drive, drive_simule):
    """Un PDF importé (ADM-02) n'est pas exportable : l'API le dit, on ne l'invente pas."""
    dossier = _dossier_etude(drive_simule)
    importe = drive_simule.ajouter_fichier("phasage.pdf", parents=(dossier,), mime_type=MIME_PDF)

    with pytest.raises(IntegrationError) as capture:
        await client_drive.exporter_pdf(file_id=importe, nom="phasage.pdf")

    assert capture.value.code == "http_403"


# --- Suppression (GEN-06, NFR-06) ---------------------------------------------------------


async def test_gen06_un_brouillon_remplace_part_a_la_corbeille(client_drive, drive_simule):
    """« L'ancien est supprimé du Drive » : mise à la corbeille, récupérable 30 jours.

    `files.delete` exigerait le rôle *organizer* sur le Drive partagé, que le compte de service
    n'a pas (INT-05) ; et une suppression définitive serait irréversible là où une régénération
    peut être une fausse manœuvre.
    """
    dossier = _dossier_etude(drive_simule)
    brouillon = drive_simule.ajouter_fichier("Convention 0421", parents=(dossier,))

    assert await client_drive.supprimer(brouillon) is True

    assert drive_simule.parametres("update")[0]["body"] == {"trashed": True}
    assert drive_simule.parametres("update")[0]["supportsAllDrives"] is True
    assert await client_drive.lister(dossier_id=dossier) == []


async def test_nfr06_supprimer_un_fichier_deja_absent_n_est_pas_une_panne(
    client_drive, drive_simule
):
    """Compensation d'une génération échouée : le but est que le fichier ne soit plus là.

    Échouer parce qu'il n'y est déjà plus masquerait l'erreur d'origine, celle qu'on compense.
    """
    assert await client_drive.supprimer("INCONNU") is False


async def test_nfr06_une_panne_a_la_corbeille_reste_une_panne(client_drive, drive_simule):
    """Seul le `404` est toléré : un `500` laisse peut-être un orphelin, il doit se voir."""
    drive_simule.erreur = erreur_http(500)

    with pytest.raises(IntegrationError):
        await client_drive.supprimer("QUELCONQUE")


# --- Moindre privilège (INT-05, NFR-03) ---------------------------------------------------


def test_int05_la_generation_n_ajoute_aucun_scope():
    """`auth/drive` autorise déjà `documents.batchUpdate` et `presentations.batchUpdate`.

    Demander en plus `auth/documents` et `auth/presentations` n'aurait rien restreint : ces
    scopes s'ajoutent, ils ne remplacent pas celui du Drive, dont la génération a besoin pour
    copier, exporter et téléverser.
    """
    assert SCOPES_DOCS_SLIDES == SCOPES_DRIVE
    assert SCOPES_DOCS_SLIDES == ("https://www.googleapis.com/auth/drive",)


def test_int05_le_client_docs_slides_expose_ses_scopes():
    """Même façon d'exposer ses scopes que le client Drive — vérifiable par revue (INT-05)."""
    assert DocsSlidesClient.SCOPES == SCOPES_DOCS_SLIDES


# --- Divers -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("mime_type", "supporte"),
    [(MIME_DOCUMENT, True), (MIME_PRESENTATION, True), (MIME_PDF, False)],
)
def test_adm03_les_types_de_template_remplissables_sont_nommes(mime_type: str, supporte: bool):
    """Le rattachement d'un template (ADM-03) peut refuser un type avant toute génération."""
    assert est_template_supporte(mime_type) is supporte
    assert (mime_type in MIMES_TEMPLATE_SUPPORTES) is supporte


async def test_un_seul_client_docs_slides_par_processus(docs_slides_simule):
    """Les services `googleapiclient` se gardent d'une génération à l'autre (§14.3)."""
    premier = client_docs_slides_partage()

    assert client_docs_slides_partage() is premier
    reinitialiser_client_docs_slides()
    assert client_docs_slides_partage() is not premier
