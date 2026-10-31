"""Jeux de phasages de test — support des tests d'INT-08 et PHA-02.

Le critère d'acceptation de PHA-02 raisonne sur « un jeu de phasages de test » : un phasage
**complet**, qui ne doit produire aucun manque, et un phasage **lacunaire** — ni semaines ni
dates de phase —, qui doit produire les manques correspondants et aucune valeur inventée.
Ces deux fiches sont ici, construites une fois, pour que chaque test dise ce qu'il vérifie
plutôt que de réempiler des dictionnaires.

Ce sont des **résultats d'extraction**, c'est-à-dire ce qu'une IA est censée rendre, à l'image
d'un phasage réel (amendement du 2026-10-05) : phases situées en semaines, sans prix du JEH, et
sans aucune personne — les intervenants sont ceux de la transaction (PHA-04).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

#: PDF minimal — il n'a qu'à être reconnaissable comme tel (`DocumentAAnalyser`).
PDF_PHASAGE: bytes = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"

#: Contacts « Intervenant.e » de la transaction, dans la forme du CRM : nom interne
#: d'association `intervenant` (MET-03), prénom et nom en propriétés.
JEANNE = ("C-1", ("Intervenant.e",), {"firstname": "Jeanne", "lastname": "Martin"})
PAUL = ("C-2", ("Intervenant.e",), {"firstname": "Paul", "lastname": "Ferrand"})

#: Totaux du phasage complet : 8 + 12 JEH, soit 20 JEH ; la transaction les vend 6400 €, d'où
#: un prix du JEH de 320 € (PHA-04). Ce sont eux que la transaction doit porter pour que les
#: contrôles passent — sans frais, `amount` vaut donc aussi 6400 € (§15.37).
PROPRIETES_CONCORDANTES = {
    "nombre_de_jeh": "20",
    "total_signe_sans_frais": "6400",
    "amount": "6400",
    "frais_de_gestion": "0",
    "eco_participation": "0",
}

#: Montants d'une transaction réelle du portail : `amount` vaut le total signé sans frais plus
#: les frais, ce que contrôle `montant_incoherent` (§15.37).
MONTANTS_CONCORDANTS = {
    "amount": "13790",
    "total_signe_sans_frais": "12300",
    "frais_de_gestion": "1360",
    "eco_participation": "130",
}

#: Répartition juste du phasage complet entre Jeanne et Paul : 5 + 3 sur la phase 1, 12 à Paul
#: sur la phase 2 — Jeanne à zéro, ce qui revient à ne pas la citer.
REPARTITION_JEANNE_PAUL = [
    [{"hubspot_contact_id": "C-1", "nb_jeh": 5}, {"hubspot_contact_id": "C-2", "nb_jeh": 3}],
    [{"hubspot_contact_id": "C-1", "nb_jeh": 0}, {"hubspot_contact_id": "C-2", "nb_jeh": 12}],
]


def installateur_hubspot(
    transaction_hubspot: Callable[..., Any],
    contacts_hubspot: Callable[..., Any],
    entreprise_hubspot: Callable[..., Any],
    officiers_annuaire: Callable[..., Any],
) -> Callable[..., None]:
    """Déclare la transaction et ses contacts associés — le CRM que l'analyse confronte.

    Les quatre arguments sont les fixtures de `conftest.py` du même nom ; la fixture `hubspot`
    de chaque fichier de test les lui passe.
    """

    def _installer(
        contacts: tuple[tuple[str, tuple[str, ...], dict[str, Any]], ...] = (JEANNE,),
        *,
        proprietes: dict[str, str] | None = None,
    ) -> None:
        transaction_hubspot(proprietes={**PROPRIETES_CONCORDANTES, **(proprietes or {})})
        contacts_hubspot(contacts)
        entreprise_hubspot()
        officiers_annuaire()

    return _installer


def extraction_complete() -> dict[str, Any]:
    """Phasage qui dit tout ce qu'un phasage réel dit : deux phases situées en semaines, avec
    leurs JEH, livrables et prérequis — sans prix du JEH ni intervenant."""
    return {
        "manques": [],
        "synthese": {
            "description": "Refonte du site vitrine de l'association Terre & Cie.",
            "objectifs": "Moderniser l'image et améliorer le référencement naturel.",
            "limites": "L'hébergement et la rédaction des contenus restent à la charge du client.",
        },
        "phases": [
            {
                "numero": 1,
                "titre": "Cadrage et maquettes",
                "description": "Ateliers de cadrage puis maquettes des six gabarits.",
                "nb_jeh": 8,
                "prix_jeh": None,
                "semaine_debut": 1,
                "semaine_fin": 4,
                "date_debut": None,
                "date_fin": None,
            },
            {
                "numero": 2,
                "titre": "Intégration et recette",
                "description": "Intégration des gabarits, reprise des contenus, recette.",
                "nb_jeh": 12,
                "prix_jeh": None,
                "semaine_debut": 5,
                "semaine_fin": 11,
                "date_debut": None,
                "date_fin": None,
            },
        ],
        "livrables": [
            {
                "nom": "Site vitrine",
                "fonctionnalites": "Six gabarits, formulaire de contact, carte des antennes.",
                "utilisation": "Administré par le client depuis l'interface du CMS.",
                "ressources": "Hébergement mutualisé fourni par le client.",
                "format": "Site en ligne + code source",
                "phase": 2,
            }
        ],
        "elements_client": [
            {
                "nom": "Chartre graphique",
                "fonctionnalites": None,
                "utilisation": "Sert de base aux maquettes de la phase 1.",
                "ressources": None,
                "format": "PDF",
                "phases": [1],
            }
        ],
    }


def extraction_lacunaire() -> dict[str, Any]:
    """Même phasage, **ni semaines ni dates de phase** (PHA-02).

    Les manques ne sont **pas** déclarés ici : c'est précisément ce que les tests vérifient —
    le fournisseur les déclare, et le schéma complète ceux qu'il aurait oubliés.
    """
    fiche = extraction_complete()
    for phase in fiche["phases"]:
        phase["semaine_debut"] = None
        phase["semaine_fin"] = None
    return fiche
