#!/usr/bin/env python3
"""merise.py - Merise toolkit: validate a conceptual data model (MCD), derive the
logical model (MLD), SQL DDL and a Mermaid ER diagram, or reverse-engineer
CREATE TABLE statements back into an MCD.

Standard library only (Python 3.8+). No network access.

Commands:
  check   MCD.json                                 validate the MCD (exit 1 if errors)
  mld     MCD.json [--style text|html] [--lang fr] relational schema in Merise notation
  sql     MCD.json [--dialect D] [--verify] [--drop] CREATE TABLE script (mysql, postgresql, sqlite)
  mermaid MCD.json                                 Mermaid erDiagram of the MCD
  all     MCD.json [--dialect D] [--lang fr]       check + MLD + SQL (verified) + Mermaid as Markdown
  reverse SCHEMA.sql [--json]                      rebuild the MLD and an MCD from SQL DDL

Exit codes: 0 = OK, 1 = model errors (or SQL verification failed), 2 = bad input/usage.
"""
import argparse
import json
import re
import sqlite3
import sys
from collections import OrderedDict

# Type used when an attribute has no type. VARCHAR(255) is accepted by MySQL,
# PostgreSQL and SQLite alike, so the generated script always runs.
DEFAULT_TYPE = "VARCHAR(255)"
# MySQL and PostgreSQL both cap identifiers around 63-64 characters.
MAX_IDENT = 60
STANDARD_CARDS = ("0,1", "1,1", "0,n", "1,n")
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# Attribute names that usually hold derived data, which Merise keeps out of the MCD.
COMPUTED_RE = re.compile(r"^(?:[Tt]otal|[Mm]ontant_?[Tt]otal|[Mm]oyenne|[Ss]omme|[Aa]ge$|[Nn]b_?[A-Z_]|"
                         r"[Nn]ombre_?[A-Z_]|sum_|count_|avg_)|[Tt]otale?$")
# Words reserved by MySQL 8 or PostgreSQL that are tempting as table or column names.
RESERVED = {"ADD", "ALL", "ALTER", "AND", "AS", "ASC", "BETWEEN", "BY", "CASE", "CHECK", "COLUMN", "CONDITION",
            "CONSTRAINT", "CREATE", "CROSS", "CURRENT_DATE", "CURRENT_USER", "DEFAULT", "DELETE", "DESC",
            "DISTINCT", "DROP", "ELSE", "EXISTS", "FALSE", "FETCH", "FOR", "FOREIGN", "FROM", "FUNCTION", "GRANT",
            "GROUP", "GROUPS", "HAVING", "IN", "INDEX", "INNER", "INSERT", "INTERVAL", "INTO", "IS", "JOIN", "KEY",
            "KEYS", "LEFT", "LIKE", "LIMIT", "LOCK", "MATCH", "NATURAL", "NOT", "NULL", "OFFSET", "ON", "OR",
            "ORDER", "OUTER", "PRIMARY", "RANGE", "RANK", "READ", "REFERENCES", "RIGHT", "ROW", "ROWS", "SELECT",
            "SET", "SHOW", "TABLE", "THEN", "TO", "TRUE", "UNION", "UNIQUE", "UPDATE", "USAGE", "USER", "USING",
            "VALUES", "WHEN", "WHERE", "WITH", "WINDOW"}
DATE_RE = re.compile(r"^(date|jour|heure|time)|(date|datetime|timestamp)$", re.I)


class InputError(Exception):
    """Unusable input: missing file, invalid JSON, wrong structure."""


# --------------------------------------------------------------------------- MCD loading

def norm_card(raw):
    """Return (normalized_card, problem). normalized is None when unusable."""
    s = str(raw).strip().lower()
    s = s.replace(" ", "").replace("(", "").replace(")", "").replace("*", "n").replace(";", ",").replace("..", ",")
    if s in STANDARD_CARDS:
        return s, None
    m = re.fullmatch(r"(\d+),(\d+|n)", s)
    if m:
        lo, hi = m.group(1), m.group(2)
        if hi != "n" and int(hi) < int(lo):
            return None, "max is lower than min in '%s'" % raw
        if hi != "n" and int(hi) == 0:
            return None, "max cardinality 0 in '%s' makes the link useless" % raw
        return s, "non-standard cardinality '%s' (Merise normally uses 0,1 1,1 0,n 1,n)" % raw
    return None, "invalid cardinality '%s' (expected 0,1 1,1 0,n or 1,n)" % raw


def card_min(card):
    return int(card.split(",")[0])


def max_is_one(card):
    hi = card.split(",")[1]
    return hi != "n" and int(hi) <= 1


def parse_attr(spec, where):
    if isinstance(spec, str):
        s = spec.strip()
        required = s.endswith("!")
        if required:
            s = s[:-1].rstrip()
        if ":" in s:
            name, typ = s.split(":", 1)
            name, typ = name.strip(), typ.strip() or None
        else:
            name, typ = s, None
        return {"name": name, "type": typ, "required": required, "unique": False}
    if isinstance(spec, dict):
        if "name" not in spec:
            raise InputError("%s: attribute object needs a 'name'" % where)
        return {"name": str(spec["name"]).strip(), "type": spec.get("type"),
                "required": bool(spec.get("required", False)), "unique": bool(spec.get("unique", False))}
    raise InputError("%s: attribute must be a string like 'name:TYPE' or an object" % where)


def parse_leg(spec, where):
    if isinstance(spec, (list, tuple)) and len(spec) == 2:
        return {"entity": str(spec[0]).strip(), "card_raw": spec[1], "card": norm_card(spec[1])[0],
                "role": None, "identifying": False, "fk": None}
    if isinstance(spec, dict) and "entity" in spec and "card" in spec:
        fk = spec.get("fk")
        if fk is not None and not (isinstance(fk, list) and all(isinstance(x, str) for x in fk)):
            raise InputError("%s: 'fk' must be a list of column names" % where)
        return {"entity": str(spec["entity"]).strip(), "card_raw": spec["card"], "card": norm_card(spec["card"])[0],
                "role": spec.get("role"), "identifying": bool(spec.get("identifying", False)), "fk": fk}
    raise InputError("%s: a leg must be [\"ENTITY\", \"0,n\"] or {\"entity\": ..., \"card\": ...}" % where)


def load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        raise InputError("file not found: %s" % path)
    except OSError as exc:
        raise InputError("cannot read %s: %s" % (path, exc))
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError("%s: invalid JSON at line %d, column %d: %s" % (path, exc.lineno, exc.colno, exc.msg))


def build_model(data):
    if not isinstance(data, dict) or not isinstance(data.get("entities"), list):
        raise InputError("the MCD must be a JSON object with an 'entities' list (see references/mcd-format.md)")
    model = {"title": data.get("title", "MCD"), "entities": [], "associations": []}
    for i, e in enumerate(data["entities"]):
        where = "entities[%d]" % i
        if not isinstance(e, dict) or "name" not in e:
            raise InputError("%s: each entity needs a 'name'" % where)
        ident = e.get("id", [])
        if isinstance(ident, str):
            ident = [ident]
        attrs = [parse_attr(a, "%s.attributes[%d]" % (where, j)) for j, a in enumerate(e.get("attributes", []))]
        model["entities"].append({"name": str(e["name"]).strip(), "id": [str(x).strip() for x in ident], "attrs": attrs})
    assocs = data.get("associations", [])
    if not isinstance(assocs, list):
        raise InputError("'associations' must be a list")
    for i, a in enumerate(assocs):
        where = "associations[%d]" % i
        if not isinstance(a, dict) or "name" not in a or not isinstance(a.get("legs"), list):
            raise InputError("%s: each association needs a 'name' and a 'legs' list" % where)
        legs = [parse_leg(l, "%s.legs[%d]" % (where, j)) for j, l in enumerate(a["legs"])]
        attrs = [parse_attr(x, "%s.attributes[%d]" % (where, j)) for j, x in enumerate(a.get("attributes", []))]
        model["associations"].append({"name": str(a["name"]).strip(), "legs": legs, "attrs": attrs})
    return model


# --------------------------------------------------------------------------- validation

def is_date_entity(entity):
    """A DATE/JOUR entity used to historize an association: identified only by a date."""
    attrs = {x["name"]: x for x in entity["attrs"]}
    return len(entity["id"]) == 1 and entity["id"][0] in attrs and (
        DATE_RE.search(entity["id"][0]) or DATE_RE.search(attrs[entity["id"][0]]["type"] or ""))


def validate(model):
    """Return a list of (level, message); level is ERROR, WARNING or INFO."""
    issues = []
    err = lambda m: issues.append(("ERROR", m))
    warn = lambda m: issues.append(("WARNING", m))
    info = lambda m: issues.append(("INFO", m))

    ents = OrderedDict()
    for e in model["entities"]:
        if e["name"] in ents:
            err("entity %s is declared twice" % e["name"])
        ents[e["name"]] = e
    names_seen = set(ents)
    for a in model["associations"]:
        if a["name"] in names_seen:
            err("name %s is used twice (entities and associations become tables, names must be unique)" % a["name"])
        names_seen.add(a["name"])
    all_names = set(names_seen) | {x["name"] for e in ents.values() for x in e["attrs"]} | \
        {x["name"] for a in model["associations"] for x in a["attrs"]}
    for n in sorted(all_names):
        if n.upper() in RESERVED:
            warn("'%s' is a reserved SQL word in MySQL or PostgreSQL; rename it (a more specific name or a suffix)" % n)
    for n in names_seen:
        if not IDENT_RE.match(n):
            warn("name '%s' is not a plain ASCII identifier; SQL will need quoting (prefer letters, digits, _)" % n)

    owner = {}  # attribute name -> list of owners (Merise: a property appears once)
    untyped = 0
    id_names = {}
    for e in ents.values():
        names = [x["name"] for x in e["attrs"]]
        for dup in sorted({n for n in names if names.count(n) > 1}):
            err("entity %s declares attribute %s twice" % (e["name"], dup))
        if not e["id"]:
            err("entity %s has no identifier ('id'); every entity needs one" % e["name"])
        for i in e["id"]:
            if i not in names:
                err("identifier %s of entity %s is not in its attributes" % (i, e["name"]))
            id_names.setdefault(i, e["name"])
        if e["attrs"] and len(e["attrs"]) == len(e["id"]) and not is_date_entity(e):
            info("entity %s only holds its identifier; check it is a real business object" % e["name"])
        for x in e["attrs"]:
            owner.setdefault(x["name"], []).append(e["name"])
            if not IDENT_RE.match(x["name"]):
                warn("attribute '%s' of %s is not a plain ASCII identifier" % (x["name"], e["name"]))
            if x["type"] is None:
                untyped += 1
            if COMPUTED_RE.match(x["name"]):
                info("attribute %s.%s looks derived (count, total, average): if it is computed from other data, "
                     "remove it from the MCD; if it is a fixed value such as a capacity, keep it with a clear name"
                     % (e["name"], x["name"]))
            if x["type"] and x["type"].upper() == "AUTO" and (x["name"] not in e["id"] or len(e["id"]) != 1):
                warn("%s.%s is AUTO but is not the single identifier; it will be a plain INT" % (e["name"], x["name"]))
    for a in model["associations"]:
        for x in a["attrs"]:
            owner.setdefault(x["name"], []).append(a["name"])
            if x["type"] is None:
                untyped += 1

    # Foreign keys written into the MCD: the most common modelling mistake.
    for e in ents.values():
        for x in e["attrs"]:
            other = id_names.get(x["name"])
            if other and other != e["name"] and x["name"] not in e["id"]:
                warn("%s.%s is the identifier of %s: foreign keys must not appear in the MCD, "
                     "draw an association instead (the MLD adds the key)" % (e["name"], x["name"], other))
    for name, owners in sorted(owner.items()):
        if len(owners) > 1 and name in id_names:
            if all(name in ents[o]["id"] for o in owners if o in ents):
                info("identifier name %s is shared by %s; keys will be renamed in the MLD, prefer distinct names "
                     "(e.g. %s%s) or set 'fk' on the legs" % (name, ", ".join(owners), name, owners[0].capitalize()))
        elif len(owners) > 1:
            warn("attribute %s appears in %s; Merise expects each property once "
                 "(rename it, e.g. %s%s)" % (name, ", ".join(owners), name, owners[0].capitalize()))

    linked = set()
    for a in model["associations"]:
        legs = a["legs"]
        if len(legs) < 2:
            err("association %s needs at least 2 legs" % a["name"])
        cards = []
        for l in legs:
            if l["entity"] not in ents:
                err("association %s links unknown entity %s" % (a["name"], l["entity"]))
            linked.add(l["entity"])
            card, problem = norm_card(l["card_raw"])
            l["card"] = card
            if card is None:
                err("association %s, leg %s: %s" % (a["name"], l["entity"], problem))
            elif problem:
                warn("association %s, leg %s: %s" % (a["name"], l["entity"], problem))
            cards.append(card)
            if l["identifying"] and card != "1,1":
                err("association %s: only a (1,1) leg can be identifying (relative identifier), %s has %s"
                    % (a["name"], l["entity"], l["card_raw"]))
        if None in cards or len(legs) < 2:
            continue
        ents_in = [l["entity"] for l in legs]
        if len(set(ents_in)) < len(ents_in) and not any(l["role"] or l["fk"] for l in legs):
            warn("association %s is reflexive: give each leg a 'role' (e.g. \"manager\") to name the keys" % a["name"])
        if sum(1 for l in legs if l["identifying"]) > 1:
            err("association %s has more than one identifying leg" % a["name"])
        ones = [l for l in legs if max_is_one(l["card"])]
        if len(legs) == 2:
            if len(ones) == 2:
                if all(card_min(l["card"]) == 1 for l in legs):
                    warn("association %s is (1,1)-(1,1): %s and %s may be the same entity, consider merging"
                         % (a["name"], legs[0]["entity"], legs[1]["entity"]))
                else:
                    info("association %s is a one-to-one link; the foreign key gets a UNIQUE constraint" % a["name"])
            if ones and a["attrs"]:
                warn("association %s carries attributes but has a (x,1) leg: they will move into %s; "
                     "check they do not belong to that entity directly" % (a["name"], ones[0]["entity"]))
        date_leg = any(l["entity"] in ents and is_date_entity(ents[l["entity"]]) for l in legs)
        if not ones and not date_leg and \
                any(DATE_RE.search(x["name"]) or DATE_RE.search(x["type"] or "") for x in a["attrs"]):
            warn("association %s carries a date but its key is only (%s): the same combination can be stored "
                 "once. If it repeats over time, add a DATE entity to the association or turn it into an entity"
                 % (a["name"], ", ".join(l["entity"] for l in legs)))
        if len(legs) > 2:
            if ones:
                warn("association %s has %d legs and a (x,1) leg on %s: it hides a functional dependency (CIF), "
                     "consider splitting it into binary associations" % (a["name"], len(legs), ones[0]["entity"]))
        for l in legs:
            if l["fk"] is not None and l["entity"] in ents and len(l["fk"]) != len(ents[l["entity"]]["id"]):
                err("association %s, leg %s: 'fk' lists %d names but %s has a %d-part identifier"
                    % (a["name"], l["entity"], len(l["fk"]), l["entity"], len(ents[l["entity"]]["id"])))
    for e in ents:
        if e not in linked and len(ents) > 1:
            warn("entity %s is not linked to any association" % e)
    # A foreign-key attribute plus an association drawn the other way: cardinalities probably inverted.
    for e in ents.values():
        for x in e["attrs"]:
            other = id_names.get(x["name"])
            if not other or other == e["name"] or x["name"] in e["id"]:
                continue
            for a in model["associations"]:
                legs = a["legs"]
                if len(legs) != 2 or any(l["card"] is None for l in legs) or \
                        sorted(l["entity"] for l in legs) != sorted([e["name"], other]):
                    continue
                mine = [l for l in legs if l["entity"] == e["name"]][0]
                theirs = [l for l in legs if l["entity"] == other][0]
                if not max_is_one(mine["card"]) and max_is_one(theirs["card"]):
                    warn("association %s: cardinalities look inverted. %s.%s means one %s has one %s, which Merise "
                         "writes (1,1) next to %s, but %s has (%s) and %s has (%s). Read each leg aloud: "
                         "'for ONE %s, how many %s?'" % (a["name"], e["name"], x["name"], e["name"], other,
                                                         e["name"], e["name"], mine["card"], other, theirs["card"],
                                                         e["name"], other))
    # Two functional paths between the same entities: redundancy or a constraint the schema cannot enforce.
    fd = {}
    for a in model["associations"]:
        legs = a["legs"]
        if len(legs) != 2 or any(l["card"] is None or l["entity"] not in ents for l in legs):
            continue
        l1, l2 = legs
        if l1["entity"] == l2["entity"]:
            continue
        if max_is_one(l1["card"]):
            fd.setdefault(l1["entity"], []).append((l2["entity"], a["name"]))
        if max_is_one(l2["card"]):
            fd.setdefault(l2["entity"], []).append((l1["entity"], a["name"]))
    for start in fd:
        paths = {}

        def walk(node, path, seen):
            for target, an in fd.get(node, []):
                if target in seen:
                    continue
                paths.setdefault(target, []).append(path + [an])
                if len(path) < 4:  # paths longer than 5 associations are not worth reporting
                    walk(target, path + [an], seen | {target})

        walk(start, [], {start})
        for target, plist in paths.items():
            # paths sharing their first association only repeat a diamond reported from a closer entity
            plist = [pth for i, pth in enumerate(plist) if all(pth[0] != q[0] for q in plist[:i])]
            if len(plist) > 1:
                warn("%s reaches %s by two paths (%s): check whether one association is redundant, or whether "
                     "both must lead to the same %s (a constraint the schema cannot enforce: say so)"
                     % (start, target, " and ".join(" > ".join(pth) for pth in plist[:2]), target))
    if untyped:
        info("%d attribute(s) have no type; %s will be used in SQL" % (untyped, DEFAULT_TYPE))
    # Cycles of relative identifiers cannot be mapped.
    parents = {}
    for a in model["associations"]:
        for l in a["legs"]:
            if l["identifying"] and len(a["legs"]) == 2:
                other = [x for x in a["legs"] if x is not l][0]
                parents.setdefault(l["entity"], []).append(other["entity"])
    for start in parents:
        seen, stack = set(), list(parents[start])
        while stack:
            cur = stack.pop()
            if cur == start:
                err("relative identifiers form a cycle through %s" % start)
                break
            if cur not in seen:
                seen.add(cur)
                stack.extend(parents.get(cur, []))
    return issues


# --------------------------------------------------------------------------- MCD -> MLD

def build_mld(model):
    """Apply the Merise mapping rules. Return (tables, notes). Assumes validate() found no ERROR."""
    notes = []
    tables = OrderedDict()
    for e in model["entities"]:
        cols = OrderedDict()
        for x in e["attrs"]:
            typ = x["type"] or DEFAULT_TYPE
            auto = typ.upper() == "AUTO" and e["id"] == [x["name"]]
            if typ.upper() == "AUTO":
                typ = "INT"
            cols[x["name"]] = {"type": typ, "auto": auto, "notnull": x["required"] or x["name"] in e["id"],
                               "ref": None}
        tables[e["name"]] = {"origin": "entity", "columns": cols, "pk": list(e["id"]), "fks": [],
                             "uniques": [[x["name"]] for x in e["attrs"] if x["unique"]]}

    def fk_names(table, ref_leg, assoc, index):
        ref = tables[ref_leg["entity"]]
        out = []
        for k, pkc in enumerate(ref["pk"]):
            if ref_leg["fk"]:
                name = ref_leg["fk"][k]
            elif ref_leg["role"]:
                name = "%s_%s" % (pkc, ref_leg["role"])
            else:
                name = pkc
            if name in table["columns"] or name in out:
                new = "%s_%s" % (name, assoc["name"].lower())
                if new in table["columns"] or new in out:
                    new = "%s_%d" % (name, index + 1)
                owner_name = [t for t, v in tables.items() if v is table][0]
                if name == pkc and name in table["columns"] and table["columns"][name]["ref"] is None \
                        and table is not ref:
                    notes.append("%s already has a column %s: it duplicates the foreign key added by %s. Remove %s "
                                 "from the entity in the MCD (see the check warning); key renamed %s meanwhile"
                                 % (owner_name, name, assoc["name"], name, new))
                else:
                    notes.append("column %s already exists in %s, key from %s renamed %s (set a 'role' or 'fk' "
                                 "on the leg to choose the name)" % (name, owner_name, ref_leg["entity"], new))
                name = new
            out.append(name)
        return out

    def add_fk(carrier_leg, ref_leg, assoc, index, unique=False):
        table = tables[carrier_leg["entity"]]
        ref = tables[ref_leg["entity"]]
        names = fk_names(table, ref_leg, assoc, index)
        notnull = card_min(carrier_leg["card"]) >= 1 or carrier_leg["identifying"]
        for name, pkc in zip(names, ref["pk"]):
            table["columns"][name] = {"type": ref["columns"][pkc]["type"], "auto": False, "notnull": notnull,
                                      "ref": (ref_leg["entity"], pkc)}
        table["fks"].append({"cols": names, "ref_table": ref_leg["entity"], "ref_cols": list(ref["pk"]),
                             "assoc": assoc["name"]})
        if unique:
            table["uniques"].append(list(names))
        if carrier_leg["identifying"]:
            table["pk"] = names + [c for c in table["pk"] if c not in names]
            for c in table["pk"]:
                table["columns"][c]["auto"] = False
            reordered = OrderedDict((c, table["columns"][c]) for c in table["pk"])
            reordered.update((c, v) for c, v in table["columns"].items() if c not in reordered)
            table["columns"] = reordered

    def move_attrs(carrier_leg, assoc):
        table = tables[carrier_leg["entity"]]
        for x in assoc["attrs"]:
            name = x["name"]
            if name in table["columns"]:
                name = "%s_%s" % (name, assoc["name"].lower())
                notes.append("attribute %s of %s renamed %s in %s" % (x["name"], assoc["name"], name, carrier_leg["entity"]))
            table["columns"][name] = {"type": x["type"] or DEFAULT_TYPE, "auto": False,
                                      "notnull": x["required"] and card_min(carrier_leg["card"]) >= 1, "ref": None}

    # Relative identifiers first, parents before children, so every key is final when copied.
    assocs = model["associations"]
    ident = [a for a in assocs if len(a["legs"]) == 2 and any(l["identifying"] for l in a["legs"])]
    ordered = []
    while ident:
        progressed = False
        for a in list(ident):
            parent = [l for l in a["legs"] if not l["identifying"]][0]["entity"]
            waiting = any(b is not a and [l for l in b["legs"] if l["identifying"]][0]["entity"] == parent for b in ident)
            if not waiting:
                ordered.append(a)
                ident.remove(a)
                progressed = True
        if not progressed:
            ordered.extend(ident)
            break
    ordered += [a for a in assocs if a not in ordered]

    for a in ordered:
        legs = a["legs"]
        ones = [l for l in legs if max_is_one(l["card"])]
        if len(legs) == 2 and len(ones) == 2:
            mins = [card_min(l["card"]) for l in legs]
            if legs[1]["identifying"] or (mins == [0, 1] and not legs[0]["identifying"]):
                carrier, other = legs[1], legs[0]
            else:
                carrier, other = legs[0], legs[1]
            if mins == [0, 0]:
                notes.append("%s is (0,1)-(0,1): key placed in %s (nullable, unique); a separate table %s is the "
                             "alternative if most rows have no partner" % (a["name"], carrier["entity"], a["name"]))
            add_fk(carrier, other, a, 0, unique=True)
            move_attrs(carrier, a)
        elif ones:
            carrier = ones[0]
            if len(ones) > 1:
                notes.append("%s has several (x,1) legs; keys placed in %s" % (a["name"], carrier["entity"]))
            for i, other in enumerate(legs):
                if other is not carrier:
                    add_fk(carrier, other, a, i)
            move_attrs(carrier, a)
        else:
            table = {"origin": "association", "columns": OrderedDict(), "pk": [], "fks": [], "uniques": []}
            tables[a["name"]] = table
            for i, l in enumerate(legs):
                ref = tables[l["entity"]]
                names = fk_names(table, l, a, i)
                for name, pkc in zip(names, ref["pk"]):
                    table["columns"][name] = {"type": ref["columns"][pkc]["type"], "auto": False, "notnull": True,
                                              "ref": (l["entity"], pkc)}
                table["pk"] += names
                table["fks"].append({"cols": names, "ref_table": l["entity"], "ref_cols": list(ref["pk"]),
                                     "assoc": a["name"]})
            for x in a["attrs"]:
                table["columns"][x["name"]] = {"type": x["type"] or DEFAULT_TYPE, "auto": False,
                                               "notnull": x["required"], "ref": None}
    return tables, notes


TEXT = {
    "en": {"note_html": "Notation: underlined = primary key, # = foreign key",
           "note_text": "Notation: [x] = primary key (underlined in Merise), #x = foreign key",
           "fks": "Foreign keys:", "ref": "references", "nn": " NOT NULL", "null": " NULL allowed",
           "check": "Check", "mld": "MLD", "diagram": "Diagram", "verif": "Verification",
           "ok": "OK: %d tables and %d foreign keys created in an in-memory SQLite database"},
    "fr": {"note_html": "Notation : souligné = clé primaire, # = clé étrangère",
           "note_text": "Notation : [x] = clé primaire (soulignée en Merise), #x = clé étrangère",
           "fks": "Clés étrangères :", "ref": "référence", "nn": " NOT NULL", "null": " NULL autorisé",
           "check": "Vérification du MCD", "mld": "MLD", "diagram": "Diagramme", "verif": "Test du script",
           "ok": "OK : %d tables et %d clés étrangères créées dans une base SQLite en mémoire"},
}


def render_mld(tables, style="text", lang="en"):
    tx = TEXT[lang]
    lines = []
    for name, t in tables.items():
        parts = []
        fkcols = {c for fk in t["fks"] for c in fk["cols"]}
        for c in t["columns"]:
            label = ("#" + c) if c in fkcols else c
            if [c] in t["uniques"] and c not in fkcols:
                label += " (unique)"
            if c in t["pk"]:
                label = ("<u>%s</u>" % label) if style == "html" else ("[%s]" % label)
            parts.append(label)
        lines.append("%s (%s)" % (name, ", ".join(parts)))
    lines.append("")
    lines.append(tx["note_html"] if style == "html" else tx["note_text"])
    refs = []
    for name, t in tables.items():
        for fk in t["fks"]:
            nn = all(t["columns"][c]["notnull"] for c in fk["cols"])
            uq = fk["cols"] in t["uniques"]
            refs.append("- %s(%s) %s %s(%s)%s%s" % (name, ", ".join(fk["cols"]), tx["ref"], fk["ref_table"],
                        ", ".join(fk["ref_cols"]), tx["nn"] if nn else tx["null"], ", UNIQUE" if uq else ""))
    if refs:
        lines.append("")
        lines.append(tx["fks"])
        lines.extend(refs)
    return "\n".join(lines)


# --------------------------------------------------------------------------- SQL

def map_type(typ, dialect):
    t = typ.strip()
    up = t.upper()
    if dialect == "postgresql":
        t = re.sub(r"(?i)\s+UNSIGNED\b", "", t)
        t = re.sub(r"(?i)^(TINYINT|SMALLINT|MEDIUMINT|INT|INTEGER|BIGINT)\s*\(\d+\)", r"\1", t)
        up = t.upper()
        if up.startswith("TINYINT") or up.startswith("MEDIUMINT"):
            return "SMALLINT" if up.startswith("TINYINT") else "INT"
        if up == "DATETIME":
            return "TIMESTAMP"
        if up == "DOUBLE":
            return "DOUBLE PRECISION"
        if up.startswith("ENUM") or up.startswith("SET("):
            return "VARCHAR(50)"
        return t
    if dialect == "sqlite":
        m = re.match(r"^[A-Za-z_][A-Za-z0-9_ ]*(\(\s*[+-]?\d+\s*(,\s*[+-]?\d+\s*)?\))?$", t)
        return t if m else "TEXT"
    return t


def topo_order(tables):
    deps = {n: {fk["ref_table"] for fk in t["fks"] if fk["ref_table"] != n} for n, t in tables.items()}
    done, order = set(), []
    remaining = list(tables)
    while remaining:
        ready = [n for n in remaining if deps[n] <= done]
        if not ready:
            ready = [remaining[0]]  # cycle: break it, the late keys become ALTER TABLE
        for n in ready:
            order.append(n)
            done.add(n)
            remaining.remove(n)
    return order


def gen_sql(tables, dialect="mysql", title="MCD", lang="en", drop=False):
    used = set()

    def cname(base):
        base = base[:MAX_IDENT]
        name, k = base, 2
        while name.lower() in used:
            suffix = "_%d" % k
            name = base[:MAX_IDENT - len(suffix)] + suffix
            k += 1
        used.add(name.lower())
        return name

    header = "-- Script généré par merise.py à partir du MCD (%s)" if lang == "fr" else \
        "-- Generated by merise.py from the MCD (dialect: %s)"
    out = ["-- %s" % title, header % dialect, ""]
    if dialect == "sqlite":
        out += ["PRAGMA foreign_keys = ON;", ""]
    if drop:
        for name in reversed(topo_order(tables)):
            out.append("DROP TABLE IF EXISTS %s%s;" % (name, " CASCADE" if dialect == "postgresql" else ""))
        out.append("")
    created, late = set(), []
    for name in topo_order(tables):
        t = tables[name]
        defs = []
        single_auto = len(t["pk"]) == 1 and t["columns"][t["pk"][0]]["auto"]
        for c, col in t["columns"].items():
            typ = map_type(col["type"], dialect)
            if single_auto and c == t["pk"][0]:
                if dialect == "mysql":
                    defs.append("%s %s NOT NULL AUTO_INCREMENT" % (c, typ))
                elif dialect == "postgresql":
                    defs.append("%s %s GENERATED BY DEFAULT AS IDENTITY" % (c, typ))
                else:
                    defs.append("%s INTEGER PRIMARY KEY AUTOINCREMENT" % c)
                continue
            defs.append("%s %s%s" % (c, typ, " NOT NULL" if col["notnull"] else ""))
        if not (dialect == "sqlite" and single_auto):
            defs.append("CONSTRAINT %s PRIMARY KEY (%s)" % (cname("pk_" + name.lower()), ", ".join(t["pk"])))
        for u in t["uniques"]:
            defs.append("CONSTRAINT %s UNIQUE (%s)" % (cname("uq_%s_%s" % (name.lower(), "_".join(u).lower())), ", ".join(u)))
        for fk in t["fks"]:
            clause = "FOREIGN KEY (%s) REFERENCES %s (%s)" % (", ".join(fk["cols"]), fk["ref_table"], ", ".join(fk["ref_cols"]))
            cn = cname("fk_%s_%s" % (name.lower(), fk["ref_table"].lower()))
            if fk["ref_table"] == name or fk["ref_table"] in created or dialect == "sqlite":
                defs.append("CONSTRAINT %s %s" % (cn, clause))
            else:
                late.append("ALTER TABLE %s ADD CONSTRAINT %s %s;" % (name, cn, clause))
        end = ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;" if dialect == "mysql" else ");"
        out.append("CREATE TABLE %s (" % name)
        out.append(",\n".join("  " + d for d in defs))
        out.append(end)
        out.append("")
        created.add(name)
    if late:
        out.append("-- Keys added after creation (the tables reference each other)")
        out.extend(late)
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def verify_sql(tables, lang="en"):
    """Run the SQLite version of the script in memory. Return (ok, message)."""
    script = gen_sql(tables, "sqlite")
    con = sqlite3.connect(":memory:")
    try:
        con.executescript(script)
        found = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        missing = [n for n in tables if n not in found]
        if missing:
            return False, "tables missing after execution: %s" % ", ".join(missing)
        for n, t in tables.items():
            nfk = len({row[0] for row in con.execute('PRAGMA foreign_key_list("%s")' % n)})
            if nfk != len(t["fks"]):
                return False, "table %s has %d foreign keys in SQLite, %d expected" % (n, nfk, len(t["fks"]))
        return True, TEXT[lang]["ok"] % (
            len(tables), sum(len(t["fks"]) for t in tables.values()))
    except sqlite3.Error as exc:
        return False, "SQLite rejected the script: %s" % exc
    finally:
        con.close()


# --------------------------------------------------------------------------- Mermaid

def _left(card):
    lo = card_min(card)
    return ("||" if lo else "|o") if max_is_one(card) else ("}|" if lo else "}o")


def _right(card):
    lo = card_min(card)
    return ("||" if lo else "o|") if max_is_one(card) else ("|{" if lo else "o{")


def mermaid_type(typ):
    """Mermaid attribute types allow letters, digits, _, -, () and []. ENUM('a','b') becomes ENUM."""
    typ = typ or DEFAULT_TYPE
    if typ.upper() == "AUTO":
        return "INT"
    if "'" in typ or '"' in typ:
        typ = re.match(r"[A-Za-z_]*", typ).group(0) or "TEXT"
    typ = re.sub(r"[\s,]+", "_", typ.strip())
    return re.sub(r"[^A-Za-z0-9_()\[\]-]", "", typ) or "TEXT"


def gen_mermaid(model):
    """Merise cardinalities sit next to the entity they describe; crow's-foot markers sit at the
    opposite end. The function swaps them so the diagram reads correctly."""
    lines = ["erDiagram"]
    ent_names = {e["name"] for e in model["entities"]}
    parents = {}
    for a in model["associations"]:
        if len(a["legs"]) == 2:
            for l in a["legs"]:
                if l["identifying"]:
                    parents.setdefault(l["entity"], []).append([x for x in a["legs"] if x is not l][0]["entity"])
    for e in model["entities"]:
        lines.append("    %s {" % e["name"])
        for x in e["attrs"]:
            key = " PK" if x["name"] in e["id"] else (" UK" if x["unique"] else "")
            note = ' "relative to %s"' % " and ".join(parents[e["name"]]) \
                if key == " PK" and e["name"] in parents else ""
            lines.append("        %s %s%s%s" % (mermaid_type(x["type"]), x["name"], key, note))
        lines.append("    }")
    for a in model["associations"]:
        legs = a["legs"]
        if len(legs) == 2 and not a["attrs"]:
            l1, l2 = legs
            c1 = l1["card"] + (" " + l1["role"] if l1["role"] else "")
            c2 = l2["card"] + (" " + l2["role"] if l2["role"] else "")
            lines.append('    %s %s--%s %s : "%s (%s / %s)"' % (l1["entity"], _left(l2["card"]), _right(l1["card"]),
                                                            l2["entity"], a["name"], c1, c2))
        else:
            node = a["name"] if a["name"] not in ent_names else a["name"] + "_ASSOC"
            if a["attrs"]:
                lines.append("    %s {" % node)
                for x in a["attrs"]:
                    lines.append("        %s %s" % (mermaid_type(x["type"]), x["name"]))
                lines.append("    }")
            for l in legs:
                lines.append('    %s ||--%s %s : "%s (%s)"' % (l["entity"], _right(l["card"]), node,
                                                          l["role"] or a["name"], l["card"]))
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- reverse (SQL -> MCD)

def _unquote(name):
    name = name.strip().strip(",")
    name = name.split(".")[-1]
    return name.strip('`"[]')


def _split_top(text, sep=","):
    parts, depth, cur, quote = [], 0, [], None
    for ch in text:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "'\"`":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == sep and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if "".join(cur).strip():
        parts.append("".join(cur).strip())
    return parts


def _cols(text):
    return [re.sub(r"\(\d+\)$", "", _unquote(c)).strip() for c in text.split(",") if c.strip()]


COL_STOP = re.compile(r"\b(NOT\s+NULL|NULL|PRIMARY\s+KEY|REFERENCES|UNIQUE|DEFAULT|AUTO_INCREMENT|AUTOINCREMENT|"
                      r"CHECK|GENERATED|IDENTITY|CONSTRAINT|COMMENT|COLLATE|CHARACTER\s+SET|ON\s+UPDATE)\b", re.I)
PK_RE = re.compile(r"^(?:CONSTRAINT\s+\S+\s+)?PRIMARY\s+KEY\s*(?:\w+\s*)?\(([^)]*)\)", re.I)
FK_RE = re.compile(r"^(?:CONSTRAINT\s+\S+\s+)?FOREIGN\s+KEY\s*(?:[`\"\w]+\s*)?\(([^)]*)\)\s*REFERENCES\s+([^\s(]+)\s*\(([^)]*)\)", re.I)
UQ_RE = re.compile(r"^(?:CONSTRAINT\s+\S+\s+)?UNIQUE(?:\s+(?:KEY|INDEX))?\s*(?:[`\"\w]+\s*)?\(([^)]*)\)", re.I)


def _apply_constraint(t, clause):
    m = PK_RE.match(clause)
    if m:
        t["pk"] = _cols(m.group(1))
        return True
    m = FK_RE.match(clause)
    if m:
        t["fks"].append({"cols": _cols(m.group(1)), "ref_table": _unquote(m.group(2)), "ref_cols": _cols(m.group(3))})
        return True
    m = UQ_RE.match(clause)
    if m:
        t["uniques"].append(_cols(m.group(1)))
        return True
    return False


def parse_sql(text):
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"--[^\n]*", " ", text)
    tables = OrderedDict()
    for stmt in _split_top(text, ";"):
        s = stmt.strip()
        m = re.match(r"(?is)^CREATE\s+(?:TEMPORARY\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([^\s(]+)\s*\((.*)\)[^)]*$", s)
        if m:
            name = _unquote(m.group(1))
            t = {"columns": OrderedDict(), "pk": [], "fks": [], "uniques": []}
            for item in _split_top(m.group(2)):
                if _apply_constraint(t, item) or re.match(r"(?i)^(KEY|INDEX|FULLTEXT|SPATIAL|CHECK|CONSTRAINT)\b", item):
                    continue
                parts = item.split(None, 1)
                col = _unquote(parts[0])
                rest = parts[1] if len(parts) > 1 else ""
                stop = COL_STOP.search(rest)
                typ = (rest[:stop.start()] if stop else rest).strip() or DEFAULT_TYPE
                auto = bool(re.search(r"(?i)\b(AUTO_INCREMENT|AUTOINCREMENT|IDENTITY)\b", rest)) or \
                    typ.upper() in ("SERIAL", "BIGSERIAL", "SMALLSERIAL")
                if typ.upper() in ("SERIAL", "SMALLSERIAL"):
                    typ = "INT"
                elif typ.upper() == "BIGSERIAL":
                    typ = "BIGINT"
                t["columns"][col] = {"type": typ, "notnull": bool(re.search(r"(?i)\bNOT\s+NULL\b", rest)), "auto": auto}
                for kw in ("DEFAULT", "COMMENT", "CHECK"):
                    if re.search(r"(?i)\b%s\b(?!\s+NULL\b)" % kw, rest):
                        t.setdefault("dropped", []).append("%s.%s %s" % (name, col, kw))
                if re.search(r"(?i)\bPRIMARY\s+KEY\b", rest):
                    t["pk"] = [col]
                    t["columns"][col]["notnull"] = True
                if re.search(r"(?i)\bUNIQUE\b", rest):
                    t["uniques"].append([col])
                r = re.search(r"(?i)\bREFERENCES\s+([^\s(]+)\s*(?:\(([^)]*)\))?", rest)
                if r:
                    t["fks"].append({"cols": [col], "ref_table": _unquote(r.group(1)),
                                     "ref_cols": _cols(r.group(2)) if r.group(2) else []})
            tables[name] = t
            continue
        m = re.match(r"(?is)^ALTER\s+TABLE\s+(?:ONLY\s+)?(?:IF\s+EXISTS\s+)?([^\s]+)\s+(.*)$", s)
        if m and _unquote(m.group(1)) in tables:
            t = tables[_unquote(m.group(1))]
            for clause in _split_top(m.group(2)):
                c = re.sub(r"(?i)^ADD\s+", "", clause.strip())
                if _apply_constraint(t, c):
                    continue
                mm = re.match(r"(?is)^MODIFY\s+(?:COLUMN\s+)?(\S+)\s+(.*)$", clause.strip())
                if mm and _unquote(mm.group(1)) in t["columns"] and re.search(r"(?i)AUTO_INCREMENT", mm.group(2)):
                    t["columns"][_unquote(mm.group(1))]["auto"] = True
            continue
        m = re.match(r"(?is)^CREATE\s+UNIQUE\s+INDEX\s+\S+\s+ON\s+([^\s(]+)\s*\(([^)]*)\)", s)
        if m and _unquote(m.group(1)) in tables:
            tables[_unquote(m.group(1))]["uniques"].append(_cols(m.group(2)))
    for t in tables.values():
        for fk in t["fks"]:
            if not fk["ref_cols"] and fk["ref_table"] in tables:
                fk["ref_cols"] = list(tables[fk["ref_table"]]["pk"])
        for c in t["pk"]:
            if c in t["columns"]:
                t["columns"][c]["notnull"] = True
    return tables


def reverse(tables):
    """Rebuild an MCD (same JSON format as the input of 'check') from parsed tables."""
    notes, entities, associations = [], [], []
    if not tables:
        raise InputError("no CREATE TABLE statement found")
    for name, t in tables.items():
        for fk in t["fks"]:
            if fk["ref_table"] not in tables:
                notes.append("%s references %s, which is not in the script; that key is ignored" % (name, fk["ref_table"]))
        t["fks"] = [fk for fk in t["fks"] if fk["ref_table"] in tables]
        if not t["pk"]:
            notes.append("table %s has no primary key; its MCD entity needs an identifier" % name)

    def attr(col, c, uniques=()):
        typ = "AUTO" if c["auto"] else c["type"]
        if [col] in uniques:
            return {"name": col, "type": typ, "required": c["notnull"], "unique": True}
        return "%s:%s%s" % (col, typ, "!" if c["notnull"] else "")

    def ref_leg(fk, card):
        ref = tables[fk["ref_table"]]
        leg = {"entity": fk["ref_table"], "card": card}
        if fk["cols"] != ref["pk"]:
            leg["fk"] = fk["cols"]
        return leg

    for name, t in tables.items():
        pk = set(t["pk"])
        fkcols = {c for fk in t["fks"] for c in fk["cols"]}
        pk_fks = [fk for fk in t["fks"] if set(fk["cols"]) <= pk]
        covered = {c for fk in pk_fks for c in fk["cols"]}
        if t["pk"] and pk <= covered and len(pk_fks) >= 2:
            legs = [ref_leg(fk, "0,n") for fk in pk_fks]
            for fk in t["fks"]:
                if fk not in pk_fks:
                    legs.append(ref_leg(fk, "0,n"))
                    notes.append("%s: foreign key %s is outside the primary key, the association hides a functional "
                                 "dependency; review it" % (name, ", ".join(fk["cols"])))
            associations.append({"name": name, "legs": legs,
                                 "attributes": [attr(c, v) for c, v in t["columns"].items() if c not in fkcols]})
            notes.append("%s became an association (its key is made of foreign keys); minimum cardinalities "
                         "were set to 0, confirm 0 or 1 with the business rules" % name)
            continue
        own_id = [c for c in t["pk"] if c not in fkcols]
        attrs = [attr(c, v, t["uniques"]) for c, v in t["columns"].items()
                 if c not in fkcols or (not own_id and c in t["pk"])]
        entity = {"name": name, "id": own_id if own_id else list(t["pk"]), "attributes": attrs}
        entities.append(entity)
        for fk in t["fks"]:
            in_pk = set(fk["cols"]) <= pk and fk in pk_fks
            notnull = all(t["columns"].get(c, {}).get("notnull") for c in fk["cols"])
            unique = fk["cols"] in t["uniques"] or (set(fk["cols"]) == pk and len(pk_fks) == 1)
            far = "0,1" if unique else "0,n"
            assoc = {"name": "%s_%s" % (name, fk["ref_table"]), "legs": [], "attributes": []}
            if in_pk and own_id:
                assoc["legs"] = [{"entity": name, "card": "1,1", "identifying": True}, ref_leg(fk, far)]
                notes.append("%s: key %s is part of the primary key -> relative identifier (identifiant relatif)"
                             % (name, ", ".join(fk["cols"])))
            else:
                assoc["legs"] = [{"entity": name, "card": "1,1" if notnull else "0,1"}, ref_leg(fk, far)]
                if in_pk:
                    notes.append("%s: the primary key is also a foreign key to %s -> one-to-one link or "
                                 "specialisation (heritage); review" % (name, fk["ref_table"]))
            if fk["ref_table"] == name and "fk" not in assoc["legs"][1]:
                assoc["legs"][1]["role"] = "parent"
            associations.append(assoc)
    seen = {}
    for a in associations:
        seen[a["name"]] = seen.get(a["name"], 0) + 1
        if seen[a["name"]] > 1:
            a["name"] = "%s_%d" % (a["name"], seen[a["name"]])
    if any(a["name"] not in tables for a in associations):
        notes.append("associations built from foreign keys are named TABLE_REFERENCED: rename them with a verb "
                     "(e.g. passer, appartenir)")
    notes.append("the referenced side of each foreign key got (0,n), or (0,1) when the key is UNIQUE; whether "
                 "the minimum is 0 or 1 cannot be read from SQL, confirm it with the business rules")
    for name, t in tables.items():
        own = [c for c in t["pk"] if c not in {c2 for fk in t["fks"] for c2 in fk["cols"]}]
        if t["fks"] and any(DATE_RE.search(c) or DATE_RE.search(t["columns"].get(c, {}).get("type", "")) for c in own):
            notes.append("%s has a date in its primary key: it records history. Keep it as an entity with a relative "
                         "identifier, or model it as an association with a DATE entity (see modeling-guide.md, "
                         "Dates and history)" % name)
    dropped = [d for t in tables.values() for d in t.get("dropped", [])]
    if dropped:
        notes.append("not representable in the MCD, mention them in the documentation: " + ", ".join(dropped))
    return {"title": "Reverse-engineered MCD", "entities": entities, "associations": associations, "notes": notes}


def render_mcd_text(model):
    lines = []
    for e in model["entities"]:
        attrs = [("[%s]" % x["name"]) if x["name"] in e["id"] else x["name"] for x in e["attrs"]]
        lines.append("- Entity %s: %s" % (e["name"], ", ".join(attrs)))
    for a in model["associations"]:
        legs = ", ".join("%s (%s)%s" % (l["entity"], l["card"], " identifying" if l["identifying"] else "") for l in a["legs"])
        extra = (" | attributes: " + ", ".join(x["name"] for x in a["attrs"])) if a["attrs"] else ""
        lines.append("- Association %s: %s%s" % (a["name"], legs, extra))
    return "\n".join(lines)


# --------------------------------------------------------------------------- CLI

def print_issues(issues, stream=None, lang="en"):
    stream = stream or sys.stdout
    if not issues:
        print("OK : aucun problème trouvé" if lang == "fr" else "OK: no problem found", file=stream)
        return
    for level in ("ERROR", "WARNING", "INFO"):
        for lv, msg in issues:
            if lv == level:
                print("%s: %s" % (lv, msg), file=stream)
    n_err = sum(1 for lv, _ in issues if lv == "ERROR")
    n_warn = sum(1 for lv, _ in issues if lv == "WARNING")
    fmt = "Bilan : %d erreur(s), %d avertissement(s)" if lang == "fr" else "Summary: %d error(s), %d warning(s)"
    print(fmt % (n_err, n_warn), file=stream)


def load_checked(path):
    model = build_model(load_json(path))
    issues = validate(model)
    errors = [i for i in issues if i[0] == "ERROR"]
    if errors:
        print_issues(issues, sys.stderr)
        print("Fix the errors above, then run the command again.", file=sys.stderr)
        sys.exit(1)
    return model, issues


def main(argv=None):
    p = argparse.ArgumentParser(description="Merise toolkit: MCD -> MLD -> SQL / Mermaid, and SQL -> MCD.")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("check", "mld", "sql", "mermaid", "all"):
        sp = sub.add_parser(name)
        sp.add_argument("mcd", help="MCD file in JSON (see references/mcd-format.md)")
        if name in ("mld", "all"):
            sp.add_argument("--style", choices=("text", "html"), default="text")
            sp.add_argument("--lang", choices=("en", "fr"), default="en", help="language of headings and notation")
        if name in ("sql", "all"):
            sp.add_argument("--dialect", choices=("mysql", "postgresql", "sqlite"), default="mysql")
            sp.add_argument("--drop", action="store_true", help="start the script with DROP TABLE IF EXISTS (re-runnable)")
        if name == "sql":
            sp.add_argument("--verify", action="store_true", help="also run the script in an in-memory SQLite database")
            sp.add_argument("--lang", choices=("en", "fr"), default="en", help="language of the header comment")
    sp = sub.add_parser("reverse")
    sp.add_argument("sql", help="file with CREATE TABLE / ALTER TABLE statements")
    sp.add_argument("--json", action="store_true", help="print only the MCD JSON (input for the other commands)")
    args = p.parse_args(argv)

    try:
        if args.cmd == "check":
            model = build_model(load_json(args.mcd))
            issues = validate(model)
            print_issues(issues)
            return 1 if any(lv == "ERROR" for lv, _ in issues) else 0
        if args.cmd == "reverse":
            try:
                with open(args.sql, encoding="utf-8") as fh:
                    text = fh.read()
            except FileNotFoundError:
                raise InputError("file not found: %s" % args.sql)
            mcd = reverse(parse_sql(text))
            if args.json:
                print(json.dumps(mcd, indent=2, ensure_ascii=False))
                return 0
            model = build_model(mcd)
            validate(model)  # normalizes cardinalities
            tables, _ = build_mld(model)
            print("## Reconstructed MCD\n")
            print(render_mcd_text(model))
            print("\n## MLD regenerated from that MCD\n")
            print(render_mld(tables))
            print("\n## To review\n")
            print("\n".join("- " + n for n in mcd["notes"]))
            print("\nSave the MCD with --json, fix names and cardinalities, then run 'check' and 'mermaid' on it.")
            return 0
        model, issues = load_checked(args.mcd)
        tables, notes = build_mld(model)
        if args.cmd == "mld":
            print(render_mld(tables, args.style, args.lang))
            for n in notes:
                print("NOTE: " + n)
            return 0
        if args.cmd == "sql":
            print(gen_sql(tables, args.dialect, model["title"], args.lang, args.drop), end="")
            if args.verify:
                ok, msg = verify_sql(tables)
                print("-- verify: " + msg, file=sys.stderr)
                return 0 if ok else 1
            return 0
        if args.cmd == "mermaid":
            print(gen_mermaid(model), end="")
            return 0
        if args.cmd == "all":
            tx = TEXT[args.lang]
            ok, msg = verify_sql(tables, args.lang)
            print("# %s\n" % model["title"])
            print("## %s\n" % tx["check"])
            print("```text")
            print_issues(issues, lang=args.lang)
            print("```\n")
            print("## %s\n" % tx["mld"])
            print(render_mld(tables, args.style, args.lang))
            if notes:
                print("")
                print("\n".join("- NOTE: " + n for n in notes))
            print("\n## SQL (%s)\n" % args.dialect)
            print("```sql")
            print(gen_sql(tables, args.dialect, model["title"], args.lang, args.drop), end="")
            print("```\n")
            print("%s: %s\n" % (tx["verif"], msg))
            print("## %s\n" % tx["diagram"])
            print("```mermaid")
            print(gen_mermaid(model), end="")
            print("```")
            return 0 if ok else 1
    except InputError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
