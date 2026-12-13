# merise-modeling v1.0.0

Première version du skill **merise-modeling** : la méthode Merise pour les assistants IA
(Claude.ai, Claude Code, API Claude).

## Contenu

- `SKILL.md` : trois méthodes pas à pas avec checklist (concevoir depuis des règles de gestion,
  rétro-concevoir un schéma SQL, corriger le MCD ou le MLD d'un étudiant), boucle de
  vérification et modèle de réponse.
- `scripts/merise.py` (Python 3.8+, sans dépendance ni réseau) :
  - `check` : validation du MCD (identifiants, cardinalités, clé étrangère dans le MCD,
    cardinalités inversées, propriété en double, donnée dérivée, date sur une association n-n,
    chemin redondant, mots réservés SQL) ;
  - `mld` : règles de passage MCD → MLD (1-n, n-n, 1-1, identifiant relatif, réflexive,
    ternaire) ;
  - `sql` : script MySQL/MariaDB, PostgreSQL ou SQLite, testé dans une base SQLite en mémoire
    (`--verify`), rejouable avec `--drop` ;
  - `mermaid` : diagramme avec les cardinalités converties en « pattes de corbeau » ;
  - `all` : tout en Markdown, titres en français avec `--lang fr` ;
  - `reverse` : SQL ou export phpMyAdmin → MCD à valider.
- `references/` : format JSON du MCD, règles de passage, guide de modélisation.
- `assets/` : deux MCD complets d'exemple. `evals/` : quatre scénarios d'évaluation.

## Installer le zip `merise-modeling.zip`

- **Claude.ai** : activez l'exécution de code (Settings > Capabilities), puis **Plugins >
  Add > Upload plugin** et envoyez le zip (ancienne interface : Customize > Skills > + >
  Create skill > Upload a skill).
- **Claude Code** : décompressez le zip dans `~/.claude/skills/` (ou `.claude/skills/` d'un
  projet) pour obtenir `~/.claude/skills/merise-modeling/SKILL.md`. Ou ajoutez le dépôt comme
  marketplace : `/plugin marketplace add JulesROGUE/merise-modeling-skill` puis
  `/plugin install merise-modeling@merise-modeling-skill`.
- **API Claude** : envoyez le dossier décompressé comme skill personnalisé (API Skills) et
  activez l'outil d'exécution de code.

## Tests

17 tests unitaires, validation du format Agent Skills, `claude plugin validate`, et trois essais
de bout en bout par un agent IA (correction de MCD, conception avec historisation,
rétro-conception d'un export phpMyAdmin). Détails dans le README.

Conçu avec l'aide de l'IA. Projet indépendant, non affilié à Anthropic.
