"""Exécuteur des rendus Slides : grille de cartes, échéancier, sommaire et pagination — GEN-11,
GEN-13, GEN-15, NFR-10.

Même dispositif que `test_rendus_executeur_slides.py` : une présentation fabriquée, analysée
comme la génération le fait sur sa copie, le lot de `requetes_slides` appliqué au modèle en
mémoire, et le résultat relu comme le lecteur le verra. Chaque critère d'acceptation du cahier
(§5.7) est un test, dont le nom le dit.
"""

from __future__ import annotations

import copy
import itertools
from datetime import date
from typing import Any

import pytest

from app.integrations.docs_slides_structure import (
    Couleur,
    Diapositive,
    ElementPage,
    StructurePresentation,
    lire_presentation,
)
from app.services.rendus.commun import en_emu, en_points
from app.services.rendus.elements import ElementManquantError
from app.services.rendus.executeur_slides import (
    CODE_OPTION_SANS_STYLE,
    CODE_SECTION_RETIREE,
    LIBELLE_RECETTE,
    CompositionSlides,
    ParametresEcheancier,
    composer_slides,
    requetes_slides,
)
from app.services.rendus.marqueurs import (
    LARGEUR_MINIMALE_COLONNE_PT,
    CodeConstat,
    analyser_presentation,
)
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

#: Hauteur d'une ligne de tableau, en EMU.
H = 300_000

BLEU = (0.2, 0.4, 0.8)
CIEL = (0.6, 0.8, 1.0)
GRIS = (0.8, 0.8, 0.8)


def _composer(
    brute: dict[str, Any],
    listes: dict[str, list[dict[str, str]]],
    *,
    parametres: ParametresEcheancier | None = None,
    donnees: dict[str, str | None] | None = None,
) -> tuple[CompositionSlides, StructurePresentation]:
    analyse = analyser_presentation(lire_presentation(brute))
    assert analyse.constats == ()
    composition = requetes_slides(
        analyse, FauxElements(listes), donnees or {}, parametres or parametres_echeancier()
    )
    travail = copy.deepcopy(brute)
    compteur = itertools.count()
    appliquer_requetes(
        travail,
        [dict(requete) for requete in composition.requetes],
        document=False,
        insaisissables=set(),
        nouvel_identifiant=lambda: f"auto_{next(compteur):04d}",
    )
    composee = lire_presentation(travail)
    assert [d.object_id for d in composee.diapositives] == list(composition.diapositives)
    return composition, composee


def _texte(element: ElementPage) -> str:
    if element.texte is not None:
        return element.texte.texte.removesuffix("\n")
    return " | ".join(_texte(enfant) for enfant in element.enfants)


def _phases(nombre: int, *, optionnelles: tuple[int, ...] = ()) -> list[dict[str, str]]:
    return [
        {
            "numero": str(rang),
            "titre": f"Étape {rang}",
            "semaine_debut": str(rang),
            "semaine_fin": str(rang),
            **({"optionnelle": "oui"} if rang in optionnelles else {}),
        }
        for rang in range(1, nombre + 1)
    ]


# --- Grille de cartes (GEN-11) ---------------------------------------------------------


def _carte(identifiant: str, x: float, y: float, *, titre: str = "") -> dict[str, Any]:
    return groupe(
        identifiant,
        forme(f"{identifiant}_numero", "Phase {{phase.numero}}", taille_pt=18),
        forme(f"{identifiant}_titre", "{{phase.titre}}", taille_pt=12, y=400_000),
        titre=titre,
        x=x,
        y=y,
    )


def _variante(nom: str, rangees: int, par_rangee: int, *, option: bool = True) -> dict[str, Any]:
    """Une variante de `rangees × par_rangee` cartes, déclarées dans le désordre : c'est leur
    place qui fait l'ordre de lecture, pas l'ordre de dessin."""
    cartes = [
        _carte(f"{nom}_{r}_{c}", 200_000 + c * 1_700_000, 1_000_000 + r * 1_500_000)
        for r in range(rangees)
        for c in range(par_rangee)
    ]
    cartes.reverse()
    elements = [forme(f"{nom}_titre", "Nos phases"), *cartes]
    if option:
        option_carte = _carte(f"{nom}_option", 200_000, 4_200_000, titre="option")
        option_carte["elementGroup"]["children"][1]["shape"]["shapeProperties"] = {
            "shapeBackgroundFill": {"solidFill": {"color": {"rgbColor": {"red": 0.8}}}}
        }
        elements.append(option_carte)
    return diapositive(nom, *elements, notes="{{#grid phases}}\n{{#section Phases}}")


def _grille(**options: Any) -> dict[str, Any]:
    return presentation(
        diapositive("garde", forme("garde_titre", "Proposition")),
        _variante("quatre", 1, 4, **options),
        _variante("dix", 2, 5, **options),
        diapositive("fin", forme("fin_titre", "Merci")),
    )


def _cartes(diapo: Diapositive) -> list[ElementPage]:
    """Les cartes d'une diapositive composée, dans le sens de lecture."""

    def place(carte: ElementPage) -> tuple[float, float]:
        return carte.transformation.translation_y_emu, carte.transformation.translation_x_emu

    return sorted((e for e in diapo.elements if e.enfants), key=place)


def test_gen11_trois_phases_variante_a_une_ligne_une_carte_vide_supprimee():
    _, composee = _composer(_grille(), {"phases": _phases(3)})

    assert [d.object_id for d in composee.diapositives] == ["garde", "quatre", "fin"]
    cartes = _cartes(composee.diapositives[1])
    assert [_texte(c) for c in cartes] == [f"Phase {n} | Étape {n}" for n in (1, 2, 3)]
    # La quatrième carte et la carte « option » ont disparu ; le titre reste.
    assert {e.object_id for e in composee.diapositives[1].elements} == {
        "quatre_titre",
        "quatre_0_0",
        "quatre_0_1",
        "quatre_0_2",
    }


def test_gen11_sept_phases_variante_a_deux_lignes():
    _, composee = _composer(_grille(), {"phases": _phases(7)})

    assert [d.object_id for d in composee.diapositives] == ["garde", "dix", "fin"]
    cartes = _cartes(composee.diapositives[1])
    assert [_texte(c).split(" | ")[0] for c in cartes] == [f"Phase {n}" for n in range(1, 8)]
    # Rangée du haut pleine (5 cartes), puis deux cartes en bas à gauche.
    assert [c.object_id for c in cartes] == [
        *(f"dix_0_{c}" for c in range(5)),
        "dix_1_0",
        "dix_1_1",
    ]


def test_gen11_quatorze_phases_deux_diapositives_de_sept():
    composition, composee = _composer(_grille(), {"phases": _phases(14)})

    grilles = composee.diapositives[1:3]
    assert [len(_cartes(d)) for d in grilles] == [7, 7]
    textes = [_texte(c).split(" | ")[1] for d in grilles for c in _cartes(d)]
    assert textes == [f"Étape {n}" for n in range(1, 15)]
    assert composee.diapositives[-1].object_id == "fin"
    assert composition.retraits is True


def test_gen11_la_carte_d_une_phase_optionnelle_prend_le_style_option():
    _, composee = _composer(_grille(), {"phases": _phases(3, optionnelles=(2,))})

    cartes = _cartes(composee.diapositives[1])
    assert [_texte(c) for c in cartes] == [f"Phase {n} | Étape {n}" for n in (1, 2, 3)]
    # La deuxième carte est une copie de la carte « option », à la place de la carte 2.
    fonds = [c.enfants[1].fond for c in cartes]
    assert fonds == [None, Couleur(rvb=(0.8, 0.0, 0.0)), None]
    deuxieme = cartes[1].transformation
    assert (deuxieme.translation_x_emu, deuxieme.translation_y_emu) == (1_900_000, 1_000_000)
    # La carte « option » du template a disparu ; sa copie en garde le texte alternatif.
    assert [e.object_id for e in composee.diapositives[1].elements if e.titre == "option"] == [
        cartes[1].object_id
    ]


def test_gen11_le_texte_rempli_garde_le_style_de_sa_balise():
    _, composee = _composer(_grille(), {"phases": _phases(1)})

    (carte,) = _cartes(composee.diapositives[1])
    numero, titre = carte.enfants
    assert numero.texte is not None
    assert titre.texte is not None
    assert {f.taille_police_pt for f in numero.texte.fragments} == {18}
    assert {f.taille_police_pt for f in titre.texte.fragments} == {12}


def test_gen11_sans_carte_option_l_element_optionnel_est_signale():
    composition, composee = _composer(
        _grille(option=False), {"phases": _phases(2, optionnelles=(2,))}
    )

    assert [_texte(c) for c in _cartes(composee.diapositives[1])] == [
        "Phase 1 | Étape 1",
        "Phase 2 | Étape 2",
    ]
    (avertissement,) = composition.avertissements
    assert avertissement.code == CODE_OPTION_SANS_STYLE
    assert "phase 2" in avertissement.message


def test_gen11_deux_variantes_de_meme_capacite_sont_signalees():
    brute = presentation(_variante("a", 1, 4), _variante("b", 2, 2))

    codes = [c.code for c in analyser_presentation(lire_presentation(brute)).constats]

    assert codes == [CodeConstat.VARIANTES_AMBIGUES]


def test_gen04_une_grille_sans_phase_refuse():
    analyse = analyser_presentation(lire_presentation(_grille()))

    with pytest.raises(ElementManquantError):
        requetes_slides(analyse, FauxElements({"phases": []}), {}, parametres_echeancier())


# --- Échéancier (GEN-13) -----------------------------------------------------------------

#: Position du tableau, largeur de la colonne de libellé et des deux colonnes de temps du
#: template, en EMU.
X_TABLEAU, Y_TABLEAU = 500_000, 1_000_000
LARGEUR_LIBELLE, LARGEUR_TEMPS = 1_500_000, 500_000
#: Largeur de la zone : 6 500 000 EMU à droite des libellés, soit 15 colonnes de 32 pt au plus.
LARGEUR_ZONE = 8_000_000
CAPACITE = 8


def _planning(*, notes: str = "{{#timeline}}\n{{#section Planning}}") -> dict[str, Any]:
    table = tableau(
        "planning_tableau",
        [["Phase", "T1", "T2"], ["{{phase.titre}}", "", ""]],
        hauteur_ligne=H,
        largeur_colonne=LARGEUR_TEMPS,
        taille_pt=9,
    )
    table["transform"]["translateX"] = X_TABLEAU
    table["transform"]["translateY"] = Y_TABLEAU
    table["table"]["tableColumns"][0]["columnWidth"]["magnitude"] = LARGEUR_LIBELLE
    return diapositive(
        "planning",
        forme("planning_titre", "Planning {{#continued}}"),
        forme(
            "planning_zone",
            titre="zone",
            x=X_TABLEAU,
            y=Y_TABLEAU,
            largeur=LARGEUR_ZONE,
            hauteur=H * (1 + CAPACITE),
        ),
        table,
        forme("legende_phase", "Phase", titre="phase", fond=BLEU, y=4_500_000),
        forme("legende_recette", "Recette", titre="acceptance", fond=CIEL, y=4_500_000),
        forme("legende_option", "Option", titre="option", fond=GRIS, y=4_500_000),
        forme("legende_envoye", titre="milestone sent", largeur=100_000, hauteur=100_000),
        forme("legende_valide", titre="milestone validated", largeur=100_000, hauteur=100_000),
        notes=notes,
    )


def _tableau(diapo: Diapositive) -> ElementPage:
    return next(e for e in diapo.elements if e.tableau is not None)


def _lignes(diapo: Diapositive) -> list[list[str]]:
    table = _tableau(diapo).tableau
    assert table is not None
    return [[c.texte.texte.removesuffix("\n") for c in ligne.cellules] for ligne in table.lignes]


def _barres(diapo: Diapositive) -> list[tuple[str, int, int, tuple[float, float, float] | None]]:
    """Par ligne d'éléments : libellé, première et dernière colonne de temps colorées, couleur."""
    table = _tableau(diapo).tableau
    assert table is not None
    barres = []
    for ligne in table.lignes[1:]:
        colorees = [c.colonne - 1 for c in ligne.cellules[1:] if c.fond is not None]
        couleur = ligne.cellules[colorees[0] + 1].fond if colorees else None
        barres.append(
            (
                ligne.cellules[0].texte.texte.removesuffix("\n"),
                colorees[0] if colorees else -1,
                colorees[-1] if colorees else -1,
                couleur.rvb if couleur else None,
            )
        )
    return barres


def _etude(semaines: list[tuple[int, int]], **options: tuple[int, ...]) -> dict[str, Any]:
    phases = [
        {
            "numero": str(rang),
            "titre": f"Étape {rang}",
            "semaine_debut": str(debut),
            "semaine_fin": str(fin),
            **({"optionnelle": "oui"} if rang in options.get("optionnelles", ()) else {}),
        }
        for rang, (debut, fin) in enumerate(semaines, start=1)
    ]
    livrables = [{"nom": f"Livrable {n}", "phase": str(n)} for n in options.get("livrent", ())]
    return {"phases": phases, "livrables": livrables}


@pytest.mark.parametrize(
    ("duree", "colonnes", "libelles"),
    [
        (3, 6, ["S1", "S2", "S3", "S4", "S5", "S6"]),
        (12, 12, [f"S{n}" for n in range(1, 13)]),
        (25, 13, [f"S{2 * n + 1}–S{2 * n + 2}" for n in range(13)]),
    ],
    ids=["3_semaines", "12_semaines", "25_semaines"],
)
def test_gen13_echelle_selon_la_duree_sans_deborder_de_la_zone(duree, colonnes, libelles):
    """CA de GEN-13 : 3 et 12 semaines à la semaine (une étude courte complétée de colonnes
    vides jusqu'au minimum lisible, §15.20), 25 semaines par groupes de deux ; les colonnes de
    temps remplissent la zone sans en sortir, et aucune n'est plus étroite que 32 pt."""
    _, composee = _composer(presentation(_planning()), _etude([(1, duree)]))

    planning = composee.diapositives[0]
    assert _lignes(planning)[0] == ["Phase", *libelles]
    table = _tableau(planning).tableau
    assert table is not None
    temps = table.largeurs_colonnes_emu[1:]
    assert len(temps) == colonnes
    assert len(set(temps)) == 1
    assert temps[0] >= LARGEUR_MINIMALE_COLONNE_PT * 12_700
    assert LARGEUR_ZONE - LARGEUR_LIBELLE - colonnes <= sum(temps) <= LARGEUR_ZONE - LARGEUR_LIBELLE
    assert all(e.titre != "zone" for e in planning.elements)


def test_gen13_seize_lignes_donnent_deux_diapositives():
    """Huit phases qui livrent : seize lignes (phase et recette), plus que la zone n'en tient même
    tassées → deux diapositives de huit lignes, sans séparer une phase de sa recette, titrées
    (1/2) et (2/2)."""
    etude = _etude([(2 * n - 1, 2 * n - 1) for n in range(1, 9)], livrent=tuple(range(1, 9)))

    _, composee = _composer(presentation(_planning()), etude)

    pages = composee.diapositives
    assert len(pages) == 2
    assert [len(_lignes(p)) - 1 for p in pages] == [8, 8]
    assert [_lignes(p)[1][0] for p in pages] == ["Étape 1", "Étape 5"]
    assert [
        _texte(next(e for e in p.elements if e.texte and "Planning" in e.texte.texte))
        for p in pages
    ] == ["Planning (1/2)", "Planning (2/2)"]
    # L'en-tête est repris sur la diapositive de suite.
    assert _lignes(pages[1])[0] == _lignes(pages[0])[0]


def test_gen13_dix_lignes_se_tassent_sur_une_diapositive():
    """Six phases dont quatre livrent : dix lignes pour une zone de huit au modèle. Libellés à
    9 pt : une ligne tassée garde 9 × 1,2 + 2 × 2,4 = 15,6 pt, et dix lignes de 18,9 pt tiennent
    sur une diapositive, sans « (1/2) ». Les jalons suivent la hauteur tassée."""
    etude = _etude([(2 * n - 1, 2 * n - 1) for n in range(1, 7)], livrent=(2, 3, 5, 6))

    _, composee = _composer(presentation(_planning()), etude)

    (planning,) = composee.diapositives
    table = _tableau(planning).tableau
    assert table is not None
    lignes = table.lignes[1:]
    assert len(lignes) == 10
    hauteur = en_emu(en_points(CAPACITE * H) / 10)
    assert [ligne.hauteur_emu for ligne in lignes] == [hauteur] * 10
    assert table.lignes[0].hauteur_emu == H
    titre = next(e for e in planning.elements if e.texte and "Planning" in e.texte.texte)
    assert titre.texte is not None
    assert titre.texte.texte.removesuffix("\n").strip() == "Planning"
    # Premier jalon : « envoyé » au bout de la phase 2, deuxième ligne.
    premier = next(e for e in planning.elements if e.object_id.startswith("etic_"))
    assert premier.transformation.translation_y_emu + 50_000 == pytest.approx(
        Y_TABLEAU + H + 1.5 * hauteur
    )


def test_gen13_un_libelle_sur_plusieurs_lignes_ne_se_tasse_pas_sur_une():
    """Les mêmes dix lignes, mais un libellé de phase qui passe à la ligne dans sa colonne : le
    tasser sur une ligne de texte ferait grandir sa ligne au rendu, hors de la zone. Le plancher
    est relevé à sa hauteur, et les lignes passent sur deux diapositives."""
    etude = _etude([(2 * n - 1, 2 * n - 1) for n in range(1, 7)], livrent=(2, 3, 5, 6))
    etude["phases"][0]["titre"] = "Analyse détaillée de l'existant " * 6

    _, composee = _composer(presentation(_planning()), etude)

    assert len(composee.diapositives) == 2


def test_gen13_chaque_recette_suit_sa_phase_avec_la_duree_parametree():
    etude = _etude([(1, 2), (3, 5)], livrent=(1,))

    _, composee = _composer(
        presentation(_planning()),
        etude,
        # La phase 1 livre un livrable intermédiaire : la phase 2, la dernière, ne livre rien.
        parametres=parametres_echeancier(duree_recette_intermediaire=3),
    )

    assert _barres(composee.diapositives[0]) == [
        ("Étape 1", 0, 1, BLEU),
        (LIBELLE_RECETTE, 2, 4, CIEL),
        ("Étape 2", 2, 4, BLEU),
    ]


def test_gen13_une_phase_optionnelle_a_la_couleur_option_et_sa_recette_aussi():
    etude = _etude([(1, 2), (3, 4)], livrent=(2,), optionnelles=(2,))

    _, composee = _composer(presentation(_planning()), etude)

    assert _barres(composee.diapositives[0]) == [
        ("Étape 1", 0, 1, BLEU),
        ("Étape 2", 2, 3, GRIS),
        # L'option ne livre pas le livrable final : recette intermédiaire d'une semaine.
        (LIBELLE_RECETTE, 4, 4, GRIS),
    ]


def test_gen13_les_jalons_sont_reproduits_sur_la_fin_de_leur_semaine():
    """Le jalon « envoyé » au bout de la phase, « validé » au bout de la recette : copies des
    formes de la légende, centrées sur la fin de la semaine et la ligne, au premier plan."""
    _, composee = _composer(presentation(_planning()), _etude([(1, 2)], livrent=(1,)))

    planning = composee.diapositives[0]
    table = _tableau(planning).tableau
    assert table is not None
    largeur = table.largeurs_colonnes_emu[1]
    copies = planning.elements[-2:]
    assert all(c.object_id.startswith("etic_") for c in copies)
    centres = [
        (
            c.transformation.translation_x_emu + 50_000,
            c.transformation.translation_y_emu + 50_000,
        )
        for c in copies
    ]
    x_temps = X_TABLEAU + LARGEUR_LIBELLE
    assert centres == [
        (pytest.approx(x_temps + 2 * largeur), pytest.approx(Y_TABLEAU + H + H / 2)),
        (pytest.approx(x_temps + 4 * largeur), pytest.approx(Y_TABLEAU + 2 * H + H / 2)),
    ]
    # La légende, elle, reste en place.
    legende = next(e for e in planning.elements if e.object_id == "legende_envoye")
    assert legende.transformation.translation_x_emu == 0


def test_gen13_les_dates_suivent_la_signature():
    """Signature un mercredi : la semaine 1 commence le lundi suivant (MET-06)."""
    _, composee = _composer(
        presentation(_planning()),
        _etude([(1, 1)]),
        parametres=parametres_echeancier(date_signature=date(2026, 1, 7)),
    )

    entete = _lignes(composee.diapositives[0])[0]
    assert entete[1:3] == ["S1\n12/01", "S2\n19/01"]


def test_gen13_le_garde_fou_refuse_un_livrable_sans_phase_a_la_composition():
    """Jamais atteint en génération — MET-10 refuse avant la copie (GEN-16, 2026-10-20) —, le
    garde-fou de l'exécuteur refuse quand même un livrable non rattaché."""
    analyse = analyser_presentation(lire_presentation(presentation(_planning())))
    sans_phase = _etude([(1, 2)])
    sans_phase["livrables"] = [{"nom": "Rapport"}]
    phase_inconnue = _etude([(1, 2)])
    phase_inconnue["livrables"] = [{"nom": "Rapport", "phase": "4"}]

    with pytest.raises(ElementManquantError):
        requetes_slides(analyse, FauxElements(sans_phase), {}, parametres_echeancier())
    with pytest.raises(ElementManquantError) as refus:
        requetes_slides(analyse, FauxElements(phase_inconnue), {}, parametres_echeancier())
    assert refus.value.manquante.cle == "livrable.phase"  # type: ignore[attr-defined]


class _ElementsForces(FauxElements):
    """Comme `resolution_balises.ElementsTolerants` : une valeur absente rend sa balise."""

    @property
    def tolerant(self) -> bool:
        return True

    def texte(self, liste: str, index: int, champ: str) -> str:
        try:
            return super().texte(liste, index, champ)
        except ElementManquantError:
            return f"{{{{{liste}.{champ}}}}}"


def test_gen21_un_echeancier_sans_semaine_ne_se_dessine_pas_en_generation_forcee():
    """Une semaine manque : en génération forcée, l'échéancier n'est pas dessiné — sa diapositive
    reste celle du template — au lieu d'échouer sur la balise laissée à la place du nombre."""
    analyse = analyser_presentation(lire_presentation(presentation(_planning())))
    listes = _etude([(1, 2)])
    listes["phases"][0]["semaine_fin"] = ""

    composition = requetes_slides(analyse, _ElementsForces(listes), {}, parametres_echeancier())

    assert composition.diapositives == ("planning",)
    assert not any("deleteObject" in requete for requete in composition.requetes)


def test_gen13_une_zone_trop_etroite_est_signalee():
    brute = presentation(_planning())
    brute["slides"][0]["pageElements"][1]["size"]["width"]["magnitude"] = 3_000_000

    codes = [c.code for c in analyser_presentation(lire_presentation(brute)).constats]

    assert codes == [CodeConstat.ZONE_TROP_PETITE]


# --- Sommaire et pagination (GEN-15) -------------------------------------------------------

SOMMAIRE = (
    "Phases p. {{#page Phases}}, planning p. {{#page Planning}}, budget p. {{#page Budget}} — "
    "{{#pages}} pages dont {{#appendix_pages}} d'annexe"
)


def _ce() -> dict[str, Any]:
    return presentation(
        diapositive("garde", forme("garde_titre", "Convention"), forme("sommaire", SOMMAIRE)),
        _variante("quatre", 1, 4),
        _variante("dix", 2, 5),
        _planning(),
        diapositive("budget", forme("budget_titre", "Budget"), notes="{{#section Budget}}"),
        diapositive("annexe", forme("annexe_titre", "Annexe"), notes="{{#appendix}}"),
    )


def _sommaire(composee: StructurePresentation) -> str:
    garde = composee.diapositives[0]
    return _texte(next(e for e in garde.elements if e.object_id == "sommaire"))


@pytest.mark.parametrize(
    ("phases", "attendu"),
    [
        (4, "Phases p. 2, planning p. 3, budget p. 4 — 5 pages dont 1 d'annexe"),
        (16, "Phases p. 2, planning p. 4, budget p. 6 — 7 pages dont 1 d'annexe"),
    ],
    ids=["4_phases", "16_phases"],
)
def test_gen15_le_sommaire_et_le_nombre_de_pages_sont_exacts(phases, attendu):
    """CA de GEN-15 : une CE à 16 phases, dont les cartes et l'échéancier prennent chacun une
    diapositive de plus qu'à 4 phases, porte un sommaire et un nombre de pages exacts."""
    _, composee = _composer(_ce(), {"phases": _phases(phases), "livrables": []})

    assert _sommaire(composee) == attendu


def test_gen15_une_section_retiree_laisse_un_renvoi_vide_et_le_signale():
    brute = presentation(
        diapositive("garde", forme("sommaire", "Clients p. {{#page Clients}}")),
        diapositive(
            "clients",
            forme("t", "Clients"),
            notes="{{#section Clients}}\n{{#if type_client is Entreprise}}",
        ),
    )

    composition, composee = _composer(brute, {}, donnees={"type_client": "Particulier"})

    assert _sommaire(composee) == "Clients p. "
    (avertissement,) = composition.avertissements
    assert avertissement.code == CODE_SECTION_RETIREE


def test_gen15_un_renvoi_a_une_section_inconnue_est_signale_au_controle():
    brute = presentation(diapositive("garde", forme("sommaire", "Budget p. {{#page Budget}}")))

    codes = [c.code for c in analyser_presentation(lire_presentation(brute)).constats]

    assert codes == [CodeConstat.SECTION_INCONNUE]


# --- Budget de temps (NFR-10) -------------------------------------------------------------


class _ClientCompteur:
    """`DocsSlidesClient` réduit à `appliquer` : compte les lots envoyés."""

    def __init__(self) -> None:
        self.lots: list[int] = []

    async def appliquer(self, *, file_id: str, mime_type: str, requetes: Any) -> list[Any]:
        self.lots.append(len(requetes))
        return [{} for _ in requetes]


async def test_nfr10_une_ce_entiere_se_compose_en_un_seul_lot():
    """Grille paginée, échéancier paginé et sommaire : un seul `batchUpdate`, quel que soit le
    nombre de requêtes — le budget de 60 s se compte en appels, pas en requêtes."""
    analyse = analyser_presentation(lire_presentation(_ce()))
    client = _ClientCompteur()

    await composer_slides(
        client,  # type: ignore[arg-type]
        file_id="ce",
        analyse=analyse,
        fournisseur=FauxElements({"phases": _phases(12), "livrables": []}),
        donnees={},
        parametres=parametres_echeancier(),
    )

    assert len(client.lots) == 1
    assert client.lots[0] > 100
