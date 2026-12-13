<p align="center">
  <img src="docs/banner.png" alt="merise-modeling : du cahier des charges au script SQL, MCD, MLD et SQL vérifiés et expliqués" width="100%">
</p>

<p align="center">
  <a href="https://github.com/JulesROGUE/merise-modeling-skill/releases/latest"><img src="https://img.shields.io/github/v/release/JulesROGUE/merise-modeling-skill?label=version&color=127b7a" alt="Version"></a>
  <img src="https://img.shields.io/badge/Agent%20Skill-Claude%20%C2%B7%20Claude%20Code-6750A4" alt="Agent Skill">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-f2a541" alt="Licence MIT"></a>
</p>

<p align="center"><b>Un skill pour que l'IA fasse du Merise juste : règles de gestion, MCD, MLD et script SQL vérifiés par un script, et l'inverse depuis un export SQL.</b></p>

<p align="center"><a href="https://github.com/JulesROGUE/merise-modeling-skill/releases/latest"><b>⬇️ Télécharger le skill</b></a></p>

---

## Pourquoi ce skill

Merise reste la méthode de conception de bases de données enseignée en France (BTS SIO SLAM,
BUT informatique) et utilisée dans beaucoup d'équipes francophones. Les outils dédiés sont
toujours vivants : [Mocodo](https://github.com/laowantong/mocodo) a été mis à jour en
décembre 2026 et propose déjà de générer des prompts pour les IA, et
[Merisio](https://achrafsoltani.github.io/Merisio/) est un nouvel outil Merise en Python.

Côté assistants IA, les annuaires de skills proposent beaucoup de skills génériques de
« data modeling » et de diagrammes entité-association, mais je n'ai trouvé **aucun skill dédié
aux règles Merise** : cardinalités écrites du côté de l'entité, règles de passage MCD → MLD,
identifiant relatif, historisation. Les sujets que j'ai étudiés avant de choisir (détection de
tests truqués par les agents, audit RGAA, facture électronique Factur-X, bugs de fuseaux
horaires, audit i18n) ont déjà leurs skills ; celui-ci comble un vrai manque.

Le risque est connu de tous les profs de BTS SIO : clé étrangère dessinée dans le MCD,
cardinalités inversées par habitude UML, donnée calculée, date posée sur une association n-n
qui empêche de réemprunter un livre. Une IA peut faire les mêmes erreurs qu'un étudiant. Le
skill lui fait donc **valider le modèle avec un script déterministe** avant de produire le MLD
et le SQL, puis exécuter ce SQL dans une base de test.

## Ce que fait le skill

| Vous donnez | Le skill produit |
|---|---|
| Un énoncé, un cahier des charges | Règles de gestion numérotées et hypothèses, dictionnaire des données, MCD avec chaque cardinalité justifiée, MLD, script SQL testé, diagramme |
| Un MCD (texte, capture) | Le MLD et le script SQL MySQL/MariaDB, PostgreSQL ou SQLite |
| Un script SQL ou un export phpMyAdmin | Le MCD reconstitué, avec la liste de ce que le SQL ne dit pas (cardinalités minimales, noms d'associations) |
| Le MCD ou le MLD d'un étudiant | Ce qui est juste, chaque erreur avec la règle enfreinte, puis la version corrigée |

Le cœur est `scripts/merise.py` (Python 3.8+, bibliothèque standard uniquement, sans réseau) :

| Commande | Rôle |
|---|---|
| `check mcd.json` | Valide le MCD : identifiants, cardinalités, clé étrangère dans le MCD, cardinalités inversées, propriété en double, donnée dérivée, date sur une association n-n, chemin redondant, mot réservé SQL… |
| `mld mcd.json` | Applique les règles de passage : `[x]` clé primaire, `#x` clé étrangère |
| `sql mcd.json --dialect mysql\|postgresql\|sqlite --verify` | Script CREATE TABLE dans l'ordre des dépendances, testé dans une base SQLite en mémoire |
| `mermaid mcd.json` | Diagramme Mermaid, cardinalités converties en « pattes de corbeau » (Merise les écrit de l'autre côté) |
| `all mcd.json --lang fr` | Tout cela en Markdown, titres en français |
| `reverse schema.sql --json` | SQL → MCD (CREATE TABLE, ALTER TABLE ADD…, MODIFY … AUTO_INCREMENT des exports phpMyAdmin) |

Le `SKILL.md` décrit trois méthodes pas à pas avec une checklist (concevoir, rétro-concevoir,
corriger), une boucle de vérification (`check` → corriger → `check`) et un modèle de réponse.
Les détails sont dans `references/` : format JSON du MCD, règles de passage, guide de
modélisation (normalisation, historisation, ternaires, héritage, erreurs classiques).

## Exemple

> **Demande :** « Un client passe des commandes. Une commande concerne un ou plusieurs
> produits, avec une quantité. Chaque produit appartient à une catégorie. Fais-moi le MCD,
> le MLD et le script MySQL. »

Le skill écrit les règles de gestion (RG1 « un client passe 0 à n commandes »…), le MCD en
JSON (voir [`assets/example-orders.json`](skills/merise-modeling/assets/example-orders.json)),
lance `check` puis `all`, et répond notamment :

```text
CLIENT ([numClient], nomClient, prenomClient, emailClient (unique))
COMMANDE ([numCommande], dateCommande, #numClient)
PRODUIT ([refProduit], libelleProduit, prixUnitaire, #codeCategorie)
CATEGORIE ([codeCategorie], libelleCategorie)
CONTENIR ([#numCommande], [#refProduit], quantite)

Test du script: OK : 5 tables et 4 clés étrangères créées dans une base SQLite en mémoire
```

```mermaid
erDiagram
    CLIENT ||--o{ COMMANDE : "PASSER (0,n / 1,1)"
    COMMANDE ||--|{ CONTENIR : "CONTENIR (1,n)"
    PRODUIT ||--o{ CONTENIR : "CONTENIR (0,n)"
    PRODUIT }o--|| CATEGORIE : "APPARTENIR (1,1 / 0,n)"
```

Et sur un MCD d'étudiant contenant `STAGE (numStage, dateDebut, numEtudiant)` :

```text
WARNING: STAGE.numEtudiant is the identifier of ETUDIANT: foreign keys must not appear in the MCD, ...
WARNING: association EFFECTUER: cardinalities look inverted. ...
INFO: attribute ENTREPRISE.nbStagiaires looks derived (count, total, average): ...
```

Le skill traduit ces messages et explique chaque correction à l'étudiant.

## Installation

### Claude.ai (web et application de bureau)

1. Téléchargez `merise-modeling.zip` depuis la [dernière release](https://github.com/JulesROGUE/merise-modeling-skill/releases/latest).
2. Vérifiez que l'exécution de code est activée : **Settings > Capabilities**, option
   « Code execution and file creation » (« Create and edit files » dans la nouvelle interface).
   Sur Team et Enterprise, c'est l'administrateur qui l'active.
3. Cliquez sur **Plugins** dans la barre latérale (ou allez sur claude.ai/plugins), puis
   **Add > Upload plugin**, et envoyez le zip. Dans l'ancienne interface :
   **Customize > Skills**, bouton **+**, **Create skill > Upload a skill**.

### Claude Code

Copie directe du dossier (skill personnel, ou `.claude/skills/` pour un seul projet) :

```bash
git clone https://github.com/JulesROGUE/merise-modeling-skill.git
cp -r merise-modeling-skill/skills/merise-modeling ~/.claude/skills/
```

Ou comme plugin, depuis une session Claude Code :

```text
/plugin marketplace add JulesROGUE/merise-modeling-skill
/plugin install merise-modeling@merise-modeling-skill
```

(Équivalent en ligne de commande : `claude plugin marketplace add JulesROGUE/merise-modeling-skill`
puis `claude plugin install merise-modeling@merise-modeling-skill`.)

### API Claude

L'API Skills n'est plus en bêta. Envoyez le dossier `skills/merise-modeling` comme skill
personnalisé (SDK : `files_from_dir("skills/merise-modeling")`), puis utilisez-le dans une
requête Messages avec l'outil d'exécution de code :

```python
response = client.messages.create(
    model="claude-opus-5-5",
    max_tokens=4096,
    container={"skills": [{"type": "custom", "skill_id": "skill_...", "version": "latest"}]},
    tools=[{"type": "code_execution_20250825", "name": "code_execution"}],
    messages=[{"role": "user", "content": "Fais le MCD et le MLD de ce cas : ..."}],
)
```

Voir le [guide des skills de l'API](https://platform.claude.com/docs/en/build-with-claude/skills-guide).

## Structure

```text
merise-modeling-skill/
├── .claude-plugin/
│   ├── marketplace.json        # marketplace de plugins Claude Code
│   └── plugin.json
├── skills/merise-modeling/     # le skill (contenu du zip)
│   ├── SKILL.md
│   ├── scripts/merise.py       # check, mld, sql, mermaid, all, reverse
│   ├── references/
│   │   ├── mcd-format.md       # format JSON du MCD
│   │   ├── mapping-rules.md    # règles de passage MCD → MLD et lecture du SQL
│   │   └── modeling-guide.md   # normalisation, historisation, héritage, erreurs classiques
│   ├── assets/                 # deux MCD complets d'exemple
│   └── evals/                  # 4 scénarios d'évaluation + fichiers
├── tests/
│   ├── validate_skill.py       # règles du format Agent Skills
│   └── test_merise.py          # tests unitaires du script
├── docs/                       # bannière et icône
├── RELEASE_NOTES.md
└── LICENSE
```

## Comment il a été testé

- **Format** : `tests/validate_skill.py` vérifie le frontmatter (nom, description de 939
  caractères sur 1024, troisième personne, pas de balise XML), la longueur du corps
  (moins de 500 lignes) et que chaque lien interne du `SKILL.md` pointe vers un fichier
  existant. `claude plugin validate .` passe sur le dépôt, et une installation locale
  (`claude plugin marketplace add` puis `claude plugin install`) détecte bien le skill.
- **Script** : 17 tests unitaires (`python3 -m unittest discover -s tests`) couvrent les règles
  de passage (1-n, n-n, 1-1, identifiant relatif, réflexive, ternaire), l'exécution du SQL
  généré dans SQLite, l'inversion des cardinalités dans Mermaid, les erreurs classiques, les
  entrées invalides (code de sortie 2) et la rétro-conception (aller-retour MCD → SQL → MCD,
  export phpMyAdmin). Les diagrammes Mermaid générés ont été rendus avec mermaid-cli.
- **Essais de bout en bout** : un agent IA qui ne recevait que le dossier du skill et une
  demande d'utilisateur a traité trois scénarios des evals :
  1. correction d'un MCD d'étudiant : erreurs trouvées ; ses retours ont ajouté la détection
     des cardinalités inversées, des chemins redondants et des données « nb… », et précisé la
     méthode de correction ;
  2. conception d'une médiathèque avec réemprunt : piège de l'historisation évité, SQL testé ;
     ses retours ont corrigé un faux positif et ajouté `--drop`, `--lang fr` complet et
     l'affichage des contraintes UNIQUE ;
  3. rétro-conception d'un export phpMyAdmin : MCD reconstitué puis vérifié (mêmes tables et
     clés étrangères que le dump) ; ses retours ont corrigé un vrai bug (un type `ENUM` cassait
     le diagramme Mermaid) et ajouté le signalement des dates dans les clés et des `DEFAULT`
     ou `COMMENT` que le MCD ne peut pas garder.

Ces tests vérifient le comportement du skill sur ces cas ; ils ne remplacent pas la relecture
d'un enseignant sur un sujet d'examen.

## Sources

- Documentation Agent Skills : [bonnes pratiques](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices), [spécification agentskills.io](https://agentskills.io/specification), [skills dans l'API](https://platform.claude.com/docs/en/build-with-claude/skills-guide), [utiliser les skills dans Claude](https://support.claude.com/en/articles/12512180-use-skills-in-claude), [créer une marketplace de plugins](https://code.claude.com/docs/en/plugin-marketplaces), [référence marketplace.json](https://code.claude.com/docs/en/plugins/marketplace-reference)
- Outils Merise : [Mocodo](https://github.com/laowantong/mocodo), [Merisio](https://achrafsoltani.github.io/Merisio/)
- Skills existants consultés pour éviter les doublons : [annuaire skills.sh (RGAA, etalab-ia)](https://www.skills.sh/etalab-ia/skills/rgaa), [Test Tamper Detector](https://www.agensi.io/skills/test-tamper-detector-catch-agents-gaming-your-tests), [nex-einvoice-fr](https://tessl.io/registry/skills/github/NexaiGuy/nex-ai-skills/nex-einvoice-fr), [skills de modélisation de données génériques](https://claudemarketplaces.com/plugins/xemiq-agent-skills/db-design)
- Tendances des skills en décembre 2026 : [stackpicks.dev](https://stackpicks.dev/blog/best-new-agent-skills-december-2026)

## Licence

[MIT](LICENSE) © Jules ROGUE.

Ce skill a été conçu avec l'aide de l'IA (Claude) puis testé comme décrit ci-dessus. Ce projet
indépendant n'est pas affilié à Anthropic.

---

## In English

**merise-modeling** is an Agent Skill that teaches Claude the French Merise database design
method: from business rules to a conceptual model (MCD) with justified cardinalities, then the
logical model (MLD) and a SQL script for MySQL/MariaDB, PostgreSQL or SQLite. It can also
rebuild an MCD from a SQL schema or phpMyAdmin export, and review a student's model. A
dependency-free Python script validates the model (foreign keys drawn in the MCD, inverted
cardinalities, derived data, history pitfalls, redundant paths), applies the mapping rules,
runs the SQL in an in-memory SQLite database and draws a Mermaid diagram. Install it by
uploading the release zip in Claude, by copying `skills/merise-modeling` to
`~/.claude/skills/`, or with `/plugin marketplace add JulesROGUE/merise-modeling-skill`.
MIT licensed, built with AI assistance, not affiliated with Anthropic.
