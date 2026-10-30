"""Signature électronique des documents d'étude (Lot 3, cahier §6.4, SIG-01 à SIG-10).

- `envoi` : aperçu des signataires, envoi, annulation, relance ;
- `suivi` : retour de statut — rappel du prestataire et balayage, par un chemin unique
  (`appliquer_statut`) qui relit toujours le statut chez le prestataire ;
- `sortie` : le bloc `signature` des documents servis à l'admin et à la carte ;
- `emplacements` : les emplacements des signatures dans le PDF exporté.

Rien n'est importé ici : `services/documents.py` lit `sortie`, que `envoi` importe à son tour.
"""
