"""Jeux de phasages de test — support des tests d'INT-08 et PHA-02.

Le critère d'acceptation de PHA-02 raisonne sur « un jeu de phasages de test » : un phasage
**complet**, qui ne doit produire aucun manque, et un phasage **lacunaire** — sans dates ni
répartition des JEH —, qui doit produire les manques correspondants et aucune valeur inventée.
Ces deux fiches sont ici, construites une fois, pour que chaque test dise ce qu'il vérifie
plutôt que de réempiler des dictionnaires.

Ce sont des **résultats d'extraction**, c'est-à-dire ce qu'une IA est censée rendre : les
personnes n'y ont qu'un prénom et un nom (NFR-05), jamais d'identifiant de contact.
"""

from __future__ import annotations

from typing import Any

#: PDF minimal — il n'a qu'à être reconnaissable comme tel (`DocumentAAnalyser`).
PDF_PHASAGE: bytes = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"


def extraction_complete() -> dict[str, Any]:
    """Phasage qui dit tout : deux phases datées, réparties, avec livrables et prérequis."""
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
                "prix_jeh": 320.0,
                "date_debut": "2026-10-05",
                "date_fin": "2026-10-30",
                "intervenants": [
                    {"prenom": "Jeanne", "nom": "Martin", "nb_jeh": 5},
                    {"prenom": "Paul", "nom": "Ferrand", "nb_jeh": 3},
                ],
            },
            {
                "numero": 2,
                "titre": "Intégration et recette",
                "description": "Intégration des gabarits, reprise des contenus, recette.",
                "nb_jeh": 12,
                "prix_jeh": 320.0,
                "date_debut": "2026-11-02",
                "date_fin": "2026-12-18",
                "intervenants": [{"prenom": "Paul", "nom": "Ferrand", "nb_jeh": 12}],
            },
        ],
        "livrables": [
            {
                "nom": "Site vitrine",
                "fonctionnalites": "Six gabarits, formulaire de contact, carte des antennes.",
                "utilisation": "Administré par le client depuis l'interface du CMS.",
                "ressources": "Hébergement mutualisé fourni par le client.",
                "format": "Site en ligne + code source",
            }
        ],
        "elements_client": [
            {
                "nom": "Chartre graphique",
                "fonctionnalites": None,
                "utilisation": "Sert de base aux maquettes de la phase 1.",
                "ressources": None,
                "format": "PDF",
            }
        ],
    }


def extraction_lacunaire() -> dict[str, Any]:
    """Même phasage, **sans dates de phase ni répartition des JEH** (PHA-02).

    Les manques ne sont **pas** déclarés ici : c'est précisément ce que les tests vérifient —
    le fournisseur les déclare, et le schéma complète ceux qu'il aurait oubliés.
    """
    fiche = extraction_complete()
    for phase in fiche["phases"]:
        phase["date_debut"] = None
        phase["date_fin"] = None
        phase["intervenants"] = []
    return fiche
