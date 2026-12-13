# MCD JSON format

The input of `scripts/merise.py check | mld | sql | mermaid | all`, and the output of
`reverse --json`.

## Contents
- Top level
- Entities and attributes
- Associations and legs
- Complete example
- Common errors

## Top level

```json
{
  "title": "Gestion des commandes",
  "entities": [ ... ],
  "associations": [ ... ]
}
```

`title` is optional (used as the SQL header). Unknown keys such as `notes` are ignored.

## Entities and attributes

```json
{"name": "CLIENT", "id": ["numClient"],
 "attributes": ["numClient:AUTO", "nomClient:VARCHAR(50)!", "telClient:VARCHAR(20)"]}
```

- `name`: entity name, unique among entities and associations (both can become tables).
  Use ASCII letters, digits and `_` so the SQL needs no quoting.
- `id`: list of identifier attributes (one or more). Every entity needs one; when
  transcribing a student's model that has none, write `"id": []` so `check` reports it.
- `attributes`: every property of the entity, identifier included. Never list a foreign
  key here: links are associations.

Attribute shorthand, as a string:

| Written | Meaning |
|---|---|
| `nomClient` | type `VARCHAR(255)`, NULL allowed |
| `nomClient:VARCHAR(50)` | given type, NULL allowed |
| `nomClient:VARCHAR(50)!` | NOT NULL (identifiers are always NOT NULL) |
| `numClient:AUTO` | auto-increment integer; only on a single-attribute identifier (`AUTO!` is the same) |

Object form, needed for UNIQUE:

```json
{"name": "emailClient", "type": "VARCHAR(100)", "required": true, "unique": true}
```

Types are copied to SQL. Write them for MySQL (`INT`, `VARCHAR(n)`, `DECIMAL(p,s)`, `DATE`,
`DATETIME`, `BOOLEAN`, `TEXT`); `--dialect postgresql` converts `DATETIME`, `DOUBLE`,
`TINYINT`, `INT(11)`, `UNSIGNED` and `ENUM`.

Not expressible in the JSON: CHECK constraints (`dateRetour >= dateEmprunt`), UNIQUE on
several columns, default values, triggers. Write them by hand after the generated script,
mark them as not tested by the script, and list them in the answer.

## Associations and legs

```json
{"name": "CONTENIR",
 "legs": [["COMMANDE", "1,n"], ["PRODUIT", "0,n"]],
 "attributes": ["quantite:INT!"]}
```

- `name`: a verb in Merise (`PASSER`, `CONTENIR`). An association that becomes a table keeps
  this name.
- `legs`: two or more. Short form `["ENTITY", "card"]`, or the object form:

```json
{"entity": "EMPLOYE", "card": "0,n", "role": "chef", "identifying": false, "fk": ["idChef"]}
```

| Key | Use |
|---|---|
| `card` | `0,1`, `1,1`, `0,n` or `1,n` (also accepted: `(1,N)`, `1,*`, `1..n`) |
| `role` | names the keys that reference this entity: `matricule_chef`. Needed on reflexive associations |
| `identifying` | `true` on the (1,1) leg of a weak entity: its key is extended with the parent key (identifiant relatif) |
| `fk` | exact names of the key columns that reference this entity, one per identifier attribute (for example `["client_id"]`) |

`role` and `fk` go on the leg of the **referenced** entity (the one whose identifier is copied).

## Complete example

`assets/example-hotels.json` uses every feature:

- COMPORTER: CHAMBRE (1,1, identifying) to HOTEL (1,n). CHAMBRE's key becomes (numHotel, numChambre).
- ENCADRER: EMPLOYE (0,1) to EMPLOYE (0,n, role "chef"). EMPLOYE gets `#matricule_chef`.
- RESERVER: ternary CLIENT, CHAMBRE, JOUR (all 0,n) with attribute `nbNuits`.

## Common errors

| Message | Fix |
|---|---|
| `invalid cardinality '1'` | write both bounds: `1,1` |
| `identifier X of entity E is not in its attributes` | add X to `attributes` |
| `links unknown entity` | entity names are case-sensitive; check spelling and plural |
| `only a (1,1) leg can be identifying` | each occurrence of a weak entity depends on exactly one occurrence of that parent (an entity may have several identifying legs, one per parent) |
| `'fk' lists 1 names but E has a 2-part identifier` | give one name per identifier attribute |
