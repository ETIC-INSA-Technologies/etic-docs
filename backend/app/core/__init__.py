"""Socle transverse d'ETIC Docs.

Un module par responsabilite, aucun import croise en dehors de l'ordre suivant (qui garantit
l'absence de cycle) :

    constants -> config -> logging -> errors -> db

`horloge` et `empreinte` n'importent rien du socle : tout module peut s'en servir.

Aucun re-export ici : les modules sont importes explicitement
(`from app.core.config import get_settings`), ce qui rend les dependances lisibles a la lecture
d'un fichier et evite qu'un import de confort masque une violation de couche.
"""

__all__: list[str] = []
