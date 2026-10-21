"""Blocs conditionnels : catalogue, évaluation, décision (GEN-14)."""

from __future__ import annotations

import pytest

from app.services.rendus.conditions import (
    CATALOGUE,
    BlocConditionnel,
    Condition,
    DonneeConditionManquanteError,
    NatureCondition,
    ValeursResolues,
    cles_retirees,
    decider,
    evaluer,
)
from app.services.rendus.elements import ElementManquantError
from app.services.rendus.texte_conditionnel import BlocTexte, intervalles_retires, texte_retenu
from tests.faux_elements import FauxElements

VALEURS = ValeursResolues(
    listes={"livrables": 1, "elements_client": 0, "phases": 4},
    donnees={"type_client": "Particulier", "vide": "  "},
)


def test_gen14_le_catalogue_couvre_chaque_nature() -> None:
    assert set(CATALOGUE) == set(NatureCondition)


@pytest.mark.parametrize(
    ("condition", "attendu"),
    [
        (Condition(NatureCondition.LISTE_VIDE, "elements_client"), True),
        (Condition(NatureCondition.LISTE_VIDE, "phases"), False),
        (Condition(NatureCondition.LISTE_NON_VIDE, "phases"), True),
        (Condition(NatureCondition.LISTE_NON_VIDE, "elements_client"), False),
        (Condition(NatureCondition.NOMBRE_EGAL, "livrables", 1), True),
        (Condition(NatureCondition.NOMBRE_EGAL, "phases", 1), False),
        (Condition(NatureCondition.NOMBRE_AU_MOINS, "phases", 4), True),
        (Condition(NatureCondition.NOMBRE_AU_MOINS, "phases", 5), False),
        (Condition(NatureCondition.VALEUR_EGALE, "type_client", "Particulier"), True),
        (Condition(NatureCondition.VALEUR_EGALE, "type_client", "Entreprise"), False),
    ],
)
def test_gen14_evaluation_de_chaque_condition(condition: Condition, attendu: bool) -> None:
    assert evaluer(condition, VALEURS) is attendu


@pytest.mark.parametrize("cible", ["absente", "vide"])
def test_gen14_une_donnee_manquante_refuse_au_lieu_de_valoir_faux(cible: str) -> None:
    condition = Condition(NatureCondition.VALEUR_EGALE, cible, "Entreprise")
    with pytest.raises(DonneeConditionManquanteError) as erreur:
        evaluer(condition, VALEURS)
    assert erreur.value.cible == cible


def test_gen14_une_liste_inconnue_refuse() -> None:
    with pytest.raises(DonneeConditionManquanteError):
        evaluer(Condition(NatureCondition.LISTE_VIDE, "intervenants"), VALEURS)


@pytest.mark.parametrize(
    ("nature", "valeur", "message"),
    [
        (NatureCondition.LISTE_VIDE, 3, "ne prend pas de valeur"),
        (NatureCondition.NOMBRE_EGAL, None, "attend une valeur"),
        (NatureCondition.NOMBRE_EGAL, "1", "attend une valeur"),
        (NatureCondition.NOMBRE_AU_MOINS, True, "attend une valeur"),
        (NatureCondition.NOMBRE_AU_MOINS, -1, "négatif"),
        (NatureCondition.VALEUR_EGALE, 2, "attend une valeur"),
    ],
)
def test_gen14_valeur_de_comparaison_invalide(
    nature: NatureCondition, valeur: object, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        Condition(nature, "phases", valeur)  # type: ignore[arg-type]


def test_gen14_sans_element_client_la_diapositive_est_supprimee() -> None:
    blocs = [
        BlocConditionnel(
            "livrables_clients",
            Condition(NatureCondition.LISTE_NON_VIDE, "elements_client"),
            frozenset({"elements_client"}),
        )
    ]
    decision = decider(blocs, VALEURS)
    assert decision.supprimes == ("livrables_clients",)


def test_gen14_une_liste_facultative_vide_retire_son_bloc_quelle_que_soit_la_condition() -> None:
    blocs = [
        BlocConditionnel(
            "annexe_client",
            Condition(NatureCondition.VALEUR_EGALE, "type_client", "Particulier"),
            frozenset({"elements_client"}),
        )
    ]
    assert decider(blocs, VALEURS).supprimes == ("annexe_client",)


def test_gen14_un_seul_livrable_garde_le_recapitulatif() -> None:
    blocs = [
        BlocConditionnel(
            "recap_un_livrable", Condition(NatureCondition.NOMBRE_EGAL, "livrables", 1)
        ),
        BlocConditionnel(
            "recap_plusieurs", Condition(NatureCondition.NOMBRE_AU_MOINS, "livrables", 2)
        ),
    ]
    assert decider(blocs, VALEURS).supprimes == ("recap_plusieurs",)


def test_gen14_client_particulier_retire_les_paragraphes_des_entreprises() -> None:
    blocs = [
        BlocConditionnel(
            "paragraphe_entreprise",
            Condition(NatureCondition.VALEUR_EGALE, "type_client", "Entreprise"),
        )
    ]
    assert decider(blocs, VALEURS).supprimes == ("paragraphe_entreprise",)


def test_gen14_la_donnee_d_un_bloc_retire_par_sa_liste_vide_refuse_encore() -> None:
    blocs = [
        BlocConditionnel(
            "bloc",
            Condition(NatureCondition.VALEUR_EGALE, "absente", "x"),
            frozenset({"elements_client"}),
        )
    ]
    with pytest.raises(DonneeConditionManquanteError):
        decider(blocs, VALEURS)


def test_gen14_une_liste_encadree_non_resolue_refuse() -> None:
    blocs = [
        BlocConditionnel(
            "bloc", Condition(NatureCondition.LISTE_NON_VIDE, "phases"), frozenset({"inconnue"})
        )
    ]
    with pytest.raises(DonneeConditionManquanteError):
        decider(blocs, VALEURS)


def test_gen14_un_bloc_dans_un_bloc_retire_n_est_pas_evalue() -> None:
    """La donnée d'une condition posée dans un bloc retiré n'est pas exigée (GEN-14, §15.24) :
    la forme juridique d'un client particulier, sous le bloc des entreprises."""
    blocs = [
        BlocConditionnel(
            "forme",
            Condition(NatureCondition.VALEUR_EGALE, "absente", "SAS"),
            parents=frozenset({"entreprise"}),
        ),
        BlocConditionnel(
            "entreprise", Condition(NatureCondition.VALEUR_EGALE, "type_client", "Entreprise")
        ),
    ]

    assert decider(blocs, VALEURS).supprimes == ("forme", "entreprise")


def test_gen14_un_bloc_dans_un_bloc_retire_par_sa_liste_vide_n_est_pas_evalue() -> None:
    blocs = [
        BlocConditionnel(
            "client", Condition(NatureCondition.LISTE_NON_VIDE, "phases"), {"elements_client"}
        ),
        BlocConditionnel(
            "interieur",
            Condition(NatureCondition.VALEUR_EGALE, "absente", "x"),
            parents=frozenset({"client"}),
        ),
    ]

    assert decider(blocs, VALEURS).supprimes == ("client", "interieur")


def test_gen14_hors_d_un_bloc_retire_une_donnee_manquante_refuse_toujours() -> None:
    blocs = [
        BlocConditionnel(
            "garde", Condition(NatureCondition.VALEUR_EGALE, "type_client", "Particulier")
        ),
        BlocConditionnel(
            "interieur",
            Condition(NatureCondition.VALEUR_EGALE, "absente", "x"),
            parents=frozenset({"garde"}),
        ),
    ]

    with pytest.raises(DonneeConditionManquanteError):
        decider(blocs, VALEURS)


def test_gen14_un_bloc_par_element_dans_un_bloc_retire_pour_cet_element_n_est_pas_evalue() -> None:
    """Pour chaque élément, un bloc dont le parent est retiré de cet élément part avec lui, sans
    que sa condition soit lue : la phase sans livrable n'a pas à dire son format."""
    blocs = [
        BlocConditionnel(
            "livre",
            Condition(NatureCondition.LISTE_NON_VIDE, "phase.livrables"),
            element="phases",
        ),
        BlocConditionnel(
            "format",
            Condition(NatureCondition.VALEUR_EGALE, "phase.format", "PDF"),
            element="phases",
            parents=frozenset({"livre"}),
        ),
    ]
    elements = FauxElements(
        {"phases": [{"titre": "Cadrage"}, {"livrables": "Rapport", "format": "PDF"}]}
    )

    decision = decider(blocs, ValeursResolues(listes={"phases": 2}), elements)

    assert decision.par_element == {
        "phases": (frozenset({"livre", "format"}), frozenset()),
    }
    assert ("phases", 0, "format") not in elements.appels


def test_gen14_un_bloc_du_document_dans_un_bloc_retire_de_tout_le_document() -> None:
    blocs = [
        BlocConditionnel(
            "sans_livrable",
            Condition(NatureCondition.LISTE_VIDE, "phase.livrables"),
            element="phases",
        ),
        BlocConditionnel(
            "entreprise",
            Condition(NatureCondition.VALEUR_EGALE, "absente", "x"),
            parents=frozenset({"sans_livrable"}),
        ),
    ]
    elements = FauxElements({"phases": [{"livrables": "A"}, {"livrables": "B"}]})

    decision = decider(blocs, ValeursResolues(listes={"phases": 2}), elements)

    assert decision.supprimes == ("entreprise",)
    assert decision.retires_partout() == {"sans_livrable", "entreprise"}


def test_gen14_en_mode_tolerant_une_condition_indecidable_garde_son_bloc() -> None:
    """L'aperçu écarte les balises des blocs retirés même quand une autre condition ne se
    décide pas : le bloc indécidable est gardé, ses balises restent exigées."""
    blocs = [
        BlocConditionnel("indecis", Condition(NatureCondition.VALEUR_EGALE, "absente", "x")),
        BlocConditionnel(
            "entreprise", Condition(NatureCondition.VALEUR_EGALE, "type_client", "Entreprise")
        ),
    ]

    with pytest.raises(DonneeConditionManquanteError):
        decider(blocs, VALEURS)
    assert decider(blocs, VALEURS, tolerer_indecidables=True).supprimes == ("entreprise",)


# --- Balises des blocs retirés (2026-10-20) -------------------------------------------------


def test_gen14_une_balise_n_est_retiree_que_si_chaque_occurrence_part() -> None:
    portees = {
        "siret": (frozenset({"ligne 2"}),),
        "raison": (frozenset({"bloc 1"}), frozenset()),
        "gerant": (frozenset({"bloc 1", "bloc 3"}),),
    }

    # Un bloc imbriqué part avec le bloc qui le contient.
    assert cles_retirees(portees, ["ligne 2", "bloc 1"]) == {"siret", "gerant"}
    assert cles_retirees(portees, ["bloc 3"]) == {"gerant"}
    assert cles_retirees(portees, []) == frozenset()


# --- Conditions par élément (§15.28) ---------------------------------------------------------


def _phases_livrables() -> FauxElements:
    return FauxElements(
        {
            "phases": [
                {"titre": "Cadrage", "estimation": "2 JEH"},
                {"titre": "Spécification", "livrables": "Cahier", "estimation": "OFFERT"},
                {"titre": "Réalisation", "livrables": "Code\nGuide", "estimation": "3 JEH"},
            ]
        }
    )


def test_gen14_un_bloc_par_element_se_decide_pour_chaque_element() -> None:
    blocs = [
        BlocConditionnel(
            "un", Condition(NatureCondition.NOMBRE_EGAL, "phase.livrables", 1), element="phases"
        ),
        BlocConditionnel(
            "plusieurs",
            Condition(NatureCondition.NOMBRE_AU_MOINS, "phase.livrables", 2),
            element="phases",
        ),
        BlocConditionnel(
            "offert",
            Condition(NatureCondition.VALEUR_EGALE, "phase.estimation", "OFFERT"),
            element="phases",
        ),
        BlocConditionnel(
            "entreprise", Condition(NatureCondition.VALEUR_EGALE, "type_client", "Entreprise")
        ),
    ]

    valeurs = ValeursResolues(listes={"phases": 3}, donnees=VALEURS.donnees)
    decision = decider(blocs, valeurs, _phases_livrables())

    # Les conditions sur tout le document ne changent pas.
    assert decision.supprimes == ("entreprise",)
    assert decision.par_element == {
        "phases": (
            frozenset({"un", "plusieurs", "offert"}),
            frozenset({"plusieurs"}),
            frozenset({"un", "offert"}),
        )
    }
    assert decision.retires("phases", 1) == {"plusieurs", "entreprise"}
    # Aucun bloc par élément n'est retiré de chaque phase.
    assert decision.retires_partout() == {"entreprise"}


def test_gen14_un_bloc_retire_de_chaque_copie_n_exige_plus_ses_balises() -> None:
    blocs = [
        BlocConditionnel(
            "vide", Condition(NatureCondition.LISTE_VIDE, "phase.livrables"), element="phases"
        )
    ]
    elements = FauxElements({"phases": [{"livrables": "A"}, {"livrables": "B"}]})

    decision = decider(blocs, ValeursResolues(listes={"phases": 2}), elements)

    assert decision.retires_partout() == {"vide"}
    portees = {"annexe": (frozenset({"vide"}),)}
    assert cles_retirees(portees, decision.retires_partout()) == {"annexe"}


def test_gen14_un_champ_d_element_absent_refuse_en_nommant_l_element() -> None:
    blocs = [
        BlocConditionnel(
            "titre",
            Condition(NatureCondition.VALEUR_EGALE, "phase.description", "x"),
            element="phases",
        )
    ]
    with pytest.raises(ElementManquantError):
        decider(blocs, ValeursResolues(listes={"phases": 3}), _phases_livrables())


def test_gen14_un_bloc_par_element_demande_ses_elements() -> None:
    blocs = [
        BlocConditionnel(
            "un", Condition(NatureCondition.NOMBRE_EGAL, "phase.livrables", 1), element="phases"
        )
    ]
    with pytest.raises(ValueError, match="éléments"):
        decider(blocs, VALEURS)


# --- Blocs du texte d'un modèle (§15.28) -----------------------------------------------------


def _bloc(
    texte: str, nom: str, *, fin: int | None = None, parents: frozenset[str] = frozenset()
) -> BlocTexte:
    """Le bloc `{{#if <nom>}}` du texte, fermé par le `{{/if}}` qui suit (ou à `fin`)."""
    ouverture = f"{{{{#if {nom}}}}}"
    debut = texte.index(ouverture)
    fermeture = texte.index("{{/if}}", debut) if fin is None else fin
    return BlocTexte(
        nom=nom,
        condition=Condition(NatureCondition.LISTE_NON_VIDE, "phase.livrables"),
        element="phases",
        ouverture=(debut, debut + len(ouverture)),
        fermeture=(fermeture, fermeture + len("{{/if}}")),
        parents=parents,
    )


def test_gen14_un_bloc_garde_perd_ses_marques_un_bloc_retire_part_entier() -> None:
    texte = "Avant {{#if a}}milieu{{/if}} après."
    blocs = [_bloc(texte, "a")]

    assert texte_retenu(texte, blocs, set()) == "Avant milieu après."
    assert texte_retenu(texte, blocs, {"a"}) == "Avant  après."


def test_gen14_une_ligne_videe_part_avec_son_retour_a_la_ligne() -> None:
    """Un bloc seul sur sa ligne, ou des marques seules sur les leurs : la ligne ne reste pas
    vide. Le dernier retour à la ligne d'une forme Slides reste."""
    texte = "Description\n{{#if a}}Recette{{/if}}\nFin\n"
    assert texte_retenu(texte, [_bloc(texte, "a")], {"a"}) == "Description\nFin\n"

    dernier = "Description\n{{#if a}}Recette{{/if}}\n"
    blocs = [_bloc(dernier, "a")]
    assert texte_retenu(dernier, blocs, {"a"}) == "Description\n"
    assert texte_retenu(dernier, blocs, set()) == "Description\nRecette\n"

    lignes = "Description\n{{#if a}}\nRecette\n{{/if}}\n"
    blocs = [_bloc(lignes, "a")]
    assert texte_retenu(lignes, blocs, set()) == "Description\nRecette\n"
    assert texte_retenu(lignes, blocs, {"a"}) == "Description\n"


def test_gen14_deux_blocs_retires_en_derniere_ligne_ne_laissent_pas_de_ligne_vide() -> None:
    texte = "Description\n{{#if a}}Un{{/if}}{{#if b}}Deux{{/if}}"
    blocs = [_bloc(texte, "a"), _bloc(texte, "b")]

    assert texte_retenu(texte, blocs, {"a", "b"}) == "Description"
    assert texte_retenu(texte, blocs, {"a"}) == "Description\nDeux"


def test_gen14_un_bloc_imbrique_part_avec_son_parent() -> None:
    texte = "{{#if a}}A {{#if b}}B{{/if}} fin{{/if}}."
    blocs = [
        _bloc(texte, "a", fin=texte.rindex("{{/if}}")),
        _bloc(texte, "b", parents=frozenset({"a"})),
    ]

    assert texte_retenu(texte, blocs, {"b"}) == "A  fin."
    assert texte_retenu(texte, blocs, {"a"}) == "."
    assert intervalles_retires(texte, blocs, {"a"}) == ((0, len(texte) - 1),)
