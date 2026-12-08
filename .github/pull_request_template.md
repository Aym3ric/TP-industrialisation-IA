## Objet

<!-- Ce que change la PR, et pourquoi. Lien vers l'issue : Closes #… -->

## Type

- [ ] feature (`feature/*` → `develop`)
- [ ] correctif (`hotfix/*` → `main` + `develop`)
- [ ] release (`release/*` → `main`)
- [ ] documentation / ADR

## Vérifications

- [ ] `ruff check .` et `pytest` passent en local
- [ ] la CI est verte (lint, tests, contrôle ETL + smoke test, scan de l'image)
- [ ] la documentation est à jour (README, ADR si décision d'architecture)
- [ ] aucun secret, `.env` ni donnée réelle dans le diff
- [ ] impact RGPD évalué si de nouvelles données sont collectées ou exposées (docs/rgpd.md)
