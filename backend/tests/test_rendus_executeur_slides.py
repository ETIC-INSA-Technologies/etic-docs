"""Exécuteur des rendus Slides : le lot qui compose une présentation — GEN-10, GEN-12, GEN-14.

Chaque test part d'une présentation fabriquée (`tests/faux_docs_slides_structure.py`), l'analyse
comme la génération le fait sur sa copie (`analyser_presentation`), applique le lot rendu par
`requetes_slides` au modèle en mémoire — qui simule les requêtes comme les vraies API —, et
relit le résultat : ce que le lecteur du document verra, pas la forme des requêtes. La grille,
l'échéancier et la pagination (GEN-11, GEN-13, GEN-15) sont dans
`test_rendus_grille_echeancier_sommaire.py`.
"""

from __future__ import annotations

import copy
import itertools
from typing import Any

import pytest

from app.integrations.docs_slides_structure import (
    Diapositive,
    ElementPage,
    StructurePresentation,
    lire_presentation,
)
from app.services.rendus.commun import en_emu, en_points
from app.services.rendus.diapositive import TAILLE_MINIMALE_LISIBLE
from app.services.rendus.elements import ElementManquantError
from app.services.rendus.executeur_slides import (
    CODE_TEXTE_DEBORDE,
    CompositionSlides,
    requetes_slides,
)
from app.services.rendus.marqueurs import CodeConstat, analyser_presentation
from app.services.rendus.tableau import hauteur_texte_cellule
from tests.faux_docs_slides_structure import (
    appliquer_requetes,
    diapositive,
    forme,
    groupe,
    presentation,
    tableau,
)
from tests.faux_elements import FauxElements
from tests.reglages_generation import parametres_echeancier

#: Hauteur d'une ligne de tableau du template, en EMU (23,6 pt).
H = 300_000


def _phases(nombre: int, **champs: str) -> list[dict[str, str]]:
    return [
        {
            "numero": str(rang),
            "titre": f"Phase {rang}",
            "nb_jeh": str(rang),
            "prix_phase": f"{rang} 000 €",
            "description": f"Description de la phase {rang}.",
            **champs,
        }
        for rang in range(1, nombre + 1)
    ]


def _composer(
    brute: dict[str, Any],
    listes: dict[str, list[dict[str, str]]],
    donnees: dict[str, str | None] | None = None,
) -> tuple[CompositionSlides, StructurePresentation, list[dict[str, Any]]]:
    """Analyse, lot, application : la présentation composée, relue comme la génération la lit."""
    analyse = analyser_presentation(lire_presentation(brute))
    assert analyse.constats == ()
    composition = requetes_slides(
        analyse, FauxElements(listes), donnees or {}, parametres_echeancier()
    )
    travail = copy.deepcopy(brute)
    compteur = itertools.count()
    reponses = appliquer_requetes(
        travail,
        [dict(requete) for requete in composition.requetes],
        document=False,
        insaisissables=set(),
        nouvel_identifiant=lambda: f"auto_{next(compteur):04d}",
    )
    return composition, lire_presentation(travail), reponses


def _texte(element: ElementPage) -> str:
    assert element.texte is not None
    return element.texte.texte.removesuffix("\n")


def _forme(diapo: Diapositive, prefixe: str) -> ElementPage:
    """La forme d'une diapositive dont l'identifiant d'origine commence par `prefixe`, ou, sur
    une copie, celle qui occupe la même place (même ordre de dessin)."""
    return next(e for e in diapo.elements if e.texte is not None and _texte(e).startswith(prefixe))


def _tableau(diapo: Diapositive) -> ElementPage:
    return next(e for e in diapo.elements if e.tableau is not None)


def _lignes(element: ElementPage) -> list[list[str]]:
    assert element.tableau is not None
    return [
        [cellule.texte.texte.removesuffix("\n") for cellule in ligne.cellules]
        for ligne in element.tableau.lignes
    ]


# --- Tableau à lignes répétées (GEN-10) ----------------------------------------------------


def _budget(*, notes: str = "") -> dict[str, Any]:
    """La diapositive « Budget » d'une PC : un en-tête, une ligne modèle, un total, et une zone
    qui tient l'en-tête, dix lignes et le total."""
    table = tableau(
        "budget_tableau",
        [
            ["Phase", "JEH", "Prix"],
            ["{{phase.titre}}", "{{phase.nb_jeh}}", "{{phase.prix_phase}}"],
            ["Total", "", "{{total_ht}}"],
        ],
        hauteur_ligne=H,
        taille_pt=12,
    )
    table["transform"]["translateY"] = 1_000_000
    return diapositive(
        "budget",
        forme("budget_titre", "Budget"),
        forme("budget_zone", titre="zone", y=1_000_000, hauteur=12 * H),
        table,
        notes=notes,
    )


def _hauteur(element: ElementPage) -> float:
    assert element.tableau is not None
    return sum(ligne.hauteur_emu for ligne in element.tableau.lignes)


@pytest.mark.parametrize(
    ("nombre", "par_diapositive"),
    [(2, [2]), (6, [6]), (15, [8, 7])],
    ids=["2_phases", "6_phases", "15_phases"],
)
def test_gen10_le_budget_remplit_sa_zone_et_pagine_au_dela(nombre, par_diapositive):
    """CA de GEN-10 : à 2, 6 et 15 phases, le tableau tient dans sa zone ; à 15, une diapositive
    de suite reprend l'en-tête, la pagination est équilibrée (8 puis 7, §15.20) et le total ne
    figure que sur la dernière."""
    brute = presentation(_budget(), diapositive("fin", forme("fin_titre", "Merci")))

    _, composee, _ = _composer(brute, {"phases": _phases(nombre)})

    budget = composee.diapositives[: len(par_diapositive)]
    assert next(d.object_id for d in composee.diapositives) == "budget"
    assert composee.diapositives[-1].object_id == "fin"
    assert len(composee.diapositives) == len(par_diapositive) + 1
    premier = 1
    for rang, (diapo, effectif) in enumerate(zip(budget, par_diapositive, strict=True)):
        lignes = _lignes(_tableau(diapo))
        derniere = rang == len(par_diapositive) - 1
        attendu = [
            ["Phase", "JEH", "Prix"],
            *([f"Phase {n}", str(n), f"{n} 000 €"] for n in range(premier, premier + effectif)),
            *([["Total", "", "{{total_ht}}"]] if derniere else []),
        ]
        assert lignes == attendu
        premier += effectif
        # La zone est retirée, et le tableau n'en sort pas.
        assert all(e.titre != "zone" for e in diapo.elements)
        assert _hauteur(_tableau(diapo)) <= 12 * H + len(lignes)
        assert _texte(_forme(diapo, "Budget")) == "Budget"


def test_gen10_peu_de_lignes_s_etirent_dans_la_limite():
    """Deux phases dans une zone de dix lignes : étirées, mais au plus au double de la ligne
    modèle ; six phases : étirées juste assez pour remplir la zone."""
    _, deux, _ = _composer(presentation(_budget()), {"phases": _phases(2)})
    _, six, _ = _composer(presentation(_budget()), {"phases": _phases(6)})

    lignes_deux = _tableau(deux.diapositives[0]).tableau.lignes  # type: ignore[union-attr]
    assert [ligne.hauteur_emu for ligne in lignes_deux] == [H, 2 * H, 2 * H, H]
    lignes_six = _tableau(six.diapositives[0]).tableau.lignes  # type: ignore[union-attr]
    attendue = en_emu(en_points(10 * H) / 6)
    assert [ligne.hauteur_emu for ligne in lignes_six[1:-1]] == [attendue] * 6


def test_gen10_les_cellules_produites_gardent_la_taille_du_modele():
    _, composee, _ = _composer(presentation(_budget()), {"phases": _phases(1)})

    ligne = _tableau(composee.diapositives[0]).tableau.lignes[1]  # type: ignore[union-attr]
    assert [c.texte.fragments[0].taille_police_pt for c in ligne.cellules] == [12, 12, 12]


def test_gen04_une_liste_vide_hors_condition_refuse():
    analyse = analyser_presentation(lire_presentation(presentation(_budget())))

    with pytest.raises(ElementManquantError):
        requetes_slides(analyse, FauxElements({"phases": []}), {}, parametres_echeancier())


def test_gen10_vingt_cinq_lignes_s_inserent_par_paquets_de_vingt():
    """`insertTableRows` insère vingt lignes au plus : une zone assez grande pour 25 phases en
    demande deux."""
    table = tableau("t_long", [["Phase"], ["{{phase.titre}}"]], hauteur_ligne=H // 10, taille_pt=10)
    brute = presentation(
        diapositive("longue", forme("z", titre="zone", hauteur=40 * H), table),
    )

    composition, composee, _ = _composer(brute, {"phases": _phases(25)})

    insertions = [
        r["insertTableRows"]["number"] for r in composition.requetes if "insertTableRows" in r
    ]
    assert insertions == [20, 5]
    assert [ligne[0] for ligne in _lignes(_tableau(composee.diapositives[0]))][1:] == [
        f"Phase {n}" for n in range(1, 26)
    ]


#: Ligne de 26,25 pt et zone de 225 pt, en EMU : le budget d'une CE.
LIGNE_CE = en_emu(26.25)
ZONE_CE = en_emu(225)


def test_gen10_six_phases_et_quatre_lignes_fixes_tiennent_tassees_sur_une_diapositive():
    """Budget d'une CE : au modèle, la zone ne tient que trois phases avec l'en-tête et les
    quatre lignes fixes. Texte à 10 pt sur une ligne : les lignes se tassent, et les six phases
    tiennent sur une diapositive, lignes fixes comprises, sans sortir de la zone."""
    table = tableau(
        "budget_tableau",
        [
            ["Phase", "JEH", "Prix"],
            ["{{phase.titre}}", "{{phase.nb_jeh}}", "{{phase.prix_phase}}"],
            ["Sous-total", "", "{{total_ht}}"],
            ["Frais de dossier", "", "100 €"],
            ["TVA", "", "{{tva}}"],
            ["Total", "", "{{total_ttc}}"],
        ],
        hauteur_ligne=LIGNE_CE,
        taille_pt=10,
    )
    brute = presentation(
        diapositive("budget", forme("budget_zone", titre="zone", hauteur=ZONE_CE), table)
    )

    composition, composee, _ = _composer(brute, {"phases": _phases(6)}, {"total_ht": "6 000 €"})

    (diapo,) = composee.diapositives
    lignes = _tableau(diapo).tableau.lignes  # type: ignore[union-attr]
    assert len(lignes) == 1 + 6 + 4
    assert _hauteur(_tableau(diapo)) <= ZONE_CE + len(lignes)
    # Lignes d'éléments et lignes fixes tassées ; l'en-tête garde sa hauteur.
    assert lignes[0].hauteur_emu == LIGNE_CE
    assert all(ligne.hauteur_emu < LIGNE_CE for ligne in lignes[1:])
    assert composition.avertissements == ()


def test_gen10_des_lignes_a_texte_long_paginent_sans_deborder():
    """Éléments à fournir : une phrase longue par ligne passe sur plusieurs lignes de texte. La
    hauteur de chaque ligne compte son texte : le tableau pagine sans sortir de sa zone, et
    chaque ligne est assez haute pour son texte."""
    table = tableau(
        "clients_tableau",
        [["Élément", "Utilisation"], ["{{element_client.nom}}", "{{element_client.utilisation}}"]],
        hauteur_ligne=LIGNE_CE,
        largeur_colonne=en_emu(220),
        taille_pt=10,
    )
    brute = presentation(
        diapositive("clients", forme("clients_zone", titre="zone", hauteur=ZONE_CE), table)
    )
    phrase = (
        "Le client fournit l'ensemble des documents techniques existants, les accès aux "
        "environnements de test et la charte graphique à jour avant le début de la phase."
    )
    elements = [{"nom": f"Élément {n}", "utilisation": phrase} for n in range(1, 7)]

    composition, composee, _ = _composer(brute, {"elements_client": elements})

    besoin = hauteur_texte_cellule(phrase, 220, 10)
    assert besoin > 26.25  # la phrase passe sur plusieurs lignes de texte
    pages = composee.diapositives
    assert len(pages) > 1
    effectifs = [len(_lignes(_tableau(p))) - 1 for p in pages]
    assert sum(effectifs) == 6
    assert max(effectifs) - min(effectifs) <= 1
    for page in pages:
        lignes = _tableau(page).tableau.lignes  # type: ignore[union-attr]
        assert _hauteur(_tableau(page)) <= ZONE_CE + len(lignes)
        assert all(ligne.hauteur_emu >= en_emu(besoin) - 1 for ligne in lignes[1:])
    assert composition.avertissements == ()


# --- Diapositive répétée (GEN-12) ----------------------------------------------------------


def _phase_repetee() -> dict[str, Any]:
    """Une diapositive par phase : un titre en 24 pt, une description en 14 pt dans un cadre de
    3 000 000 × 1 000 000 EMU (environ 222 × 64 pt de texte, marges retirées)."""
    return diapositive(
        "phase",
        forme(
            "phase_titre", "Phase {{phase.numero}} — {{phase.titre}}", taille_pt=24, hauteur=600_000
        ),
        forme("phase_description", "{{phase.description}}", taille_pt=14, y=700_000),
        notes="Insister sur le livrable.\n{{#repeat phases}}",
    )


def _presentation_phases() -> dict[str, Any]:
    return presentation(
        diapositive("garde", forme("garde_titre", "Proposition {{numero}}")),
        _phase_repetee(),
        diapositive("fin", forme("fin_titre", "Merci")),
    )


def test_gen12_cinq_phases_donnent_cinq_diapositives_dans_l_ordre():
    composition, composee, _ = _composer(_presentation_phases(), {"phases": _phases(5)})

    ids = [d.object_id for d in composee.diapositives]
    assert ids[0] == "garde"
    assert ids[1] == "phase"
    assert ids[-1] == "fin"
    assert len(ids) == 7
    titres = [_texte(_forme(d, "Phase")) for d in composee.diapositives[1:6]]
    assert titres == [f"Phase {n} — Phase {n}" for n in range(1, 6)]
    descriptions = [_texte(d.elements[1]) for d in composee.diapositives[1:6]]
    assert descriptions == [f"Description de la phase {n}." for n in range(1, 6)]
    # La balise ordinaire reste au remplacement qui suit ; la directive quitte les notes, la
    # note de l'orateur reste, sur chaque copie.
    assert _texte(_forme(composee.diapositives[0], "Proposition")) == "Proposition {{numero}}"
    assert {d.notes for d in composee.diapositives[1:6]} == {"Insister sur le livrable.\n"}
    assert composition.avertissements == ()
    # Une description courte garde la taille du modèle : aucune requête de taille.
    assert not any("updateTextStyle" in r for r in composition.requetes)


def test_gen12_une_description_longue_est_reduite_dans_la_plage():
    longue = "Une description plus longue que le cadre ne le permet à sa taille. " * 2
    phases = _phases(2)
    phases[1]["description"] = longue.strip()

    composition, composee, _ = _composer(_presentation_phases(), {"phases": phases})

    courte, reduite = (d.elements[1] for d in composee.diapositives[1:3])
    assert courte.texte.fragments[0].taille_police_pt == 14  # type: ignore[union-attr]
    taille = reduite.texte.fragments[0].taille_police_pt  # type: ignore[union-attr]
    assert taille is not None
    assert TAILLE_MINIMALE_LISIBLE <= taille < 14
    assert _texte(reduite) == longue.strip()
    assert composition.avertissements == ()


def test_gen12_une_description_qui_ne_tient_pas_est_signalee_pas_tronquee():
    trop = "Cette description ne tiendra dans aucune taille lisible du cadre. " * 8
    phases = _phases(3)
    phases[2]["description"] = trop.strip()

    composition, composee, _ = _composer(_presentation_phases(), {"phases": phases})

    diapo = composee.diapositives[3]
    assert _texte(diapo.elements[1]) == trop.strip()
    assert diapo.elements[1].texte.fragments[0].taille_police_pt == TAILLE_MINIMALE_LISIBLE  # type: ignore[union-attr]
    (avertissement,) = composition.avertissements
    assert avertissement.code == CODE_TEXTE_DEBORDE
    # La garde est la 1re diapositive : la phase 3 est la 4e.
    assert avertissement.message.startswith("Diapositive 4 (phase 3)")


def test_gen12_un_cadre_a_tailles_melees_garde_sa_hierarchie():
    """Un titre en 24 pt et son texte en 14 pt dans une même forme : réduits au prorata."""
    cadre = forme("bloc", "x", y=0)
    cadre["shape"]["text"]["textElements"] = [
        {
            "textRun": {
                "content": "{{phase.titre}}\n",
                "style": {"fontSize": {"magnitude": 24, "unit": "PT"}},
            }
        },
        {
            "textRun": {
                "content": "{{phase.description}}\n",
                "style": {"fontSize": {"magnitude": 14, "unit": "PT"}},
            }
        },
    ]
    brute = presentation(diapositive("p", cadre, notes="{{#repeat phases}}"))
    phases = _phases(1, description="Une description assez longue pour devoir réduire. " * 3)

    _, composee, _ = _composer(brute, {"phases": phases})

    fragments = composee.diapositives[0].elements[0].texte.fragments  # type: ignore[union-attr]
    titre, texte = fragments[0].taille_police_pt, fragments[-1].taille_police_pt
    assert titre is not None
    assert texte is not None
    assert texte < 14
    assert titre < 24
    assert titre > texte
    assert "".join(f.contenu for f in fragments).startswith("Phase 1\n")


# --- Conditions (GEN-14) -------------------------------------------------------------------


def _livrables_clients() -> dict[str, Any]:
    table = tableau("clients_tableau", [["Élément"], ["{{element_client.nom}}"]], hauteur_ligne=H)
    return diapositive(
        "clients",
        forme("clients_titre", "Livrables clients"),
        forme("clients_zone", titre="zone", hauteur=10 * H),
        table,
        notes="{{#if elements_client not empty}}",
    )


def test_gen14_sans_element_client_la_diapositive_livrables_clients_disparait():
    brute = presentation(diapositive("garde", forme("g", "Proposition")), _livrables_clients())

    composition, composee, _ = _composer(brute, {"elements_client": []})

    assert [d.object_id for d in composee.diapositives] == ["garde"]
    assert composition.retraits is True


def test_gen14_avec_elements_client_la_diapositive_reste_sans_sa_directive():
    brute = presentation(_livrables_clients())

    composition, composee, _ = _composer(brute, {"elements_client": [{"nom": "Logo"}]})

    (diapo,) = composee.diapositives
    assert _lignes(_tableau(diapo)) == [["Élément"], ["Logo"]]
    assert diapo.notes == "\n"
    assert composition.retraits is False


def test_gen14_un_groupe_conditionnel_faux_est_supprime_vrai_il_reste():
    encart = {
        **groupe("encart", forme("encart_texte", "Un seul livrable : {{nom_livrable}}")),
        "title": "{{#if livrables count 1}}",
    }
    brute = presentation(diapositive("recap", forme("r", "Récapitulatif"), encart))

    _, un, _ = _composer(brute, {"livrables": [{"nom": "A"}]})
    _, deux, _ = _composer(brute, {"livrables": [{"nom": "A"}, {"nom": "B"}]})

    assert [e.object_id for e in un.diapositives[0].elements] == ["r", "encart"]
    assert [e.object_id for e in deux.diapositives[0].elements] == ["r"]


def _coordonnees(*, notes: str = "") -> dict[str, Any]:
    return presentation(
        diapositive(
            "coordonnees",
            forme("titre", "Coordonnées"),
            tableau(
                "coord",
                [
                    ["Nom", "{{raison}}"],
                    ["{{#if type_client is Entreprise}}SIRET", "{{siret}}"],
                    ["{{#if type_client is Particulier}}Né le", "{{naissance}}"],
                    ["{{#if livrables count 1}}Livrable", "{{nom_livrable}}"],
                ],
            ),
            notes=notes,
        )
    )


@pytest.mark.parametrize(
    ("type_client", "attendu"),
    [
        ("Entreprise", [["Nom", "{{raison}}"], ["SIRET", "{{siret}}"]]),
        ("Particulier", [["Nom", "{{raison}}"], ["Né le", "{{naissance}}"]]),
    ],
)
def test_gen14_une_ligne_fausse_part_une_ligne_vraie_perd_sa_marque(
    type_client: str, attendu: list[list[str]]
):
    composition, composee, _ = _composer(
        _coordonnees(), {"livrables": [{"nom": "A"}, {"nom": "B"}]}, {"type_client": type_client}
    )

    assert _lignes(_tableau(composee.diapositives[0])) == attendu
    assert composition.retraits is True


def test_gen14_les_lignes_d_un_tableau_parti_avec_son_groupe_ne_se_touchent_plus():
    """Le tableau des coordonnées d'une entreprise, dans un groupe retiré pour un particulier :
    ses lignes conditionnelles partent avec lui, sans requête sur un objet supprimé, et la
    donnée de leur condition (la forme juridique) n'est pas lue (GEN-14, §15.24)."""
    societe = groupe(
        "societe",
        tableau("coord", [["Raison", "{{raison}}"], ["{{#if forme is SAS}}Capital", "x"]]),
        titre="{{#if type_client is Entreprise}}",
    )
    brute = presentation(diapositive("client", forme("t", "Client"), societe))

    composition, composee, _ = _composer(brute, {}, {"type_client": "Particulier"})

    assert [e.object_id for e in composee.diapositives[0].elements] == ["t"]
    assert all("coord" not in str(requete) for requete in composition.requetes)


def test_gen14_les_lignes_partent_avec_leur_diapositive():
    _, composee, _ = _composer(
        _coordonnees(notes="{{#if type_client is Particulier}}"),
        {"livrables": [{"nom": "A"}]},
        {"type_client": "Entreprise"},
    )

    assert composee.diapositives == ()


def test_gen14_une_ligne_conditionnelle_se_pose_sur_le_modele_d_une_diapositive_repetee():
    """Les lignes se règlent sur le modèle, avant ses copies, qui en héritent."""
    brute = presentation(
        diapositive(
            "phase",
            forme("t", "{{phase.titre}}"),
            tableau(
                "infos",
                [
                    ["Phase", "{{phase.numero}}"],
                    ["{{#if type_client is Entreprise}}SIRET", "{{siret}}"],
                ],
            ),
            notes="{{#repeat phases}}",
        )
    )

    _, composee, _ = _composer(brute, {"phases": _phases(2)}, {"type_client": "Particulier"})

    assert [_lignes(_tableau(diapo)) for diapo in composee.diapositives] == [
        [["Phase", "1"]],
        [["Phase", "2"]],
    ]


def test_gen14_une_condition_fausse_sur_une_diapositive_repetee_la_retire_entiere():
    repetee = _phase_repetee()
    repetee["slideProperties"]["notesPage"]["pageElements"][0]["shape"]["text"]["textElements"][0][
        "textRun"
    ]["content"] = "{{#repeat phases}}\n{{#if phases count at least 3}}\n"
    brute = presentation(diapositive("garde", forme("g", "x")), repetee)

    _, composee, _ = _composer(brute, {"phases": _phases(2)})

    assert [d.object_id for d in composee.diapositives] == ["garde"]


# --- Conditions par élément (GEN-14, §15.28) -----------------------------------------------

#: La phrase de recette des documents d'ETIC (BC 3985, CE 3645), raccourcie : au singulier pour
#: une phase à un livrable, au pluriel à partir de deux, absente d'une phase sans livrable.
RECETTE_UN = (
    "{{#if phase.livrables count 1}}À l'issue de la phase {{phase.numero}}, une recette "
    "validera le livrable {{phase.livrables_noms}}, nommé par la suite "
    "{{phase.livrables_reperes}}.{{/if}}"
)
RECETTE_PLUSIEURS = (
    "{{#if phase.livrables count at least 2}}À l'issue de la phase {{phase.numero}}, une "
    "recette validera les livrables {{phase.livrables_noms}}, nommés par la suite "
    "{{phase.livrables_reperes}} respectivement.{{/if}}"
)


def _phases_et_livrables() -> list[dict[str, str]]:
    """Trois phases : sans livrable — ses noms et repères manquent, comme en vrai —, avec un
    livrable, avec deux."""
    phases = _phases(3)
    phases[1].update(livrables="Cahier (PDF)", livrables_noms='"Cahier"', livrables_reperes='"L1"')
    phases[2].update(
        livrables="Code\nGuide",
        livrables_noms='"Code" et "Guide"',
        livrables_reperes='"L2" et "L3"',
    )
    return phases


def test_gen14_la_phrase_de_recette_suit_les_livrables_de_chaque_phase():
    """Une diapositive répétée sur trois phases : aucune phrase, le singulier, le pluriel. La
    phase sans livrable ne refuse rien : ses balises de recette ne sont pas même lues."""
    brute = presentation(
        diapositive(
            "phase",
            forme("titre", "Phase {{phase.numero}}"),
            forme(
                "texte",
                f"{{{{phase.description}}}}\n{RECETTE_UN}{RECETTE_PLUSIEURS}",
                taille_pt=14,
                y=700_000,
                hauteur=2_000_000,
            ),
            notes="{{#repeat phases}}",
        )
    )
    elements = FauxElements({"phases": _phases_et_livrables()})
    analyse = analyser_presentation(lire_presentation(brute))
    assert analyse.constats == ()
    composition = requetes_slides(analyse, elements, {}, parametres_echeancier())
    travail = copy.deepcopy(brute)
    appliquer_requetes(
        travail,
        [dict(requete) for requete in composition.requetes],
        document=False,
        insaisissables=set(),
        nouvel_identifiant=lambda: "auto",
    )
    composee = lire_presentation(travail)

    assert [_texte(d.elements[1]) for d in composee.diapositives] == [
        "Description de la phase 1.",
        "Description de la phase 2.\nÀ l'issue de la phase 2, une recette validera le livrable "
        '"Cahier", nommé par la suite "L1".',
        "Description de la phase 3.\nÀ l'issue de la phase 3, une recette validera les "
        'livrables "Code" et "Guide", nommés par la suite "L2" et "L3" respectivement.',
    ]
    assert ("phases", 0, "livrables_noms") not in elements.appels
    assert composition.retraits is True


def test_gen14_une_phrase_seule_dans_sa_forme_la_vide_sans_la_refuser():
    """Le bloc occupe toute la forme : retiré, il ne laisse que le retour à la ligne final."""
    brute = presentation(
        diapositive(
            "phase",
            forme("titre", "{{phase.titre}}"),
            forme("recette", RECETTE_UN, y=700_000),
            notes="{{#repeat phases}}",
        )
    )

    _, composee, _ = _composer(brute, {"phases": _phases_et_livrables()[:2]})

    assert [_texte(d.elements[1]) for d in composee.diapositives] == [
        "",
        'À l\'issue de la phase 2, une recette validera le livrable "Cahier", nommé par la '
        'suite "L1".',
    ]


def test_gen14_un_cadre_a_tailles_melees_se_reduit_sur_le_texte_de_sa_copie():
    """Le bloc retiré n'occupe plus de place : la taille se choisit et se pose sur le texte que
    la copie garde, fragment par fragment."""
    cadre = forme("bloc", "x", y=0, hauteur=2_000_000)
    cadre["shape"]["text"]["textElements"] = [
        {
            "textRun": {
                "content": "{{phase.titre}}\n",
                "style": {"fontSize": {"magnitude": 24, "unit": "PT"}},
            }
        },
        {
            "textRun": {
                "content": f"{{{{phase.description}}}}\n{RECETTE_UN}\n",
                "style": {"fontSize": {"magnitude": 14, "unit": "PT"}},
            }
        },
    ]
    brute = presentation(diapositive("p", cadre, notes="{{#repeat phases}}"))
    phases = _phases_et_livrables()[:2]
    for phase in phases:
        phase["description"] = "Une description assez longue pour devoir réduire. " * 3

    _, composee, _ = _composer(brute, {"phases": phases})

    tailles = []
    for diapo, avec_recette in zip(composee.diapositives, (False, True), strict=True):
        fragments = diapo.elements[0].texte.fragments  # type: ignore[union-attr]
        texte = "".join(f.contenu for f in fragments)
        assert ("À l'issue" in texte) is avec_recette
        assert "{{" not in texte
        titre = fragments[0]
        corps = next(f for f in fragments if f.contenu.startswith("Une description"))
        tailles.append(corps.taille_police_pt)
        assert titre.contenu.startswith("Phase ")
        assert titre.taille_police_pt is not None
        assert corps.taille_police_pt is not None
        assert titre.taille_police_pt > corps.taille_police_pt
    # La copie sans recette garde plus de place : son texte est au moins aussi grand.
    assert tailles[0] >= tailles[1]
    assert tailles[1] < 14


def test_gen14_un_groupe_conditionnel_se_decide_copie_par_copie():
    encart = groupe(
        "encart",
        forme("encart_titre", "Recette"),
        forme("encart_texte", "{{phase.livrables_reperes}}", y=500_000),
        titre="{{#if phase.livrables not empty}}",
    )
    brute = presentation(
        diapositive("phase", forme("titre", "{{phase.titre}}"), encart, notes="{{#repeat phases}}")
    )

    _, composee, _ = _composer(brute, {"phases": _phases_et_livrables()})

    assert [len(d.elements) for d in composee.diapositives] == [1, 2, 2]
    reperes = [_texte(d.elements[1].enfants[1]) for d in composee.diapositives[1:]]
    assert reperes == ['"L1"', '"L2" et "L3"']


def test_gen14_la_puce_limites_part_d_un_livrable_qui_n_en_a_pas():
    """Une diapositive par livrable : la puce « Limites » n'apparaît que sur celui qui en a, et
    celui qui n'en a pas ne refuse rien — ses limites ne sont pas même lues."""
    brute = presentation(
        diapositive(
            "livrable",
            forme(
                "texte",
                "{{livrable.nom}}\n{{#if livrable.limites not empty}}Limites :\n"
                "{{livrable.limites}}{{/if}}",
                hauteur=2_000_000,
            ),
            notes="{{#repeat livrables}}",
        )
    )
    elements = FauxElements(
        {
            "livrables": [
                {"nom": "Site", "limites": "Hébergement\nMaintenance"},
                {"nom": "Guide"},
            ]
        }
    )
    analyse = analyser_presentation(lire_presentation(brute))
    assert analyse.constats == ()
    composition = requetes_slides(analyse, elements, {}, parametres_echeancier())
    travail = copy.deepcopy(brute)
    appliquer_requetes(
        travail,
        [dict(requete) for requete in composition.requetes],
        document=False,
        insaisissables=set(),
        nouvel_identifiant=lambda: "auto",
    )

    assert [_texte(d.elements[0]) for d in lire_presentation(travail).diapositives] == [
        "Site\nLimites :\nHébergement\nMaintenance",
        "Guide",
    ]
    assert ("livrables", 1, "limites") not in elements.appels


def test_gen14_une_ligne_conditionnelle_se_decide_copie_par_copie():
    """Sur une diapositive répétée, une ligne qui interroge l'élément est réglée sur chaque
    copie, à côté d'une ligne réglée pour tout le document."""
    brute = presentation(
        diapositive(
            "phase",
            forme("t", "{{phase.titre}}"),
            tableau(
                "infos",
                [
                    ["Phase", "{{phase.numero}}"],
                    ["{{#if phase.livrables not empty}}Livrables", "{{phase.livrables}}"],
                    ["{{#if type_client is Entreprise}}SIRET", "{{siret}}"],
                ],
            ),
            notes="{{#repeat phases}}",
        )
    )

    _, composee, _ = _composer(
        brute, {"phases": _phases_et_livrables()}, {"type_client": "Particulier"}
    )

    assert [_lignes(_tableau(diapo)) for diapo in composee.diapositives] == [
        [["Phase", "1"]],
        [["Phase", "2"], ["Livrables", "Cahier (PDF)"]],
        [["Phase", "3"], ["Livrables", "Code\nGuide"]],
    ]


def test_gen14_un_bloc_de_la_ligne_modele_se_decide_ligne_par_ligne():
    table = tableau(
        "budget_tableau",
        [
            ["Phase", "Livrables"],
            [
                "{{phase.titre}}",
                "{{#if phase.livrables empty}}—{{/if}}{{#if phase.livrables not empty}}"
                "{{phase.livrables_reperes}}{{/if}}",
            ],
        ],
        hauteur_ligne=H,
    )
    table["transform"]["translateY"] = 1_000_000
    brute = presentation(
        diapositive("budget", forme("z", titre="zone", y=1_000_000, hauteur=12 * H), table)
    )

    composition, composee, _ = _composer(brute, {"phases": _phases_et_livrables()})

    assert _lignes(_tableau(composee.diapositives[0])) == [
        ["Phase", "Livrables"],
        ["Phase 1", "—"],
        ["Phase 2", '"L1"'],
        ["Phase 3", '"L2" et "L3"'],
    ]
    assert composition.retraits is True


# --- Analyse : ce que la composition exige du template -------------------------------------


def _codes(brute: dict[str, Any]) -> list[CodeConstat]:
    analyse = analyser_presentation(lire_presentation(brute))
    return [constat.code for constat in analyse.constats]


def test_gen09_une_zone_trop_petite_est_signalee():
    table = tableau("t", [["Phase"], ["{{phase.titre}}"], ["Total"]], hauteur_ligne=H)
    brute = presentation(diapositive("d", forme("z", titre="zone", hauteur=2 * H), table))

    assert _codes(brute) == [CodeConstat.ZONE_TROP_PETITE]


def test_gen09_un_tableau_a_lignes_repetees_sur_une_diapositive_repetee_est_refuse():
    table = tableau("t", [["Livrable"], ["{{livrable.nom}}"]], hauteur_ligne=H)
    brute = presentation(
        diapositive(
            "d",
            forme("titre", "{{phase.titre}}"),
            forme("z", titre="zone", hauteur=10 * H),
            table,
            notes="{{#repeat phases}}",
        )
    )

    assert _codes(brute) == [CodeConstat.DIRECTIVE_MAL_PLACEE]


def test_gen09_un_champ_inconnu_d_une_diapositive_repetee_est_nomme():
    brute = presentation(
        diapositive("d", forme("t", "{{phase.couleur}}"), notes="{{#repeat phases}}")
    )

    assert _codes(brute) == [CodeConstat.CHAMP_INCONNU]


def test_gen09_les_balises_d_element_composees_sortent_des_balises_ordinaires():
    brute = presentation(
        diapositive("resume", forme("r", "{{numero}} — {{phase.titre}}")),
        _phase_repetee(),
        _budget(),
    )

    analyse = analyser_presentation(lire_presentation(brute))

    # `phase.titre` figure aussi hors de tout modèle (le résumé) : elle y reste ordinaire.
    assert analyse.cles_composition == frozenset(
        {"phase.numero", "phase.description", "phase.nb_jeh", "phase.prix_phase"}
    )
    assert {r.liste for r in analyse.repetitions} == {"phases"}
    assert [t.tableau for t in analyse.tableaux] == ["budget_tableau"]
