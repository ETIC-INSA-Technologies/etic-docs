"""Opérations Docs et Slides de la génération composée — §5.7, GEN-09 à GEN-15, NFR-05, NFR-06.

Trois étages, testés séparément :

- les **constructeurs** de requêtes (`docs_slides_requetes`) : fonctions pures, comparées au
  corps attendu par la référence Google ;
- la **lecture structurée** (`DocsSlidesClient.lire_structure`) contre le faux service, qui
  applique **réellement** le masque `fields` : un champ lu sans avoir été demandé manquerait ;
- `DocsSlidesClient.appliquer`, et des enchaînements dupliquer / insérer / supprimer relus par
  `lire_structure` — c'est ce qu'un rendu fera.

Rien n'est encore branché à la génération (TODO GEN-09 dans le client).
"""

from __future__ import annotations

import logging

import pytest

from app.integrations.base import IntegrationError
from app.integrations.docs_slides import DocsSlidesClient
from app.integrations.docs_slides_requetes import (
    MAX_LIGNES_PAR_INSERTION,
    changer_taille_texte,
    colorer_cellules,
    dupliquer_objet,
    epingler_entete_tableau_docs,
    identifiant_objet_valide,
    inserer_colonnes_tableau,
    inserer_ligne_tableau_docs,
    inserer_lignes_tableau,
    inserer_texte,
    inserer_texte_docs,
    mettre_au_premier_plan,
    regler_hauteur_min_lignes,
    regler_largeur_colonnes,
    remplacer_tout_texte,
    supprimer_colonne_tableau,
    supprimer_intervalle_docs,
    supprimer_ligne_tableau,
    supprimer_ligne_tableau_docs,
    supprimer_objet,
    supprimer_texte,
    transformer_element,
)
from app.integrations.docs_slides_structure import (
    EMU_PAR_PT,
    MASQUE_DOCUMENT,
    MASQUE_PRESENTATION,
    Couleur,
    SorteElement,
    SorteElementDocs,
    StructureDocument,
    StructurePresentation,
    Transformation,
    lire_document,
    lire_presentation,
)
from app.integrations.drive import MIME_DOCUMENT, MIME_PDF, MIME_PRESENTATION
from tests.faux_docs_slides_structure import (
    HAUTEUR_PAGE_EMU,
    LARGEUR_PAGE_EMU,
    analyser_masque,
    diapositive,
    document,
    filtrer,
    forme,
    groupe,
    paragraphe,
    presentation,
    tableau,
    tableau_docs,
)
from tests.faux_drive import erreur_http

RACINE = "RACINE"


@pytest.fixture
def client(docs_slides_simule) -> DocsSlidesClient:
    return DocsSlidesClient(service_account_json='{"type": "service_account"}')


def _pc_simulee() -> dict:
    """Une PC réduite : une diapositive « phase » modèle, une diapositive de budget."""
    return presentation(
        diapositive(
            "phase",
            forme("phase_titre", "{{phase.titre}}", taille_pt=24, titre="titre", x=10, y=20),
            forme("phase_texte", "{{phase.description}}", taille_pt=14),
            groupe("phase_groupe", forme("phase_pastille", "P")),
            notes="consigne : une diapositive par phase",
        ),
        diapositive(
            "budget",
            tableau(
                "budget_tableau",
                [["Phase", "Prix"], ["{{phase.titre}}", "{{phase.prix}}"], ["Total", "{{total}}"]],
                taille_pt=12,
            ),
            forme("photo", "{{photo_chef_de_projet}}", largeur=900_000, hauteur=900_000),
        ),
    )


def _pvf_simule() -> dict:
    """Un PVF réduit : introduction, tableau des livrables (en-tête + ligne modèle), annexe, fin."""
    return document(
        paragraphe("Intro"),
        tableau_docs([["Livrable", "Pièce"], ["{{livrable.nom}}", "{{livrable.piece}}"]]),
        paragraphe("Annexe"),
        paragraphe("Fin"),
        entete="PVF {{numero_etude}}",
    )


def _deposer(drive_simule, structure: dict, mime_type: str) -> str:
    return drive_simule.ajouter_fichier(
        "Composé", parents=(RACINE,), mime_type=mime_type, structure=structure
    )


# --- Constructeurs de requêtes (fonctions pures) --------------------------------------------


@pytest.mark.parametrize(
    ("requete", "attendu"),
    [
        (
            dupliquer_objet("phase", {"phase": "phase_2", "phase_titre": "phase_2_titre"}),
            {
                "duplicateObject": {
                    "objectId": "phase",
                    "objectIds": {"phase": "phase_2", "phase_titre": "phase_2_titre"},
                }
            },
        ),
        (dupliquer_objet("phase"), {"duplicateObject": {"objectId": "phase"}}),
        (supprimer_objet("carte_4"), {"deleteObject": {"objectId": "carte_4"}}),
        (
            inserer_lignes_tableau("t", 1, nombre=3),
            {
                "insertTableRows": {
                    "tableObjectId": "t",
                    "cellLocation": {"rowIndex": 1, "columnIndex": 0},
                    "insertBelow": True,
                    "number": 3,
                }
            },
        ),
        (
            supprimer_ligne_tableau("t", 2),
            {
                "deleteTableRow": {
                    "tableObjectId": "t",
                    "cellLocation": {"rowIndex": 2, "columnIndex": 0},
                }
            },
        ),
        (
            regler_hauteur_min_lignes("t", 500_000, lignes=[1, 2]),
            {
                "updateTableRowProperties": {
                    "objectId": "t",
                    "rowIndices": [1, 2],
                    "tableRowProperties": {"minRowHeight": {"magnitude": 500_000, "unit": "EMU"}},
                    "fields": "minRowHeight",
                }
            },
        ),
        (
            colorer_cellules("t", Couleur(rvb=(1.0, 0.5, 0.0)), ligne=1, colonne=2, nb_colonnes=3),
            {
                "updateTableCellProperties": {
                    "objectId": "t",
                    "tableRange": {
                        "location": {"rowIndex": 1, "columnIndex": 2},
                        "rowSpan": 1,
                        "columnSpan": 3,
                    },
                    "tableCellProperties": {
                        "tableCellBackgroundFill": {
                            "solidFill": {
                                "color": {"rgbColor": {"red": 1.0, "green": 0.5, "blue": 0.0}}
                            }
                        }
                    },
                    "fields": "tableCellBackgroundFill.solidFill.color",
                }
            },
        ),
        (
            changer_taille_texte("forme", 11),
            {
                "updateTextStyle": {
                    "objectId": "forme",
                    "style": {"fontSize": {"magnitude": 11, "unit": "PT"}},
                    "textRange": {"type": "ALL"},
                    "fields": "fontSize",
                }
            },
        ),
        (
            changer_taille_texte("t", 9, cellule=(1, 0), debut=2, fin=5),
            {
                "updateTextStyle": {
                    "objectId": "t",
                    "style": {"fontSize": {"magnitude": 9, "unit": "PT"}},
                    "textRange": {"type": "FIXED_RANGE", "startIndex": 2, "endIndex": 5},
                    "fields": "fontSize",
                    "cellLocation": {"rowIndex": 1, "columnIndex": 0},
                }
            },
        ),
        (
            remplacer_tout_texte("{{phase.titre}}", "Cadrage", pages=["phase_2"]),
            {
                "replaceAllText": {
                    "containsText": {"text": "{{phase.titre}}", "matchCase": True},
                    "replaceText": "Cadrage",
                    "pageObjectIds": ["phase_2"],
                }
            },
        ),
        (
            transformer_element("carte", Transformation(translation_x_emu=100), relative=True),
            {
                "updatePageElementTransform": {
                    "objectId": "carte",
                    "transform": {
                        "scaleX": 1.0,
                        "scaleY": 1.0,
                        "shearX": 0.0,
                        "shearY": 0.0,
                        "translateX": 100,
                        "translateY": 0.0,
                        "unit": "EMU",
                    },
                    "applyMode": "RELATIVE",
                }
            },
        ),
        (
            inserer_colonnes_tableau("t", 2, nombre=4),
            {
                "insertTableColumns": {
                    "tableObjectId": "t",
                    "cellLocation": {"rowIndex": 0, "columnIndex": 2},
                    "insertRight": True,
                    "number": 4,
                }
            },
        ),
        (
            supprimer_colonne_tableau("t", 3),
            {
                "deleteTableColumn": {
                    "tableObjectId": "t",
                    "cellLocation": {"rowIndex": 0, "columnIndex": 3},
                }
            },
        ),
        (
            regler_largeur_colonnes("t", 450_000, colonnes=range(1, 3)),
            {
                "updateTableColumnProperties": {
                    "objectId": "t",
                    "columnIndices": [1, 2],
                    "tableColumnProperties": {"columnWidth": {"magnitude": 450_000, "unit": "EMU"}},
                    "fields": "columnWidth",
                }
            },
        ),
        (
            mettre_au_premier_plan(["jalon_1", "jalon_2"]),
            {
                "updatePageElementsZOrder": {
                    "pageElementObjectIds": ["jalon_1", "jalon_2"],
                    "operation": "BRING_TO_FRONT",
                }
            },
        ),
        (
            inserer_texte("t", "Cadrage", cellule=(2, 0)),
            {
                "insertText": {
                    "objectId": "t",
                    "text": "Cadrage",
                    "insertionIndex": 0,
                    "cellLocation": {"rowIndex": 2, "columnIndex": 0},
                }
            },
        ),
        (
            supprimer_texte("forme", debut=3),
            {
                "deleteText": {
                    "objectId": "forme",
                    "textRange": {"type": "FROM_START_INDEX", "startIndex": 3},
                }
            },
        ),
        (
            inserer_ligne_tableau_docs(12, 1, onglet="t.0"),
            {
                "insertTableRow": {
                    "tableCellLocation": {
                        "tableStartLocation": {"index": 12, "tabId": "t.0"},
                        "rowIndex": 1,
                        "columnIndex": 0,
                    },
                    "insertBelow": True,
                }
            },
        ),
        (
            supprimer_ligne_tableau_docs(12, 1),
            {
                "deleteTableRow": {
                    "tableCellLocation": {
                        "tableStartLocation": {"index": 12},
                        "rowIndex": 1,
                        "columnIndex": 0,
                    }
                }
            },
        ),
        (
            supprimer_intervalle_docs(5, 9),
            {"deleteContentRange": {"range": {"startIndex": 5, "endIndex": 9}}},
        ),
        (
            epingler_entete_tableau_docs(12),
            {
                "pinTableHeaderRows": {
                    "tableStartLocation": {"index": 12},
                    "pinnedHeaderRowsCount": 1,
                }
            },
        ),
        (
            inserer_texte_docs("Rapport", 15),
            {"insertText": {"text": "Rapport", "location": {"index": 15}}},
        ),
    ],
)
def test_gen09_chaque_constructeur_rend_la_requete_de_la_reference(requete, attendu):
    """Noms et champs exacts de la référence Google, vérifiés le 2026-10-19."""
    assert requete == attendu


def test_gen09_le_remplacement_sans_restriction_est_celui_des_balises():
    """Sans `pages`, le corps est celui de `remplacer_balises` — aucune page restreinte."""
    assert "pageObjectIds" not in remplacer_tout_texte("{{a}}", "1")["replaceAllText"]


def test_gen12_une_couleur_du_theme_suit_le_theme():
    requete = colorer_cellules("t", Couleur(theme="ACCENT2"), ligne=0, colonne=0)
    fond = requete["updateTableCellProperties"]["tableCellProperties"]["tableCellBackgroundFill"]
    assert fond == {"solidFill": {"color": {"themeColor": "ACCENT2"}}}


@pytest.mark.parametrize(
    ("appel", "motif"),
    [
        (lambda: dupliquer_objet("p", {"p": "abc"}), "Identifiants"),  # moins de 5 caractères
        (lambda: dupliquer_objet("p", {"p": "-commence-mal"}), "Identifiants"),
        (
            lambda: inserer_lignes_tableau("t", 0, nombre=MAX_LIGNES_PAR_INSERTION + 1),
            "de 1 à 20",
        ),
        (lambda: inserer_lignes_tableau("t", 0, nombre=0), "de 1 à 20"),
        (lambda: colorer_cellules("t", Couleur(), ligne=0, colonne=0), "Couleur sans"),
        (lambda: changer_taille_texte("f", 10, debut=5, fin=5), "Intervalle"),
        (lambda: inserer_colonnes_tableau("t", 0, nombre=21), "de 1 à 20"),
        (lambda: regler_largeur_colonnes("t", 500_000, colonnes=[]), "Aucune colonne"),
        (lambda: mettre_au_premier_plan([]), "Aucun élément"),
        (lambda: supprimer_intervalle_docs(9, 5), "Intervalle"),
        (lambda: epingler_entete_tableau_docs(1, -1), "négatif"),
    ],
)
def test_gen09_un_constructeur_refuse_ce_que_google_refuserait(appel, motif):
    """Ce que la référence énonce et qu'un appelant manquerait sans le voir avant le `400`."""
    with pytest.raises(ValueError, match=motif):
        appel()


def test_gen09_identifiants_imposes_selon_la_reference():
    assert identifiant_objet_valide("phase_2:titre-1")
    assert not identifiant_objet_valide("a" * 51)
    assert not identifiant_objet_valide("é_phase")


# --- Masques `fields` ---------------------------------------------------------------------------


def test_gen09_les_masques_s_analysent_et_ecartent_masters_et_layouts():
    """Le faux service analyse le masque comme Google : un masque mal formé lèverait ici."""
    arbre = analyser_masque(MASQUE_PRESENTATION)
    assert set(arbre) == {"pageSize", "slides"}
    assert set(analyser_masque(MASQUE_DOCUMENT)) == {"tabs"}


def test_gen09_le_masque_ne_garde_que_le_demande():
    brut = presentation(diapositive("d", forme("f", "texte")))
    filtre = filtrer(brut, analyser_masque(MASQUE_PRESENTATION))
    assert "masters" not in filtre
    assert "layouts" not in filtre
    assert "pageType" not in filtre["slides"][0]


async def test_gen09_la_lecture_structuree_passe_son_masque(client, drive_simule):
    pc = _deposer(drive_simule, _pc_simulee(), MIME_PRESENTATION)
    pvf = _deposer(drive_simule, _pvf_simule(), MIME_DOCUMENT)

    await client.lire_structure(file_id=pc, mime_type=MIME_PRESENTATION)
    await client.lire_structure(file_id=pvf, mime_type=MIME_DOCUMENT)

    assert drive_simule.parametres("get.presentationId")[0]["fields"] == MASQUE_PRESENTATION
    lecture_docs = drive_simule.parametres("get.documentId")[0]
    assert lecture_docs["fields"] == MASQUE_DOCUMENT
    assert lecture_docs["includeTabsContent"] is True


# --- Lecture structurée : Slides --------------------------------------------------------------


async def test_gen09_lire_structure_d_une_presentation(client, drive_simule):
    """Identifiants, rang, sortes, tailles en EMU, fragments et polices, tableau, groupe, notes."""
    pc = _deposer(drive_simule, _pc_simulee(), MIME_PRESENTATION)

    structure = await client.lire_structure(file_id=pc, mime_type=MIME_PRESENTATION)

    assert isinstance(structure, StructurePresentation)
    assert (structure.largeur_page_emu, structure.hauteur_page_emu) == (
        LARGEUR_PAGE_EMU,
        HAUTEUR_PAGE_EMU,
    )
    phase, budget = structure.diapositives
    assert (phase.object_id, phase.rang, budget.rang) == ("phase", 0, 1)
    assert phase.notes == "consigne : une diapositive par phase\n"
    assert phase.notes_object_id == "phase_notes_texte"

    titre = structure.element("phase_titre")
    assert titre is not None
    assert titre.sorte is SorteElement.FORME
    assert titre.titre == "titre"
    assert titre.taille is not None
    assert titre.taille.largeur_emu == 3_000_000
    assert (titre.transformation.translation_x_emu, titre.transformation.translation_y_emu) == (
        10,
        20,
    )
    assert titre.texte is not None
    assert titre.texte.texte == "{{phase.titre}}\n"
    assert [(f.debut, f.fin, f.taille_police_pt) for f in titre.texte.fragments] == [(0, 16, 24)]

    groupe_ = structure.element("phase_groupe")
    assert groupe_ is not None
    assert groupe_.sorte is SorteElement.GROUPE
    assert [e.object_id for e in groupe_.enfants] == ["phase_pastille"]
    assert [e.object_id for e in phase.elements_a_plat()] == [
        "phase_titre",
        "phase_texte",
        "phase_groupe",
        "phase_pastille",
    ]

    element_tableau = structure.element("budget_tableau")
    assert element_tableau is not None
    assert element_tableau.tableau is not None
    table = element_tableau.tableau
    assert (table.nb_lignes, table.nb_colonnes) == (3, 2)
    assert [ligne.hauteur_emu for ligne in table.lignes] == [400_000] * 3
    assert table.largeurs_colonnes_emu == (1_500_000, 1_500_000)
    cellule = table.lignes[1].cellules[1]
    assert (cellule.ligne, cellule.colonne, cellule.texte.texte) == (1, 1, "{{phase.prix}}\n")
    assert cellule.texte.fragments[0].taille_police_pt == 12


def test_gen09_unites_points_marqueurs_et_couleurs_de_slides():
    """Une longueur en `PT` est ramenée en EMU ; un marqueur de paragraphe n'est pas un fragment ;
    une couleur de thème et une couleur RVB se lisent toutes deux."""
    structure = lire_presentation(
        {
            "pageSize": {"width": {"magnitude": 720, "unit": "PT"}},
            "slides": [
                {
                    "objectId": "d",
                    "pageElements": [
                        {
                            "objectId": "f",
                            "size": {"width": {"magnitude": 10, "unit": "PT"}},
                            "transform": {"scaleX": 2, "translateX": 3, "unit": "PT"},
                            "shape": {
                                "text": {
                                    "textElements": [
                                        {"endIndex": 3, "paragraphMarker": {}},
                                        {
                                            "endIndex": 3,
                                            "textRun": {
                                                "content": "ab\n",
                                                "style": {
                                                    "fontSize": {"magnitude": 9, "unit": "PT"}
                                                },
                                            },
                                        },
                                    ]
                                },
                                "shapeProperties": {
                                    "shapeBackgroundFill": {
                                        "solidFill": {"color": {"themeColor": "ACCENT1"}}
                                    }
                                },
                            },
                        },
                        {"objectId": "ligne", "line": {}},
                    ],
                }
            ],
        }
    )

    assert structure.largeur_page_emu == 720 * EMU_PAR_PT
    element = structure.diapositives[0].elements[0]
    assert element.taille is not None
    assert element.taille.largeur_emu == 10 * EMU_PAR_PT
    assert element.transformation.echelle_x == 2
    assert element.transformation.echelle_y == 1  # absente : 1
    assert element.transformation.translation_x_emu == 3 * EMU_PAR_PT
    assert element.texte is not None
    assert [(f.debut, f.fin, f.contenu) for f in element.texte.fragments] == [(0, 3, "ab\n")]
    assert element.fond == Couleur(theme="ACCENT1")
    assert structure.diapositives[0].elements[1].sorte is SorteElement.AUTRE


# --- Lecture structurée : Docs ------------------------------------------------------------------


async def test_gen09_lire_structure_d_un_document(client, drive_simule):
    """Indices UTF-16 du corps, tableau et ses lignes, en-tête par segment."""
    pvf = _deposer(drive_simule, _pvf_simule(), MIME_DOCUMENT)

    structure = await client.lire_structure(file_id=pvf, mime_type=MIME_DOCUMENT)

    assert isinstance(structure, StructureDocument)
    (onglet,) = structure.onglets
    assert onglet.onglet_id == "t.0"
    saut, intro, element_tableau, annexe, fin = onglet.corps
    assert saut.sorte is SorteElementDocs.SAUT_DE_SECTION
    assert (intro.debut, intro.fin, intro.texte) == (1, 7, "Intro\n")
    assert element_tableau.sorte is SorteElementDocs.TABLEAU
    assert element_tableau.debut == 7
    table = element_tableau.tableau
    assert table is not None
    assert (table.nb_lignes, table.nb_colonnes) == (2, 2)
    modele = table.lignes[1]
    assert [c.texte for c in modele.cellules] == ["{{livrable.nom}}\n", "{{livrable.piece}}\n"]
    # Contenu d'une cellule : début du tableau + 1 (tableau) + 1 (ligne) + 1 (cellule).
    assert table.lignes[0].cellules[0].contenu[0].debut == element_tableau.debut + 3
    assert annexe.debut == element_tableau.fin
    assert fin.texte == "Fin\n"
    assert list(onglet.tableaux()) == [element_tableau]
    assert onglet.entetes["h.0"][0].texte == "PVF {{numero_etude}}\n"


def test_gen09_les_onglets_enfants_sont_mis_a_plat():
    structure = lire_document(
        {
            "tabs": [
                {
                    "tabProperties": {"tabId": "t.0", "title": "Principal"},
                    "documentTab": {"body": {"content": []}},
                    "childTabs": [
                        {
                            "tabProperties": {"tabId": "t.1"},
                            "documentTab": {"body": {"content": []}},
                        }
                    ],
                }
            ]
        }
    )

    assert [o.onglet_id for o in structure.onglets] == ["t.0", "t.1"]
    assert structure.onglets[0].titre == "Principal"


async def test_nfr06_un_document_sans_onglet_est_inexploitable_a_la_structure(client, drive_simule):
    pvf = _deposer(drive_simule, {"documentId": "x", "tabs": []}, MIME_DOCUMENT)

    with pytest.raises(IntegrationError) as capture:
        await client.lire_structure(file_id=pvf, mime_type=MIME_DOCUMENT)

    assert capture.value.code == "reponse_inexploitable"


async def test_gen09_un_fichier_depose_en_texte_se_lit_aussi_structure(client, drive_simule):
    """Le faux service déduit une structure du texte d'un fichier : un paragraphe par ligne."""
    document_id = drive_simule.ajouter_fichier("Doc", parents=(RACINE,), texte="Un\nDeux")

    structure = await client.lire_structure(file_id=document_id, mime_type=MIME_DOCUMENT)

    assert isinstance(structure, StructureDocument)
    assert [e.texte for e in structure.onglets[0].corps[1:]] == ["Un\n", "Deux\n"]


@pytest.mark.parametrize(
    ("structure", "mime_type"),
    [(_pc_simulee, MIME_PRESENTATION), (_pvf_simule, MIME_DOCUMENT)],
    ids=["slides", "docs"],
)
async def test_gen09_lu_entier_le_template_a_la_structure_du_masque(
    client, drive_simule, structure, mime_type
):
    """Le masque de `lire_structure` ne fait que restreindre la réponse : la structure tirée du
    `get` entier de `lire_entier` — celui du relevé des balises — est la même, et son texte
    est celui de `texte()`."""
    file_id = _deposer(drive_simule, structure(), mime_type)

    lu = await client.lire_entier(file_id=file_id, mime_type=mime_type)

    assert lu.structure() == await client.lire_structure(file_id=file_id, mime_type=mime_type)
    assert lu.texte == await client.texte(file_id=file_id, mime_type=mime_type)
    masques = [bool(kw.get("fields")) for nom, kw in drive_simule.appels if nom.startswith("get.")]
    assert masques == [False, True, False]


async def test_un_type_non_structurable_est_refuse_avant_tout_appel(client, drive_simule):
    with pytest.raises(ValueError, match="non lisible"):
        await client.lire_structure(file_id="X", mime_type=MIME_PDF)
    with pytest.raises(ValueError, match="non modifiable"):
        await client.appliquer(file_id="X", mime_type=MIME_PDF, requetes=[supprimer_objet("a")])

    assert drive_simule.appels == []


# --- `appliquer` et enchaînements ---------------------------------------------------------------


async def test_gen12_dupliquer_inserer_supprimer_relu_par_lire_structure(client, drive_simule):
    """L'enchaînement d'un rendu Slides, en **un** lot, relu ensuite.

    Diapositive de phase dupliquée avec des identifiants imposés — les requêtes suivantes du
    même lot visent déjà la copie —, balises d'élément remplies sur la seule copie, tableau du
    budget étendu puis amputé de son total, texte réduit.
    """
    pc = _deposer(drive_simule, _pc_simulee(), MIME_PRESENTATION)
    requetes = [
        dupliquer_objet("phase", {"phase": "phase_2", "phase_titre": "phase_2_titre"}),
        remplacer_tout_texte("{{phase.titre}}", "Cadrage", pages=["phase_2"]),
        changer_taille_texte("phase_2_titre", 18),
        inserer_lignes_tableau("budget_tableau", 1, nombre=2),
        inserer_texte("budget_tableau", "Réalisation", cellule=(2, 0)),
        supprimer_ligne_tableau("budget_tableau", 4),
        regler_hauteur_min_lignes("budget_tableau", 600_000),
        colorer_cellules("budget_tableau", Couleur(rvb=(0.1, 0.2, 0.3)), ligne=0, colonne=0),
        supprimer_objet("phase_groupe"),
    ]

    reponses = await client.appliquer(file_id=pc, mime_type=MIME_PRESENTATION, requetes=requetes)

    assert len(drive_simule.parametres("batchUpdate.presentationId")) == 1
    assert len(reponses) == len(requetes)
    assert reponses[0] == {"duplicateObject": {"objectId": "phase_2"}}
    assert reponses[1] == {"replaceAllText": {"occurrencesChanged": 1}}
    assert reponses[3] == {}

    structure = await client.lire_structure(file_id=pc, mime_type=MIME_PRESENTATION)
    assert isinstance(structure, StructurePresentation)
    assert [d.object_id for d in structure.diapositives] == ["phase", "phase_2", "budget"]
    originale, copie, _budget = structure.diapositives

    titre_copie = structure.element("phase_2_titre")
    assert titre_copie is not None
    assert titre_copie.texte is not None
    assert titre_copie.texte.texte == "Cadrage\n"
    assert titre_copie.texte.fragments[0].taille_police_pt == 18
    # La copie a ses propres identifiants : l'original n'est touché ni par le remplacement, ni
    # par la suppression du groupe… sauf celle-ci, qui ne visait que lui.
    titre_original = structure.element("phase_titre")
    assert titre_original is not None
    assert titre_original.texte is not None
    assert titre_original.texte.texte == "{{phase.titre}}\n"
    assert structure.element("phase_groupe") is None
    groupes_copie = [e for e in copie.elements if e.sorte is SorteElement.GROUPE]
    assert len(groupes_copie) == 1
    assert groupes_copie[0].object_id != "phase_groupe"
    assert copie.notes == originale.notes
    assert copie.notes_object_id not in (None, originale.notes_object_id)

    element_tableau = structure.element("budget_tableau")
    assert element_tableau is not None
    assert element_tableau.tableau is not None
    table = element_tableau.tableau
    assert table.nb_lignes == 4
    assert [ligne.cellules[0].texte.texte for ligne in table.lignes] == [
        "Phase\n",
        "{{phase.titre}}\n",
        "Réalisation",
        "",
    ]
    assert [c.ligne for ligne in table.lignes for c in ligne.cellules[:1]] == [0, 1, 2, 3]
    assert {ligne.hauteur_min_emu for ligne in table.lignes} == {600_000}
    assert table.lignes[0].cellules[0].fond == Couleur(rvb=(0.1, 0.2, 0.3))


async def test_gen11_deplacer_une_carte_compose_sa_transformation(client, drive_simule):
    """`RELATIVE` compose : un décalage pur s'ajoute à la translation existante."""
    pc = _deposer(drive_simule, _pc_simulee(), MIME_PRESENTATION)

    await client.appliquer(
        file_id=pc,
        mime_type=MIME_PRESENTATION,
        requetes=[
            transformer_element(
                "phase_titre", Transformation(translation_x_emu=100), relative=True
            ),
            transformer_element("phase_texte", Transformation(echelle_x=0.5, translation_y_emu=7)),
        ],
    )

    structure = await client.lire_structure(file_id=pc, mime_type=MIME_PRESENTATION)
    assert isinstance(structure, StructurePresentation)
    titre, texte = structure.element("phase_titre"), structure.element("phase_texte")
    assert titre is not None
    assert texte is not None
    assert titre.transformation.translation_x_emu == 110
    assert texte.transformation == Transformation(echelle_x=0.5, translation_y_emu=7)


async def test_gen13_colonnes_inserees_supprimees_elargies_et_jalon_au_premier_plan(
    client, drive_simule
):
    """Les colonnes de temps d'un échéancier : insérées à droite de la dernière (son style, une
    cellule vide), la première de temps supprimée, toutes élargies ; une forme passée devant le
    tableau."""
    pc = _deposer(drive_simule, _pc_simulee(), MIME_PRESENTATION)

    await client.appliquer(
        file_id=pc,
        mime_type=MIME_PRESENTATION,
        requetes=[
            colorer_cellules("budget_tableau", Couleur(rvb=(1.0, 0.0, 0.0)), ligne=0, colonne=1),
            inserer_colonnes_tableau("budget_tableau", 1, nombre=2),
            supprimer_colonne_tableau("budget_tableau", 1),
            regler_largeur_colonnes("budget_tableau", 450_000, colonnes=[1, 2]),
            mettre_au_premier_plan(["budget_tableau"]),
        ],
    )

    structure = await client.lire_structure(file_id=pc, mime_type=MIME_PRESENTATION)
    assert isinstance(structure, StructurePresentation)
    budget = structure.diapositives[1]
    assert [e.object_id for e in budget.elements] == ["photo", "budget_tableau"]
    table = budget.elements[1].tableau
    assert table is not None
    assert table.nb_colonnes == 3
    assert table.largeurs_colonnes_emu[1:] == (450_000, 450_000)
    entete = table.lignes[0].cellules
    assert [c.texte.texte for c in entete] == ["Phase\n", "", ""]
    assert [c.fond for c in entete[1:]] == [Couleur(rvb=(1.0, 0.0, 0.0))] * 2


@pytest.mark.parametrize(
    "requete",
    [
        regler_largeur_colonnes("budget_tableau", 406_399, colonnes=[0]),
        mettre_au_premier_plan(["phase_pastille"]),
        mettre_au_premier_plan(["phase_titre", "photo"]),
    ],
    ids=["colonne_trop_etroite", "element_groupe", "deux_pages"],
)
async def test_gen13_le_faux_service_refuse_ce_que_slides_refuserait(client, drive_simule, requete):
    pc = _deposer(drive_simule, _pc_simulee(), MIME_PRESENTATION)

    with pytest.raises(IntegrationError):
        await client.appliquer(file_id=pc, mime_type=MIME_PRESENTATION, requetes=[requete])


def test_gen09_un_objet_en_ligne_compte_dans_les_indices_du_texte_docs():
    """Une image en ligne avant `{{bloc}}` occupe un indice : la position trouvée dans le
    texte recollé doit être celle de l'API, sinon une suppression vise le mauvais caractère."""
    paragraphe = {
        "startIndex": 1,
        "endIndex": 11,
        "paragraph": {
            "elements": [
                {"startIndex": 1, "endIndex": 2, "inlineObjectElement": {}},
                {"startIndex": 2, "endIndex": 11, "textRun": {"content": "{{bloc}}\n"}},
            ]
        },
    }
    onglet = {"tabProperties": {"tabId": "t"}, "documentTab": {"body": {"content": [paragraphe]}}}
    structure = lire_document({"tabs": [onglet]})

    element = structure.onglets[0].corps[0]
    assert element.debut + element.texte.index("{{bloc}}") == 2
    assert len(element.texte) == element.fin - element.debut


async def test_gen10_inserer_une_ligne_docs_decale_la_suite(client, drive_simule):
    """Docs : ligne insérée sous la ligne modèle, remplie, en-tête épinglé, annexe supprimée —
    et les indices de tout ce qui suit décalés, relus par `lire_structure`."""
    pvf = _deposer(drive_simule, _pvf_simule(), MIME_DOCUMENT)
    avant = await client.lire_structure(file_id=pvf, mime_type=MIME_DOCUMENT)
    assert isinstance(avant, StructureDocument)
    _saut, _intro, tableau_avant, annexe_avant, _fin = avant.onglets[0].corps
    debut = tableau_avant.debut
    # La ligne ajoutée en dernier prend la place du caractère de fin du tableau (`fin - 1`) :
    # sa première cellule commence un cran plus loin, son paragraphe encore un cran après.
    premiere_cellule = tableau_avant.fin + 1

    reponses = await client.appliquer(
        file_id=pvf,
        mime_type=MIME_DOCUMENT,
        requetes=[
            inserer_ligne_tableau_docs(debut, 1),
            inserer_texte_docs("Rapport", premiere_cellule),
            epingler_entete_tableau_docs(debut),
        ],
    )

    assert reponses[1] == {}

    apres = await client.lire_structure(file_id=pvf, mime_type=MIME_DOCUMENT)
    assert isinstance(apres, StructureDocument)
    _saut, intro, element_tableau, annexe, fin = apres.onglets[0].corps
    assert intro.texte == "Intro\n"
    table = element_tableau.tableau
    assert table is not None
    assert table.nb_lignes == 3
    assert [c.texte for c in table.lignes[2].cellules] == ["Rapport\n", "\n"]
    assert [ligne.entete for ligne in table.lignes] == [True, False, False]
    # Ligne : son caractère (1) et deux cellules vides (2 × 2) + « Rapport » (7).
    assert annexe.debut - annexe_avant.debut == (1 + 2 * 2) + len("Rapport")
    assert annexe.texte == "Annexe\n"
    assert fin.debut == annexe.fin

    await client.appliquer(
        file_id=pvf,
        mime_type=MIME_DOCUMENT,
        requetes=[supprimer_intervalle_docs(annexe.debut, annexe.fin)],
    )
    final = await client.lire_structure(file_id=pvf, mime_type=MIME_DOCUMENT)
    assert isinstance(final, StructureDocument)
    assert [e.texte for e in final.onglets[0].corps if e.texte] == ["Intro\n", "Fin\n"]
    assert drive_simule.textes[pvf].endswith("Fin")


async def test_gen10_les_balises_d_un_document_compose_restent_remplissables(
    client, drive_simule, docs_slides_simule
):
    """`remplacer_balises` et `texte()` voient le document structuré, et l'export suit."""
    pvf = _deposer(drive_simule, _pvf_simule(), MIME_DOCUMENT)

    assert "{{livrable.nom}}" in await client.texte(file_id=pvf, mime_type=MIME_DOCUMENT)
    occurrences = await client.remplacer_balises(
        file_id=pvf, mime_type=MIME_DOCUMENT, remplacements={"{{numero_etude}}": "0421"}
    )

    assert occurrences == {"{{numero_etude}}": 1}
    structure = await client.lire_structure(file_id=pvf, mime_type=MIME_DOCUMENT)
    assert isinstance(structure, StructureDocument)
    assert structure.onglets[0].entetes["h.0"][0].texte == "PVF 0421\n"


async def test_gen03_une_copie_garde_sa_structure(client, client_drive, drive_simule):
    """`files.copy` recopie le document, structure comprise : on compose la copie, jamais le
    template."""
    template = _deposer(drive_simule, _pc_simulee(), MIME_PRESENTATION)
    copie = await client_drive.copier(file_id=template, dossier_id=RACINE, nom="PC 0421")

    await client.appliquer(
        file_id=copie.id, mime_type=MIME_PRESENTATION, requetes=[supprimer_objet("budget")]
    )

    copie_lue = await client.lire_structure(file_id=copie.id, mime_type=MIME_PRESENTATION)
    template_lu = await client.lire_structure(file_id=template, mime_type=MIME_PRESENTATION)
    assert isinstance(copie_lue, StructurePresentation)
    assert isinstance(template_lu, StructurePresentation)
    assert [d.object_id for d in copie_lue.diapositives] == ["phase"]
    assert len(template_lu.diapositives) == 2


# --- Erreurs, rejeux, journaux --------------------------------------------------------------


async def test_nfr06_un_lot_refuse_par_google_ne_laisse_rien(client, drive_simule, caplog):
    """Une requête invalide en fin de lot : `400`, et **aucune** des précédentes n'est appliquée.

    L'erreur est celle des autres appels Google (`IntegrationError`, service `drive`), et rien du
    document n'apparaît ni dans son message ni dans les journaux (NFR-05, MET-18).
    """
    caplog.set_level(logging.DEBUG)
    pc = _deposer(drive_simule, _pc_simulee(), MIME_PRESENTATION)
    avant = await client.lire_structure(file_id=pc, mime_type=MIME_PRESENTATION)

    with pytest.raises(IntegrationError) as capture:
        await client.appliquer(
            file_id=pc,
            mime_type=MIME_PRESENTATION,
            requetes=[
                remplacer_tout_texte("{{phase.titre}}", "Donnée confidentielle"),
                supprimer_objet("objet_inexistant"),
            ],
        )

    assert capture.value.service == "drive"
    assert capture.value.code == "http_400"
    assert "confidentielle" not in str(capture.value)
    assert "confidentielle" not in caplog.text
    assert await client.lire_structure(file_id=pc, mime_type=MIME_PRESENTATION) == avant


async def test_nfr06_supprimer_le_paragraphe_qui_precede_un_tableau_est_refuse(
    client, drive_simule
):
    """« Deleting the newline before a table … without deleting that element » : `400`.

    À savoir pour un paragraphe conditionnel (GEN-14) placé juste avant un tableau.
    """
    pvf = _deposer(drive_simule, _pvf_simule(), MIME_DOCUMENT)
    structure = await client.lire_structure(file_id=pvf, mime_type=MIME_DOCUMENT)
    assert isinstance(structure, StructureDocument)
    intro = structure.onglets[0].corps[1]

    with pytest.raises(IntegrationError) as capture:
        await client.appliquer(
            file_id=pvf,
            mime_type=MIME_DOCUMENT,
            requetes=[supprimer_intervalle_docs(intro.debut, intro.fin)],
        )

    assert capture.value.code == "http_400"


async def test_nfr06_une_panne_google_a_la_composition_est_une_panne_nommee(client, drive_simule):
    pc = _deposer(drive_simule, _pc_simulee(), MIME_PRESENTATION)
    drive_simule.erreur = erreur_http(500)

    with pytest.raises(IntegrationError) as capture:
        await client.appliquer(
            file_id=pc, mime_type=MIME_PRESENTATION, requetes=[supprimer_objet("budget")]
        )

    assert capture.value.code == "http_500"
    drive_simule.erreur = None
    relu = await client.lire_structure(file_id=pc, mime_type=MIME_PRESENTATION)
    assert isinstance(relu, StructurePresentation)
    assert len(relu.diapositives) == 2


async def test_nfr07_la_lecture_est_rejouee_la_composition_jamais(drive_simule, docs_slides_simule):
    """`num_retries` porte `EXTERNAL_MAX_RETRIES` sur la lecture structurée ; un lot de
    composition, qui n'est pas idempotent, n'est jamais rejoué (`_batch_update`)."""
    pc = _deposer(drive_simule, _pc_simulee(), MIME_PRESENTATION)
    client = DocsSlidesClient(service_account_json="{}", max_retries=2)
    drive_simule.erreurs_transitoires = [erreur_http(503)]

    with pytest.raises(IntegrationError):
        await client.appliquer(
            file_id=pc, mime_type=MIME_PRESENTATION, requetes=[supprimer_objet("budget")]
        )
    drive_simule.erreurs_transitoires = [erreur_http(503)]
    structure = await client.lire_structure(file_id=pc, mime_type=MIME_PRESENTATION)

    assert isinstance(structure, StructurePresentation)
    assert len(structure.diapositives) == 2
    assert drive_simule.num_retries_recus == [0, 2]


async def test_un_lot_vide_n_appelle_pas_l_api(client, drive_simule):
    """Google refuse un `requests` vide en `400` : rien à faire se règle sans appel."""
    assert await client.appliquer(file_id="X", mime_type=MIME_DOCUMENT, requetes=[]) == []
    assert drive_simule.appels == []
