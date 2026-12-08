"""Adaptateurs « système de fichiers » : persistance locale ou sur un volume monté.

`FileModelRepository` écrit l'artefact `.joblib` et sa model card sur disque. En
conteneur, ce disque est le volume nommé `models` partagé entre `train` (écriture) et
`api` (lecture seule) : voir ADR-0002 et `docker-compose.prod.yml`.
"""
