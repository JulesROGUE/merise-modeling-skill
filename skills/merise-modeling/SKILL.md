---
name: merise-modeling
description: Designs and checks relational databases with the French Merise method. Turns business rules (règles de gestion) into a data dictionary, a conceptual data model (MCD) with justified cardinalities, then the logical model (MLD) and a SQL script for MySQL/MariaDB, PostgreSQL or SQLite; reverse-engineers an existing SQL schema or phpMyAdmin dump into an MLD and MCD; reviews a student's MCD/MLD and explains the mistakes. Bundles a dependency-free Python script that validates the MCD, applies the MCD-to-MLD mapping rules (règles de passage), tests the SQL in SQLite and draws a Mermaid ER diagram. Use when the user mentions Merise, MCD, MLD, MPD, modèle conceptuel or logique de données, dictionnaire des données, règles de gestion, cardinalités, entité-association, identifiant relatif, BTS SIO or a database exercise, or asks to design a schema from a specification (cahier des charges), turn an MCD into SQL, or rebuild an MCD from SQL.
license: MIT
---

# Merise modeling

Design, convert and review relational databases with Merise. The deterministic work
(validation, mapping rules, SQL, diagram) is done by `scripts/merise.py` (Python 3.8+,
standard library only). Your job is the analysis: business rules, entities, cardinalities,
and explaining choices.

Answer in the user's language (usually French for Merise) and keep Merise terms in French:
entité, association, cardinalité, identifiant, règle de gestion, MCD, MLD.

Paths in this file are relative to the skill folder. Write `mcd.json` in your working folder
and call the script by its full path: `python3 <skill-folder>/scripts/merise.py check mcd.json`.

## Pick the workflow

| The user gives you | Workflow |
|---|---|
| A specification, business rules or an exercise statement | A. Design |
| An MCD (text, image, Looping/JMerise screenshot) to convert | A, from step 5 |
| A SQL script or a phpMyAdmin/mysqldump export | B. Reverse-engineer |
| Their own MCD or MLD to check or correct | C. Review |

## A. Design from business rules

Copy this checklist into your answer and tick it as you go:

```
Merise progress:
- [ ] 1. Business rules numbered RG1..RGn
- [ ] 2. Data dictionary
- [ ] 3. Entities and identifiers
- [ ] 4. Associations and cardinalities, each justified by a rule
- [ ] 5. mcd.json written, `check` returns 0 errors
- [ ] 6. MLD, SQL (verified) and diagram generated with `all`
- [ ] 7. Answer written with the output template
```

**1. Business rules.** Rewrite the statement as short numbered rules (RG1, RG2...), one fact
each: "RG3 - Une commande est passée par un seul client." When a rule needed for a
cardinality is missing, state the assumption you make ("Hypothèse : un produit peut n'avoir
jamais été commandé") instead of silently choosing.

**2. Data dictionary.** One row per elementary property: code, meaning, type, size, notes.
Remove derived data (totals, ages, counts) and say they are computed by queries.
Give every property a unique name (`nomClient`, `nomFournisseur`, not `nom` twice).

**3. Entities.** Group properties by the object they describe. Each entity needs an
identifier; use an `AUTO` number when no natural key is stable.

**4. Associations and cardinalities.** For each leg ask: *for one occurrence of this entity,
how many times can it take part in the association, at least and at most?* Write the answer
next to that entity: "Un client passe 0 à n commandes" gives CLIENT (0,n); "une commande est
passée par 1 et 1 seul client" gives COMMANDE (1,1). Cite the rule for every cardinality.
Put an attribute on an association only when it depends on all its legs (quantity of a
product in an order). For non-obvious cases (dates, history, ternary, heritage) read
[references/modeling-guide.md](references/modeling-guide.md).

**5. Write the MCD as JSON** in the format of
[references/mcd-format.md](references/mcd-format.md) (the examples in `assets/` are a
starting point), then run:

```bash
python3 scripts/merise.py check mcd.json
```

Fix every ERROR and rerun until it prints 0 errors. Treat each WARNING as a question:
fix it, or keep it and explain why in your answer.

**6. Generate the rest:**

```bash
python3 scripts/merise.py all mcd.json --dialect mysql --lang fr   # or postgresql, sqlite; --lang en
```

This prints the check, the MLD, the SQL script, an SQLite execution test and a Mermaid
diagram. Exit code 1 means the SQL test failed: read the message, fix the JSON, rerun.
Default to `mysql` (MariaDB/phpMyAdmin) unless the user names another database.
The mapping rules applied are in [references/mapping-rules.md](references/mapping-rules.md);
use them to explain the MLD, not to redo it by hand.

**7. Answer** with the output template below.

## B. Reverse-engineer SQL

```bash
python3 scripts/merise.py reverse schema.sql             # readable MCD + MLD + points to review
python3 scripts/merise.py reverse schema.sql --json > mcd.json
```

Then edit `mcd.json`:

1. Rename the generated associations (`COMMANDE_CLIENT`) with verbs (`PASSER`).
2. Confirm each minimum cardinality (0 or 1 cannot be read from SQL) and resolve every
   "To review" note (history keys, details the MCD cannot hold).
3. Keep the physical table and column names when the MCD documents an existing database, and
   say so; rename in Merise style (`nomAdherent`) only if the user wants a teaching model.
4. Run `check`, then `all --lang fr` and compare the regenerated MLD with the dump table by
   table (columns, keys, foreign keys). Composite keys follow the order of the associations
   in the JSON; reorder the associations if the column order matters.

Answer with the output template, without the SQL section unless asked: business rules
deduced from the schema, assumptions (minimum cardinalities, meaning of NULL columns), the
MCD, the regenerated MLD and the result of the comparison.

## C. Review a student's MCD or MLD

1. Transcribe their model into `mcd.json` exactly as drawn, mistakes included:
   - keep a foreign-key attribute where they wrote it, and a one-bound cardinality as `"1"`;
   - an entity without identifier gets `"id": []`;
   - identifiers not marked in a text MCD: take the first attribute and say so;
   - an MLD is turned back into an MCD first: one entity per table, one association per
     foreign key.
2. Run `check`. Each message maps to a classic mistake explained in
   [references/modeling-guide.md](references/modeling-guide.md) (foreign key in the MCD,
   inverted cardinalities, duplicated property, derived data, redundant path...). Ignore the
   INFO about missing types: students rarely type attributes.
3. Write the corrected `mcd.json`, run `check` until 0 errors, then `all --lang fr` (or `mld`).
   If they gave an MLD, compare it with the generated one line by line.
4. Answer in this order: what is right; each mistake, most serious first, with the rule it
   breaks, why it matters and the fix; the corrected business rules and assumptions (only
   those that changed); the corrected MCD (associations table with cardinalities and the rule
   behind each, plus the Mermaid diagram); the MLD. Add SQL only if asked. Be encouraging
   and precise; do not just paste the solution.

## Script reference

| Command | Purpose |
|---|---|
| `check MCD.json` | Validate; exit 1 on errors |
| `mld MCD.json [--style text\|html] [--lang fr]` | MLD: `[x]` primary key, `#x` foreign key (`html` underlines keys) |
| `sql MCD.json [--dialect mysql\|postgresql\|sqlite] [--verify] [--drop]` | CREATE TABLE script, tables in dependency order; `--drop` makes it re-runnable |
| `mermaid MCD.json` | Mermaid `erDiagram`, cardinalities converted to crow's foot |
| `all MCD.json [--dialect ...] [--lang fr]` | Everything above as Markdown (`--lang fr`: French headings and notation) |
| `reverse SCHEMA.sql [--json]` | SQL to MCD (CREATE TABLE, ALTER TABLE ADD ..., MODIFY ... AUTO_INCREMENT) |

Exit codes: 0 OK, 1 model errors or failed SQL test, 2 unreadable input (message on stderr).

Merise writes a cardinality next to the entity it describes; crow's foot (Mermaid, UML)
draws it at the opposite end. Never convert by hand: use `mermaid`, which also writes the
Merise cardinalities in each link label, for example `PASSER (0,n / 1,1)` (left entity first).
Script messages are in English: translate them for the user.

## Output template

Adapt headings to the user's language; keep this order.

````markdown
### Règles de gestion
RG1 - ...
Hypothèses : ...

### Dictionnaire des données
| Code | Signification | Type | Remarque |
|---|---|---|---|

### Choix de modélisation (only when there was a real choice: history, ternary, heritage)
The option kept, why, and the alternative in one short paragraph.

### MCD
- Entités : CLIENT ([numClient], nomClient, ...)
- Associations : PASSER - CLIENT (0,n) / COMMANDE (1,1) - RG3
```mermaid
(output of the mermaid command)
```
(The Mermaid diagram has no association ovals: for a graded copy, tell the student to redraw
the MCD in their Merise tool, e.g. Looping, JMerise or Mocodo, with the cardinalities above.)

### MLD
(output of the mld command)

### Script SQL (MySQL)
```sql
(output of the sql command)
```
Vérification : (verification line printed by `all`)

### Contraintes non garanties par le schéma
Business rules the tables cannot enforce (one active loan per document, a tutor from the
internship's company...), to be handled by the application or a trigger. Hand-written
CHECK constraints go here too, marked as not tested.
````

If the user's teacher uses another notation (underlined keys, `FK` suffix, plural table
names), follow it and say so.

## Examples

**Example 1 - design**

Input: "Un client passe des commandes. Une commande concerne un ou plusieurs produits, avec
une quantité. Chaque produit appartient à une catégorie."

Rules: RG1 un client passe 0..n commandes, RG2 une commande est passée par un seul client,
RG3 une commande contient 1..n produits, RG4 un produit figure dans 0..n commandes,
RG5 un produit appartient à une seule catégorie. `assets/example-orders.json` encodes it;
`all` gives:

```text
CLIENT ([numClient], nomClient, prenomClient, emailClient (unique))
COMMANDE ([numCommande], dateCommande, #numClient)
PRODUIT ([refProduit], libelleProduit, prixUnitaire, #codeCategorie)
CATEGORIE ([codeCategorie], libelleCategorie)
CONTENIR ([#numCommande], [#refProduit], quantite)
Verification: OK: 5 tables and 4 foreign keys created in an in-memory SQLite database
```

**Example 2 - review**

Input: a student's entity `FACTURE (numFacture, dateFacture, numClient, montantTotal)`
linked to CLIENT by RECEVOIR.

`check` output:

```text
WARNING: FACTURE.numClient is the identifier of CLIENT: foreign keys must not appear in the MCD, ...
INFO: attribute FACTURE.montantTotal looks derived (count, total, average): if it is computed ...
```

Answer: remove `numClient` from FACTURE (the association RECEVOIR already carries the link
and the MLD adds `#numClient`), drop `montantTotal` (sum of the invoice lines), then show the
corrected MCD and MLD.

**Example 3 - reverse**

Input: a phpMyAdmin export where `exemplaire` has `PRIMARY KEY (isbn, num_exemplaire)` and
`isbn` references `livre`. `reverse` reports EXEMPLAIRE as an entity with a relative
identifier (`identifying` (1,1) leg towards LIVRE) and asks to confirm LIVRE's minimum
cardinality.

## Files

- [references/mcd-format.md](references/mcd-format.md): JSON format of `mcd.json`
- [references/mapping-rules.md](references/mapping-rules.md): MCD to MLD rules and how `reverse` reads SQL
- [references/modeling-guide.md](references/modeling-guide.md): from rules to MCD, normal forms, history, ternary, heritage, classic mistakes
- `assets/example-orders.json`, `assets/example-hotels.json`: complete MCDs (relative identifier, reflexive and ternary associations)
