# Modeling guide: from business rules to a sound MCD

## Contents
- Reading a statement
- Checks that keep the model normalized
- Dates and history
- Redundant paths
- Ternary or binary?
- Heritage (specialisation)
- Classic mistakes and the check message that reveals them
- Explaining to a student

## Reading a statement

- Nouns that have their own identity and several properties become entities (client,
  commande). Nouns with a single value become properties (ville, couleur), unless the
  statement needs a list of them managed separately (a CATEGORIE chosen from a list).
- Verbs linking two nouns become associations (passer, contenir, appartenir).
- Words like "chaque", "un seul", "au moins un", "plusieurs", "éventuellement" give the
  cardinalities. "Éventuellement" or "peut" = minimum 0; "doit", "obligatoirement" = minimum 1.
- Whatever the statement does not say is an assumption: write it down.

## Checks that keep the model normalized

An MCD that follows these rules gives an MLD in third normal form:

1. Every property is atomic: split `adresse` into `rue`, `codePostal`, `ville` when the
   statement queries them separately; no list in one property (`telephones`).
2. Every property of an entity depends on the whole identifier, and only on it. If
   `libelleCategorie` depends on `codeCategorie` and not on `refProduit`, CATEGORIE is a
   separate entity.
3. A property of an association depends on all its legs together (quantity depends on the
   order AND the product).
4. No derived data: totals, ages, counts are computed by queries.
5. Each property appears once in the whole MCD.

## Dates and history

An association between A and B (all (x,n)) becomes a table whose key is (A, B): the pair
can be stored once. When the statement says the same pair can happen again (a client books
the same room on other dates, a student retakes an exam), choose one of:

- a ternary association with a DATE entity (`JOUR (dateJour)`): key (A, B, date);
- turn the association into an entity with its own identifier (RESERVATION, numReservation),
  linked to A and B by (1,1) legs.

Default: the entity with its own identifier. It allows several occurrences the same day,
gives a simple key to reference later (a penalty, an invoice) and avoids a JOUR table that
only holds dates. Choose the DATE entity when the exercise or the teacher expects it (common
in BTS SIO exam answers), and state its limits: one occurrence per pair and per day, and a
JOUR table often dropped at the physical level. Present the other option in one short
"Variante" paragraph.

`check` warns when an all-(x,n) association carries a date attribute, unless one of its legs
is already a date entity.

## Redundant paths

When an entity reaches another one by two chains of (x,1) legs (STAGE to ENTREPRISE directly
through ACCUEILLIR, and through ENCADRER then TRAVAILLER), `check` warns. Decide with the
statement:

- the two paths always lead to the same occurrence: one association is redundant, remove it
  (keep the direct one only if queries need it, and say why);
- they may differ by design (the company of the internship vs. the company of the tutor):
  keep both and state the business constraint the schema cannot enforce ("the tutor must
  work in the company hosting the internship"), to be checked by the application or a
  trigger.

## Ternary or binary?

Use a ternary association only when the fact needs the three occurrences at once
("an employee uses a skill on a project"). Test: if one leg is (x,1), the third entity is
determined by the two others: there is a functional dependency (CIF) and two binary
associations are clearer. `check` warns in that case.

## Heritage (specialisation)

A parent entity (PERSONNE) and sub-types (ETUDIANT, ENSEIGNANT) sharing its identifier.
The JSON format has no heritage keyword; pick a translation and model it explicitly:

1. One table per sub-type plus the parent (best default). In the JSON, give each sub-type
   its own identifier and link it to the parent with a one-to-one association
   (ETUDIANT 1,1 / PERSONNE 0,1): the script adds a NOT NULL, UNIQUE foreign key. If the
   expected answer makes the sub-type's key equal to the parent's key, say so and adapt
   the generated MLD and SQL by hand: drop the sub-type's own identifier and use the
   foreign key as primary key.
2. Parent only: put the sub-type properties in the parent (nullable) plus a `typePersonne`
   column. Simple, but many NULLs.
3. Sub-types only: copy the parent properties into each sub-type. Use when the parent is
   never queried alone.

Mention the constraints the schema cannot express (partition, exclusion) when the
statement implies them.

## Classic mistakes and the check message that reveals them

| Mistake | `check` message (start) | Fix to explain |
|---|---|---|
| Foreign key drawn in the MCD | `... is the identifier of ...: foreign keys must not appear in the MCD` | Remove it; the association carries the link, the MLD adds `#key` |
| Same property in two entities | `attribute nom appears in ...` | Rename (`nomClient`, `nomFournisseur`) or move it |
| Shared identifier names (`id` everywhere) | `identifier name id is shared by ...` | Accepted, but keys get renamed; prefer `idClient` or set `fk` |
| Derived data | `... looks derived` | Remove; computed by a query (keep a capacity, renamed clearly) |
| Single-bound cardinality | `invalid cardinality '1'` | Write `1,1` |
| Cardinalities written on the wrong side (UML habit) | `cardinalities look inverted` when a foreign key betrays the intent; otherwise none, re-read each leg aloud | "For ONE client, how many orders?" goes next to CLIENT |
| Two chains of links between the same entities | `reaches ... by two paths` | See Redundant paths |
| Attribute on a one-to-many association | `carries attributes but has a (x,1) leg` | Usually belongs to the (1,1) entity |
| Date on a many-to-many association | `carries a date but its key is only ...` | See Dates and history |
| Ternary with a (x,1) leg | `hides a functional dependency (CIF)` | Split into binary associations |
| Entity with no association | `is not linked to any association` | Add the missing link, or drop the entity |
| Entity with no identifier | `has no identifier` | Add a natural key or an `AUTO` number |

## Explaining to a student

- Start with what is correct.
- For each error: the rule it breaks, why it matters (redundancy, impossible data,
  update anomaly), and the corrected fragment.
- Read cardinalities aloud as sentences; it fixes most direction errors.
- Give the corrected MCD and MLD at the end, generated by the script.
