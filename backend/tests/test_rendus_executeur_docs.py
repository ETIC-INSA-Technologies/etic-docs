"""Exécuteur des rendus d'un Google Docs — GEN-10 (tableau), GEN-14 (bloc conditionnel), GEN-04.

Le vrai client Docs/Slides, sur le faux service Google : la copie est lue (`lire_structure`),
analysée (`marqueurs`), composée en un `batchUpdate`, puis **relue** — c'est le document que
l'utilisateur ouvrirait qui est vérifié, pas la liste des requêtes.
"""

from __future__ import annotations

import pytest

from app.integrations.docs_slides import DocsSlidesClient
from app.integrations.docs_slides_structure import (
    SorteElementDocs,
    StructureDocument,
    lire_document,
)
from app.integrations.drive import MIME_DOCUMENT
from app.services.rendus.conditions import DonneeConditionManquanteError
from app.services.rendus.elements import ElementManquantError
from app.services.rendus.executeur_docs import composer_docs, requetes_docs
from app.services.rendus.marqueurs import analyser_document
from tests.faux_docs_slides_structure import document, paragraphe, tableau_docs
from tests.faux_elements import FauxElements

TABLEAU_LIVRABLES = [
    ["Livrable", "Description", "Pièce"],
    ["{{livrable.nom}} ({{livrable.format}})", "{{livrable.fonctionnalites}}", "{{numero}}"],
    ["Total", "", "{{nb_livrables}}"],
]


def _pvf(*avant, apres=()) -> dict:
    """Un PVF : titre, éventuels paragraphes, tableau des livrables (en-tête épinglable, ligne
    modèle, total), conclusion."""
    return document(
        paragraphe("Procès-verbal de fin d'étude {{numero}}"),
        *avant,
        tableau_docs(TABLEAU_LIVRABLES, entete=1),
        paragraphe("Fait à Villeurbanne."),
        *apres,
    )


def _livrables(nombre: int) -> list[dict[str, str]]:
    return [
        {"nom": f"Livrable {rang}", "format": "PDF", "fonctionnalites": f"Fonction {rang}"}
        for rang in range(1, nombre + 1)
    ]


@pytest.fixture
def client(docs_slides_simule) -> DocsSlidesClient:
    return DocsSlidesClient(service_account_json='{"type": "service_account"}')


async def _lire(client: DocsSlidesClient, file_id: str) -> StructureDocument:
    structure = await client.lire_structure(file_id=file_id, mime_type=MIME_DOCUMENT)
    assert isinstance(structure, StructureDocument)
    return structure


async def _composer(client, drive_simule, structure: dict, elements, donnees=None):
    file_id = drive_simule.ajouter_fichier(
        "Copie", parents=("RACINE",), mime_type=MIME_DOCUMENT, structure=structure
    )
    analyse = analyser_document(await _lire(client, file_id))
    assert analyse.constats == ()
    await composer_docs(
        client, file_id=file_id, analyse=analyse, fournisseur=elements, donnees=donnees or {}
    )
    return file_id, await _lire(client, file_id)


def _textes_corps(structure: StructureDocument) -> list[str]:
    """Le corps, un texte par paragraphe et `[tableau]` pour un tableau."""
    return [
        "[tableau]" if e.sorte is SorteElementDocs.TABLEAU else e.texte.removesuffix("\n")
        for e in structure.onglets[0].corps
        if e.sorte is not SorteElementDocs.SAUT_DE_SECTION
    ]


def _lignes(structure: StructureDocument) -> list[list[str]]:
    (tableau,) = structure.onglets[0].tableaux()
    assert tableau.tableau is not None
    return [
        [cellule.texte.removesuffix("\n") for cellule in ligne.cellules]
        for ligne in tableau.tableau.lignes
    ]


def _entetes(structure: StructureDocument) -> list[bool]:
    (tableau,) = structure.onglets[0].tableaux()
    assert tableau.tableau is not None
    return [ligne.entete for ligne in tableau.tableau.lignes]


# --- Tableau à lignes répétées (GEN-10) ---------------------------------------------------


@pytest.mark.parametrize("nombre", [1, 3, 12])
async def test_gen10_la_ligne_modele_est_reproduite_pour_chaque_livrable(
    client, drive_simule, nombre: int
):
    """PVF à 1, 3 et 12 livrables : une ligne par livrable dans l'ordre, l'en-tête **épinglé**
    — Docs le répète en haut de chaque page quand le tableau s'étend sur deux —, le total après
    les lignes, et les balises ordinaires laissées au remplacement qui suit."""
    elements = FauxElements({"livrables": _livrables(nombre)})

    _, compose = await _composer(client, drive_simule, _pvf(), elements)

    attendues = [
        [f"Livrable {rang} (PDF)", f"Fonction {rang}", "{{numero}}"]
        for rang in range(1, nombre + 1)
    ]
    assert _lignes(compose) == [TABLEAU_LIVRABLES[0], *attendues, TABLEAU_LIVRABLES[2]]
    assert _entetes(compose) == [True] + [False] * (nombre + 1)
    assert _textes_corps(compose) == [
        "Procès-verbal de fin d'étude {{numero}}",
        "[tableau]",
        "Fait à Villeurbanne.",
    ]


async def test_gen10_une_valeur_sur_plusieurs_lignes_garde_ses_paragraphes(client, drive_simule):
    livrables = _livrables(2)
    livrables[0]["fonctionnalites"] = "Import\nExport"
    _, compose = await _composer(
        client, drive_simule, _pvf(), FauxElements({"livrables": livrables})
    )

    assert _lignes(compose)[1][1] == "Import\nExport"
    (tableau,) = compose.onglets[0].tableaux()
    assert tableau.tableau is not None
    assert len(tableau.tableau.lignes[1].cellules[1].contenu) == 2
    assert _lignes(compose)[2] == ["Livrable 2 (PDF)", "Fonction 2", "{{numero}}"]


async def test_gen04_un_livrable_sans_valeur_requise_refuse_avant_tout_envoi(client, drive_simule):
    livrables = _livrables(3)
    livrables[2]["nom"] = ""
    file_id = drive_simule.ajouter_fichier(
        "Copie", parents=("RACINE",), mime_type=MIME_DOCUMENT, structure=_pvf()
    )
    analyse = analyser_document(await _lire(client, file_id))
    avant = len(drive_simule.appels)

    with pytest.raises(ElementManquantError) as refus:
        await composer_docs(
            client,
            file_id=file_id,
            analyse=analyse,
            fournisseur=FauxElements({"livrables": livrables}),
            donnees={},
        )

    assert refus.value.manquante.cle == "livrables[3].nom"
    assert drive_simule.appels[avant:] == []


async def test_gen04_une_liste_vide_qu_aucun_bloc_n_encadre_refuse(client, drive_simule):
    file_id = drive_simule.ajouter_fichier(
        "Copie", parents=("RACINE",), mime_type=MIME_DOCUMENT, structure=_pvf()
    )
    analyse = analyser_document(await _lire(client, file_id))

    with pytest.raises(ElementManquantError) as refus:
        requetes_docs(analyse, FauxElements({"livrables": []}), {})

    assert refus.value.manquante.cle == "livrables"


# --- Bloc conditionnel (GEN-14) -----------------------------------------------------------


def _pvf_conditionnel() -> dict:
    """Une clause réservée aux entreprises, et le tableau encadré par un bloc : la liste des
    livrables y devient facultative. L'ouverture du second bloc précède le tableau."""
    return _pvf(
        paragraphe("{{#if type_client is Entreprise}}"),
        paragraphe("Clause réservée aux entreprises."),
        paragraphe("{{/if}}"),
        paragraphe("{{#if livrables not empty}}"),
        apres=(paragraphe("{{/if}}"), paragraphe("Signatures")),
    )


async def test_gen14_un_bloc_garde_perd_ses_seules_balises(client, drive_simule):
    _, compose = await _composer(
        client,
        drive_simule,
        _pvf_conditionnel(),
        FauxElements({"livrables": _livrables(2)}),
        {"type_client": "Entreprise"},
    )

    assert _textes_corps(compose) == [
        "Procès-verbal de fin d'étude {{numero}}",
        "Clause réservée aux entreprises.",
        # Le retour à la ligne qui précède un tableau ne se supprime pas : son texte seul part.
        "",
        "[tableau]",
        "Fait à Villeurbanne.",
        "Signatures",
    ]
    assert len(_lignes(compose)) == 4


async def test_gen14_un_bloc_dont_la_condition_est_fausse_disparait(client, drive_simule):
    _, compose = await _composer(
        client,
        drive_simule,
        _pvf_conditionnel(),
        FauxElements({"livrables": _livrables(1)}),
        {"type_client": "Particulier"},
    )

    assert _textes_corps(compose) == [
        "Procès-verbal de fin d'étude {{numero}}",
        "",
        "[tableau]",
        "Fait à Villeurbanne.",
        "Signatures",
    ]


def _pvfr_avenant() -> dict:
    """Une phrase qui ne cite l'avenant que s'il est signé, une clause d'entreprise qui est tout
    son paragraphe, et un bloc du texte dans un bloc du corps."""
    return document(
        paragraphe(
            "🎯 Convention {{reference}}{{#if avenant_signe is Oui}}, modifiée par l'avenant "
            "{{avenant}}{{/if}} et relative à {{titre}}."
        ),
        paragraphe("{{#if type_client is Entreprise}}Clause réservée aux entreprises.{{/if}}"),
        paragraphe("{{#if type_client is Entreprise}}"),
        paragraphe("Société{{#if avenant_signe is Oui}} engagée par avenant{{/if}}."),
        paragraphe("{{/if}}"),
        paragraphe("Fin{{#if avenant_signe is Oui}}{{/if}}"),
    )


@pytest.mark.parametrize(
    ("donnees", "attendu"),
    [
        (
            {"avenant_signe": "Oui", "type_client": "Entreprise"},
            [
                "🎯 Convention {{reference}}, modifiée par l'avenant {{avenant}} et relative à "
                "{{titre}}.",
                "Clause réservée aux entreprises.",
                "Société engagée par avenant.",
                "Fin",
            ],
        ),
        (
            {"avenant_signe": "Non", "type_client": "Particulier"},
            ["🎯 Convention {{reference}} et relative à {{titre}}.", "Fin"],
        ),
    ],
)
async def test_gen14_un_bloc_du_texte_d_un_paragraphe_part_ou_perd_ses_marques(
    client, drive_simule, donnees, attendu
):
    """Gardé, un bloc du texte perd ses marques ; retiré, il part entier, et un paragraphe qu'il
    vide part avec lui. Un bloc du corps retiré emporte les paragraphes qu'il encadre. Les
    indices de l'API comptent en UTF-16 : l'émoji en tête en vaut deux."""
    _, compose = await _composer(client, drive_simule, _pvfr_avenant(), FauxElements({}), donnees)

    assert _textes_corps(compose) == attendu


@pytest.mark.parametrize(
    ("a", "b", "attendu"),
    [
        ("Non", "Oui", "AByC"),
        ("Oui", "Non", "AxBC"),
        ("Non", "Non", "ABC"),
        ("Oui", "Oui", "AxByC"),
    ],
)
async def test_gen14_les_blocs_d_un_meme_paragraphe_se_decident_chacun(
    client, drive_simule, a, b, attendu
):
    """Plusieurs blocs dans un paragraphe, gardés et retirés mêlés : chaque coupe, émise de la
    fin vers le début, ne décale pas les suivantes."""
    structure = document(
        paragraphe("A{{#if a is Oui}}x{{/if}}B{{#if b is Oui}}y{{/if}}C"), paragraphe("Fin")
    )

    _, compose = await _composer(
        client, drive_simule, structure, FauxElements({}), {"a": a, "b": b}
    )

    assert _textes_corps(compose) == [attendu, "Fin"]


async def test_gen14_un_paragraphe_vide_devant_un_tableau_garde_son_retour_a_la_ligne(
    client, drive_simule
):
    """Docs refuse de supprimer le retour à la ligne qui précède un tableau : le paragraphe
    vidé par son bloc perd son texte et reste vide, comme un paragraphe de balise."""
    _, compose = await _composer(
        client,
        drive_simule,
        _pvf(paragraphe("{{#if type_client is Entreprise}}Clause.{{/if}}")),
        FauxElements({"livrables": _livrables(1)}),
        {"type_client": "Particulier"},
    )

    assert _textes_corps(compose) == [
        "Procès-verbal de fin d'étude {{numero}}",
        "",
        "[tableau]",
        "Fait à Villeurbanne.",
    ]


@pytest.mark.parametrize(("avenant_signe", "retraits"), [("Oui", False), ("Non", True)])
async def test_gen14_seul_un_bloc_du_texte_retire_fait_relire_la_copie(
    client, drive_simule, avenant_signe: str, retraits: bool
):
    structure = document(
        paragraphe("Convention{{#if avenant_signe is Oui}} modifiée{{/if}}."), paragraphe("Fin")
    )
    analyse = analyser_document(lire_document(structure))

    composition = requetes_docs(analyse, FauxElements({}), {"avenant_signe": avenant_signe})

    assert composition.retraits is retraits


@pytest.mark.parametrize(
    ("type_client", "retraits"), [("Entreprise", False), ("Particulier", True)]
)
async def test_gen14_seul_un_bloc_retire_fait_relire_la_copie(
    client, drive_simule, type_client: str, retraits: bool
):
    """Un bloc gardé ne perd que ses balises de bloc : aucune balise ordinaire n'est partie, et
    la génération ne relit pas le texte de la copie composée."""
    file_id = drive_simule.ajouter_fichier(
        "Copie", parents=("RACINE",), mime_type=MIME_DOCUMENT, structure=_pvf_conditionnel()
    )
    analyse = analyser_document(await _lire(client, file_id))

    composition = await composer_docs(
        client,
        file_id=file_id,
        analyse=analyse,
        fournisseur=FauxElements({"livrables": _livrables(1)}),
        donnees={"type_client": type_client},
    )

    assert composition.requetes
    assert composition.retraits is retraits


async def test_gen14_une_liste_facultative_vide_retire_son_bloc_sans_refus(client, drive_simule):
    """Aucun livrable : le bloc qui encadre le tableau part, tableau compris, et la génération
    aboutit — par exception à GEN-04."""
    elements = FauxElements({"livrables": []})

    _, compose = await _composer(
        client, drive_simule, _pvf_conditionnel(), elements, {"type_client": "Entreprise"}
    )

    assert _textes_corps(compose) == [
        "Procès-verbal de fin d'étude {{numero}}",
        "Clause réservée aux entreprises.",
        "Signatures",
    ]
    assert elements.appels == []


async def test_gen14_un_bloc_supprime_avant_un_tableau_laisse_un_paragraphe_vide(
    client, drive_simule
):
    structure = document(
        paragraphe("Intro"),
        paragraphe("{{#if livrables empty}}"),
        paragraphe("Aucun livrable."),
        paragraphe("{{/if}}"),
        tableau_docs([["Annexe"]]),
        paragraphe("Fin"),
    )

    _, compose = await _composer(
        client, drive_simule, structure, FauxElements({"livrables": _livrables(1)})
    )

    assert _textes_corps(compose) == ["Intro", "", "[tableau]", "Fin"]


async def test_gen14_un_bloc_dans_un_bloc_supprime_part_avec_lui(client, drive_simule):
    structure = document(
        paragraphe("{{#if type_client is Entreprise}}"),
        paragraphe("{{#if livrables count 1}}"),
        paragraphe("Un seul livrable."),
        paragraphe("{{/if}}"),
        paragraphe("{{/if}}"),
        paragraphe("Fin"),
    )

    _, compose = await _composer(
        client,
        drive_simule,
        structure,
        FauxElements({"livrables": _livrables(1)}),
        {"type_client": "Particulier"},
    )

    assert _textes_corps(compose) == ["Fin"]


async def test_gen04_une_condition_sur_une_donnee_absente_refuse(client, drive_simule):
    file_id = drive_simule.ajouter_fichier(
        "Copie", parents=("RACINE",), mime_type=MIME_DOCUMENT, structure=_pvf_conditionnel()
    )
    analyse = analyser_document(await _lire(client, file_id))

    with pytest.raises(DonneeConditionManquanteError):
        requetes_docs(analyse, FauxElements({"livrables": _livrables(1)}), {"type_client": ""})


async def test_gen10_deux_tableaux_et_un_bloc_se_composent_dans_un_seul_lot(client, drive_simule):
    """Les indices sont tous lus avant le lot : les opérations vont de la fin du document vers
    son début, et aucune ne décale ce qu'une suivante vise."""
    structure = document(
        tableau_docs([["Phase"], ["{{phase.titre}}"]], entete=1),
        paragraphe("{{#if livrables not empty}}"),
        paragraphe("Livrables :"),
        paragraphe("{{/if}}"),
        tableau_docs([["{{livrable.nom}}"]]),
        paragraphe("Fin"),
    )
    elements = FauxElements(
        {
            "phases": [{"titre": "Cadrage"}, {"titre": "Réalisation"}],
            "livrables": _livrables(3),
        }
    )
    avant = len([a for a in drive_simule.appels if a[0].startswith("batchUpdate")])

    _, compose = await _composer(client, drive_simule, structure, elements)

    premier, second = (t.tableau for t in compose.onglets[0].tableaux())
    assert premier is not None
    assert second is not None
    assert [c.texte for ligne in premier.lignes for c in ligne.cellules] == [
        "Phase\n",
        "Cadrage\n",
        "Réalisation\n",
    ]
    assert [ligne.entete for ligne in premier.lignes] == [True, False, False]
    assert [c.texte for ligne in second.lignes for c in ligne.cellules] == [
        "Livrable 1\n",
        "Livrable 2\n",
        "Livrable 3\n",
    ]
    # La fermeture précède le second tableau : son paragraphe reste, vide.
    assert _textes_corps(compose) == ["[tableau]", "Livrables :", "", "[tableau]", "Fin"]
    lots = [a for a in drive_simule.appels if a[0].startswith("batchUpdate")]
    assert len(lots) - avant == 1


# --- Bloc de la ligne modèle, décidé pour chaque élément (GEN-14, §15.28) -----------------


async def test_gen14_la_phrase_de_recette_suit_les_livrables_de_chaque_ligne(client, drive_simule):
    """Le tableau des phases d'une CE en Docs : la cellule « Recette » porte la phrase au
    singulier, au pluriel, ou rien — et la phase sans livrable ne refuse pas la génération,
    ses noms de livrables n'étant pas même lus."""
    structure = document(
        paragraphe("Phases"),
        tableau_docs(
            [
                ["Phase", "Recette"],
                [
                    "{{phase.titre}}",
                    "{{#if phase.livrables count 1}}Valide le livrable "
                    "{{phase.livrables_noms}}.{{/if}}{{#if phase.livrables count at least 2}}"
                    "Valide les livrables {{phase.livrables_noms}}.{{/if}}",
                ],
            ],
            entete=1,
        ),
        paragraphe("Fin {{numero}}"),
    )
    elements = FauxElements(
        {
            "phases": [
                {"titre": "Cadrage"},
                {"titre": "Spécification", "livrables": "Cahier", "livrables_noms": '"Cahier"'},
                {
                    "titre": "Réalisation",
                    "livrables": "Code\nGuide",
                    "livrables_noms": '"Code" et "Guide"',
                },
            ]
        }
    )

    _, compose = await _composer(client, drive_simule, structure, elements)

    assert _lignes(compose) == [
        ["Phase", "Recette"],
        ["Cadrage", ""],
        ["Spécification", 'Valide le livrable "Cahier".'],
        ["Réalisation", 'Valide les livrables "Code" et "Guide".'],
    ]
    assert ("phases", 0, "livrables_noms") not in elements.appels


async def test_gen14_une_condition_globale_dans_la_ligne_modele_vaut_pour_chaque_ligne(
    client, drive_simule
):
    structure = document(
        tableau_docs(
            [
                ["Livrable"],
                ["{{livrable.nom}}{{#if type_client is Entreprise}} (HT){{/if}}"],
            ]
        ),
        paragraphe("Fin"),
    )
    elements = FauxElements({"livrables": _livrables(2)})

    _, compose = await _composer(
        client, drive_simule, structure, elements, {"type_client": "Particulier"}
    )

    assert _lignes(compose) == [["Livrable"], ["Livrable 1"], ["Livrable 2"]]


# --- Ligne de tableau conditionnelle (GEN-14, 2026-10-20) ---------------------------------


def _coordonnees() -> dict:
    return document(
        paragraphe("{{#if livrables not empty}}"),
        paragraphe("Coordonnées :"),
        tableau_docs(
            [
                ["Nom", "{{raison}}"],
                ["{{#if type_client is Entreprise}}SIRET", "{{siret}}"],
                ["{{#if type_client is Particulier}}Né le", "{{naissance}}"],
                ["{{#if livrables count 1}}Livrable", "{{nom_livrable}}"],
            ]
        ),
        paragraphe("{{/if}}"),
        paragraphe("Fin"),
    )


@pytest.mark.parametrize(
    ("type_client", "attendu"),
    [
        ("Entreprise", [["Nom", "{{raison}}"], ["SIRET", "{{siret}}"]]),
        ("Particulier", [["Nom", "{{raison}}"], ["Né le", "{{naissance}}"]]),
    ],
)
async def test_gen14_une_ligne_fausse_part_une_ligne_vraie_perd_sa_marque(
    client, drive_simule, type_client: str, attendu: list[list[str]]
):
    elements = FauxElements({"livrables": _livrables(2)})

    _, compose = await _composer(
        client, drive_simule, _coordonnees(), elements, {"type_client": type_client}
    )

    # Deux livrables : la ligne « un seul livrable » part aussi ; les balises ordinaires restent
    # pour le remplacement qui suit.
    assert _lignes(compose) == attendu
    assert _textes_corps(compose) == ["Coordonnées :", "[tableau]", "Fin"]


async def test_gen14_une_ligne_retiree_fait_relire_la_copie(client, drive_simule):
    file_id = drive_simule.ajouter_fichier(
        "Copie", parents=("RACINE",), mime_type=MIME_DOCUMENT, structure=_coordonnees()
    )
    analyse = analyser_document(await _lire(client, file_id))
    elements = FauxElements({"livrables": _livrables(1)})

    retiree = requetes_docs(analyse, elements, {"type_client": "Particulier"})
    with pytest.raises(DonneeConditionManquanteError):
        requetes_docs(analyse, elements, {})

    assert retiree.retraits is True
    assert sum("deleteTableRow" in requete for requete in retiree.requetes) == 1


async def test_gen14_les_lignes_d_un_bloc_retire_partent_avec_lui(client, drive_simule):
    _, compose = await _composer(
        client,
        drive_simule,
        _coordonnees(),
        FauxElements({"livrables": []}),
        {"type_client": "Entreprise"},
    )

    assert _textes_corps(compose) == ["Fin"]
