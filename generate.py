#!/usr/bin/env python3
"""
Generate wiki pages from the PoTC game data (data/content.json, the response of
GET https://potc.quin69.tv/api/v1/content).

Writes Markdown pages to _generated/pages/ and data files to _generated/static/.
build.py runs this automatically; hand-written pages in pages/ with the same title win.

    python generate.py            # use data/content.json
    python generate.py --fetch    # download the latest data first
"""
import json
import re
import shutil
import sys
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

import yaml

import modtext as mt

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "data" / "content.json"
OUT = ROOT / "_generated"
API_URL = "https://potc.quin69.tv/api/v1/content"


# --------------------------------------------------------------------------- #
# Fetch
# --------------------------------------------------------------------------- #
def fetch():
    req = urllib.request.Request(API_URL, headers={"User-Agent": "potc-wiki-builder"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
        data = json.loads(raw)
        assert "content" in data and "items" in data["content"]
    except Exception as e:  # keep the last snapshot if the API is unreachable
        print(f"warning: could not fetch {API_URL} ({e}); using the saved data/content.json")
        return
    if CONTENT.exists():
        merge_snapshot(json.loads(CONTENT.read_text(encoding="utf-8"))["content"], data["content"])
    CONTENT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Fetched game data version {data['content'].get('version')}")


def merge_snapshot(old, new):
    """Keep entries that the API stopped returning.

    Since 2.5.79 the API only lists content that players have found, so gear
    and affixes can vanish from a response. Entries that are present take the
    new data in full; entries that are missing keep the data from the saved
    snapshot instead of losing their wiki pages.
    """
    kept = {}

    def keep(label, old_map, new_map):
        missing = [k for k in old_map if k not in new_map]
        for k in missing:
            new_map[k] = old_map[k]
        if missing:
            kept[label] = len(missing)

    keep("items", old.get("items", {}), new.setdefault("items", {}))
    for side in ("prefixes", "suffixes"):
        keep(side, old.get("affixes", {}).get(side, {}),
             new.setdefault("affixes", {}).setdefault(side, {}))
    old_kw = {k.get("name"): k for k in old.get("keywords", [])}
    new_kw = {k.get("name"): k for k in new.get("keywords", [])}
    missing = [k for k in old_kw if k not in new_kw]
    new.setdefault("keywords", []).extend(old_kw[k] for k in missing)
    if missing:
        kept["keywords"] = len(missing)
    if kept:
        print("Kept from the saved snapshot (no longer in the API): "
              + ", ".join(f"{n} {k}" for k, n in kept.items()))


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def cell(s):
    """Make text safe for a Markdown table cell."""
    return str(s).replace("|", "\\|").replace("\n", "<br>")


def tlink(title, label=None):
    """Wiki link usable inside a Markdown table."""
    return f"[[{title}\\|{label}]]" if label and label != title else f"[[{title}]]"


def link(title, label=None):
    return f"[[{title}|{label}]]" if label and label != title else f"[[{title}]]"


def fmt_ms(ms):
    s = ms / 1000
    if s >= 3600 and s % 3600 == 0:
        h = int(s // 3600)
        return f"{h} hour{'s' if h != 1 else ''}"
    if s >= 60 and s % 60 == 0:
        m = int(s // 60)
        return f"{m} minute{'s' if m != 1 else ''}"
    return f"{mt.ee(s)} seconds"


SLOT_CLASS = {  # slot -> (singular, plural)
    "head": ("Helmet", "Helmets"), "body": ("Body Armour", "Body Armours"),
    "gloves": ("Gloves", "Gloves"), "feet": ("Boots", "Boots"), "belt": ("Belt", "Belts"),
    "ring": ("Ring", "Rings"), "amulet": ("Amulet", "Amulets"), "weapon": ("Weapon", "Weapons"),
    "accessory": ("Combat Accessory", "Combat Accessories"),
}
ARMOUR_TAG = {"str-armour": "Strength", "dex-armour": "Dexterity", "int-armour": "Intelligence"}
JEWEL_TYPES = {"jewel": "Any Jewel", "jewel-cobalt": "Cobalt Jewel", "jewel-crimson": "Crimson Jewel",
               "jewel-viridian": "Viridian Jewel", "jewel-prismatic": "Prismatic Jewel",
               "jewel-corruption": "Corrupted Jewel (Vaal)"}


def item_class(i):
    tags = i.get("tags") or []
    if i.get("type") == "lootbox" or "lootbox" in tags or i.get("art") == "lootbox":
        return ("Lootbox", "Lootboxes")
    if "rune" in tags:
        return ("Rune", "Runes")
    if "jewel" in tags:
        return ("Jewel", "Jewels")
    if "currency" in tags:
        return ("Currency", "Currency")
    if i.get("type") == "consumable" or "consumable" in tags:
        return ("Consumable", "Consumables")
    for s in i.get("slots") or []:
        if s in SLOT_CLASS:
            return SLOT_CLASS[s]
    return ("Miscellaneous", "Miscellaneous items")


def rarity_css(i):
    tags = i.get("tags") or []
    if i["rarity"] == "unique":
        return "unique"
    if i["rarity"] == "magic":
        return "magic"
    if i["rarity"] == "rare":
        return "rare"
    if "currency" in tags or "rune" in tags:
        return "currency"
    return "normal"


def requirement_text(req):
    if not req:
        return ""
    parts = []
    if req.get("level"):
        parts.append(f"Level {req['level']}")
    for k, short in (("strength", "Str"), ("dexterity", "Dex"), ("intelligence", "Int")):
        if req.get(k):
            parts.append(f"{req[k]} {short}")
    return ", ".join(parts)


# --------------------------------------------------------------------------- #
# Generator
# --------------------------------------------------------------------------- #
class Gen:
    def __init__(self, data):
        self.c = data["content"]
        self.version = self.c.get("version", "?")
        self.pages = {}             # title -> (meta, body)
        self.titles = {}            # lower title -> title
        self.fixed_titles = {}
        self.item_title = {}        # item id -> page title
        self.keywords = {k["name"]: k for k in self.c.get("keywords", [])}
        self.terms = {}             # term -> page title (for auto-linking)
        self.affixes = (list(self.c["affixes"].get("prefixes", {}).values()) +
                        list(self.c["affixes"].get("suffixes", {}).values()))

    # ---- titles ---------------------------------------------------------
    def claim(self, title, qualifier):
        t = title
        if t.lower() in self.titles:
            t = f"{title} ({qualifier})"
        n = 2
        while t.lower() in self.titles:
            t = f"{title} ({qualifier} {n})"
            n += 1
        self.titles[t.lower()] = t
        return t

    def fixed(self, name):
        """Title for a fixed page (list, overview), claimed once before glossary terms."""
        if name not in self.fixed_titles:
            self.fixed_titles[name] = self.claim(name, "page")
        return self.fixed_titles[name]

    def add(self, title, meta, body):
        meta = {"title": title, **meta}
        self.pages[title] = (meta, body)

    def add_term(self, term, title):
        if term and len(term) >= 3 and term not in self.terms and term not in AUTOLINK_SKIP:
            self.terms[term] = title

    # ---- auto-linking -----------------------------------------------------
    def build_linker(self):
        terms = sorted(self.terms, key=len, reverse=True)
        self.term_re = re.compile(r"(?<![\w\[|])(" + "|".join(re.escape(t) for t in terms) + r")(?![\w\]])")

    def autolink(self, text, own_title, seen=None):
        """Link the first mention of each game term in plain text."""
        seen = seen if seen is not None else set()

        def repl(m):
            term = m.group(1)
            target = self.terms[term]
            if target == own_title or target in seen:
                return term
            seen.add(target)
            return link(target, term)
        return self.term_re.sub(repl, text)

    def keyword_text(self, name, own_title, seen):
        k = self.keywords.get(name)
        if not k or not k.get("text"):
            return ""
        return "\n\n".join(self.autolink(p, own_title, seen) for p in k["text"].split("\n\n"))

    # ---- items ------------------------------------------------------------
    def item_lines(self, i):
        """(implicit lines, explicit lines) for an item."""
        imp = mt.modifier_lines(i.get("implicits"))
        exp = mt.item_tag_lines(i.get("tags")) + mt.modifier_lines(i.get("explicits"))
        desc = [l for l in (i.get("description") or "").split("\n") if l.strip()]
        gear = bool(i.get("slots")) and i["rarity"] in ("unique", "magic", "rare")
        if gear or i["rarity"] == "unique":
            exp += [l for l in desc if l not in exp and l not in imp]
            desc = []
        return imp, exp, desc

    def itembox(self, i):
        cls = item_class(i)[0]
        imp, exp, desc = self.item_lines(i)
        props = []
        if i["rarity"] != "unique" or not i.get("baseTypeId"):
            props.append(cls)
        if i.get("maxStackSize", 1) > 1:
            props.append(f"Stack Size: 1 / {i['maxStackSize']}")
        sockets = i.get("sockets")
        if sockets and sockets.get("maxCount"):
            props.append(f"Rune Sockets: {sockets.get('baseCount', 0)} (max {sockets['maxCount']})")
        if i.get("limitedTo"):
            props.append(f"Limited to: {i['limitedTo']}")
        if i.get("cost"):
            props.append(i["cost"] if re.match(r"^(Costs|Consumed)", i["cost"]) else f"Cost: {i['cost']}")
        ib = {"rarity": rarity_css(i), "name": i["name"]}
        if i.get("baseTypeId") and i["baseTypeId"] in self.item_title:
            base = self.c["items"][i["baseTypeId"]]["name"]
            ib["base"] = link(self.item_title[i["baseTypeId"]], base)
        elif i["rarity"] == "unique":
            ib["base"] = cls
        if props:
            ib["properties"] = props
        req = requirement_text(i.get("requirements"))
        if req:
            ib["requirements"] = req
        if imp:
            ib["implicits"] = imp
        if exp:
            ib["mods"] = exp
        if desc:
            ib["description"] = desc
        if i.get("foundCorrupted"):
            ib["corrupted"] = True
        if i.get("flavorText"):
            ib["flavour"] = i["flavorText"]
        if i.get("when"):
            ib["help"] = i["when"]
        return ib

    def gen_items(self):
        """Claim a page title for every item."""
        items = self.c["items"]
        # Claim titles: give the plain name to the most "basic" id when names repeat.
        names = Counter(i["name"] for i in items.values())
        for iid, i in sorted(items.items(), key=lambda kv: len(kv[0])):
            if names[i["name"]] > 1 and i["name"].lower() in self.titles:
                q = iid.replace("_", " ").replace(i["name"].lower().split()[-1], "").strip() or iid
                self.item_title[iid] = self.claim(i["name"], q)
            else:
                self.item_title[iid] = self.claim(i["name"], "item")
            self.add_term(i["name"], self.item_title[iid])

    def write_items(self):
        items = self.c["items"]
        uniques_by_base = defaultdict(list)
        for iid, i in items.items():
            if i.get("baseTypeId"):
                uniques_by_base[i["baseTypeId"]].append(iid)

        for iid, i in items.items():
            title = self.item_title[iid]
            cls, plural = item_class(i)
            rarity_word = {"common": "", "magic": "magic ", "rare": "rare ", "unique": "unique "}[i["rarity"]]
            cats = ["Items", plural]
            if i["rarity"] == "unique":
                cats.append("Unique items")
            elif "basetype" in (i.get("tags") or []):
                cats.append("Base types")
            if "combat" in (i.get("tags") or []):
                cats.append("Combat items")
            meta = {"categories": cats, "itembox": self.itembox(i), "navbox": "items"}
            seen = set()
            body = []
            if i["rarity"] == "unique" and i.get("baseTypeId") in self.item_title:
                base_title = self.item_title[i["baseTypeId"]]
                base_name = items[i["baseTypeId"]]["name"]
                body.append(f"**{i['name']}** is a unique {link(base_title, base_name)}, a {link(plural, cls.lower())}.")
            else:
                word = rarity_word or cls.lower()
                art = "an" if word[0] in "aeiou" else "a"
                body.append(f"**{i['name']}** is {art} {rarity_word}{link(plural, cls.lower())}.")
            kt = self.keyword_text(i["name"], title, seen)
            if kt:
                body.append(kt)
            desc = [l for l in (i.get("description") or "").split("\n") if l.strip()]
            if desc and i["rarity"] != "unique" and not kt:
                body.append(" ".join(self.autolink(l if l.endswith(".") else l + ".", title, seen) for l in desc))

            # Details table
            rows = [("Item class", link(plural, cls))]
            if i.get("slots"):
                rows.append(("Equipment slot", ", ".join(s.capitalize() for s in i["slots"])))
            size = i.get("size") or {}
            if size:
                rows.append(("Size", f"{size.get('w', 1)}×{size.get('h', 1)}"))
            if i.get("lootTier") is not None:
                rows.append(("Loot tier", i["lootTier"]))
            for t in i.get("tags") or []:
                if t in ARMOUR_TAG:
                    rows.append(("Armour type", f"{ARMOUR_TAG[t]} armour"))
            if i.get("command"):
                rows.append(("Chat command", f"`{i['command']}`"))
            skill = next((t.split(":", 1)[1] for t in i.get("tags") or [] if t.startswith("grants-skill:")), None)
            if skill and skill in self.skill_title:
                rows.append(("Grants skill", link(self.skill_title[skill])))
            rows.append(("Internal id", f"`{iid}`"))
            body.append("## Item details\n\n| Property | Value |\n|---|---|\n" +
                        "\n".join(f"| {cell(k)} | {cell(v)} |" for k, v in rows))

            if i.get("combatTriggers"):
                trig = "\n".join(f"- {t.get('when', '').replace('_', ' ')}: {t.get('behaviorKey', '')} "
                                 f"{json.dumps(t.get('params', {}))}" for t in i["combatTriggers"])
                body.append("## Combat triggers\n\n" + trig)

            mods_page = MOD_PAGE_FOR_CLASS.get(plural)
            if "basetype" in (i.get("tags") or []) and mods_page:
                restrict = [ARMOUR_TAG[t] for t in i.get("tags") or [] if t in ARMOUR_TAG]
                note = (f" Some modifiers are only for {restrict[0]} armour." if restrict else "")
                body.append(f"## Modifiers\n\nThis base type can roll the modifiers listed on "
                            f"{link(mods_page)}.{note}")
            if iid in uniques_by_base:
                lst = "\n".join(f"- {link(self.item_title[u])}" for u in sorted(uniques_by_base[iid]))
                body.append(f"## Unique items\n\nThese unique items use {i['name']} as their base type:\n\n{lst}")
            self.add(title, meta, "\n\n".join(body))

    # ---- item lists ---------------------------------------------------------
    def gen_item_lists(self):
        items = self.c["items"]
        by_class = defaultdict(list)
        for iid, i in items.items():
            by_class[item_class(i)[1]].append(iid)
        self.class_pages = sorted(by_class)
        for plural, ids in by_class.items():
            title = self.fixed(plural)
            ids.sort(key=lambda x: ((items[x].get("requirements") or {}).get("level", 0), items[x]["name"]))
            uniq = [x for x in ids if items[x]["rarity"] == "unique"]
            rest = [x for x in ids if items[x]["rarity"] != "unique"]
            body = [f"This page lists every {link('Category:' + plural, plural.lower())} item in the game "
                    f"(data version {self.version}). Hover over a name to see the item. Click a column heading to sort."]
            kt = self.keyword_text(plural.rstrip("s"), title, set()) or self.keyword_text(plural, title, set())
            if kt:
                body.insert(0, kt)
            gear = any(items[x].get("slots") for x in ids)
            if rest:
                if gear:
                    head = "| Name | Level | Str | Dex | Int | Implicit modifiers |\n|---|---|---|---|---|---|"
                    rows = []
                    for x in rest:
                        i = items[x]
                        r = i.get("requirements") or {}
                        imp = "<br>".join(mt.modifier_lines(i.get("implicits"))) or "—"
                        rows.append(f"| {tlink(self.item_title[x], i['name'])} | {r.get('level', '')} | "
                                    f"{r.get('strength', '')} | {r.get('dexterity', '')} | {r.get('intelligence', '')} | "
                                    f"{cell(imp)} |")
                else:
                    head = "| Name | Stack size | Effect |\n|---|---|---|"
                    rows = [f"| {tlink(self.item_title[x], items[x]['name'])} | {items[x].get('maxStackSize', 1)} | "
                            f"{cell(items[x].get('description') or '—')} |" for x in rest]
                body.append(f"## {'Base types' if gear else 'Items'}\n\n{head}\n" + "\n".join(rows))
            if uniq:
                rows = []
                for x in uniq:
                    i = items[x]
                    imp, exp, _ = self.item_lines(i)
                    base = items.get(i.get("baseTypeId"), {}).get("name", "")
                    stats = "<br>".join(imp + exp)
                    rows.append(f"| {tlink(self.item_title[x], i['name'])} | "
                                f"{tlink(self.item_title[i['baseTypeId']], base) if base else '—'} | "
                                f"{(i.get('requirements') or {}).get('level', '')} | {cell(stats)} |")
                body.append("## Unique items\n\n| Name | Base type | Level | Stats |\n|---|---|---|---|\n" + "\n".join(rows))
            self.add(title, {"categories": ["Lists", "Item lists"], "navbox": "items"}, "\n\n".join(body))

        # All uniques
        uniq = sorted((x for x, i in items.items() if i["rarity"] == "unique"), key=lambda x: items[x]["name"])
        rows = []
        for x in uniq:
            i = items[x]
            imp, exp, _ = self.item_lines(i)
            rows.append(f"| {tlink(self.item_title[x], i['name'])} | {cell(item_class(i)[0])} | "
                        f"{(i.get('requirements') or {}).get('level', '')} | {cell('<br>'.join(imp + exp))} |")
        title = self.fixed("List of unique items")
        self.add(title, {"categories": ["Lists", "Item lists"], "navbox": "items"},
                 f"There are **{len(uniq)}** unique items. Hover over a name to see the item.\n\n"
                 "| Name | Class | Level | Stats |\n|---|---|---|---|\n" + "\n".join(rows))

    # ---- affixes --------------------------------------------------------------
    def gen_modifiers(self):
        pages = defaultdict(list)  # page title -> [affix]
        for a in self.affixes:
            targets = set(a.get("itemTypes") or []) | {t for t in a.get("itemTags") or []
                                                        if t in SLOT_TO_MODPAGE or t == "jewellery"}
            if "jewellery" in targets:
                targets |= {"ring", "amulet", "belt"}
                targets.discard("jewellery")
            for t in targets:
                page = SLOT_TO_MODPAGE.get(t) or ("Jewel modifiers" if t.startswith("jewel") else None)
                if page:
                    pages[page].append(a)
        overview = []
        for page in sorted(pages):
            affs = pages[page]
            title = self.fixed(page)
            jewel = page == "Jewel modifiers"
            body = [f"These are the modifiers that can roll on {page.replace(' modifiers', '').lower()}. "
                    f"A higher tier number is a weaker version of the same modifier. Item level is the minimum "
                    f"item level needed to roll it."]
            for kind in ("prefix", "suffix"):
                rows = []
                for a in sorted((a for a in affs if a["type"] == kind),
                                key=lambda a: (a["modGroup"], a.get("tier", 0))):
                    lines = mt.modifier_lines(a["modifiers"], a.get("tags"), merge=True)
                    lines += [mt.flag_line(f) for f in a.get("flags") or []]
                    only = [ARMOUR_TAG[t] + " armour" for t in a.get("itemTags") or [] if t in ARMOUR_TAG]
                    if jewel:
                        only = [JEWEL_TYPES.get(t, t) for t in a.get("itemTypes") or []]
                    rows.append(f"| {cell(a['name'])} | {a.get('tier', '')} | {a.get('minItemLevel', '')} | "
                                f"{cell('<br>'.join(lines))} | {cell(', '.join(only) or '—')} | "
                                f"`{cell(a['modGroup'])}` |")
                if rows:
                    head = ("| Name | Tier | Item level | Stats | " + ("Jewel type" if jewel else "Only on") +
                            " | Group |\n|---|---|---|---|---|---|")
                    body.append(f"## {kind.capitalize()}es\n\n{head}\n" + "\n".join(rows))
            self.add(title, {"categories": ["Modifiers", "Lists"], "navbox": "items"}, "\n\n".join(body))
            overview.append(f"| {tlink(title)} | {sum(a['type'] == 'prefix' for a in affs)} | "
                            f"{sum(a['type'] == 'suffix' for a in affs)} |")
        body = []
        for name in ("Modifier", "Prefix", "Suffix", "Implicit Modifier", "Explicit Modifier", "Tier"):
            t = self.keyword_text(name, "Modifiers", set())
            if t:
                body.append(f"**{name}:** {t}")
        body.append("## Modifier lists\n\n| Page | Prefixes | Suffixes |\n|---|---|---|\n" + "\n".join(overview))
        self.add(self.fixed("Modifiers"), {"categories": ["Modifiers"], "navbox": "items"},
                 "\n\n".join(body))

    # ---- skills, buffs, keystones, notables -------------------------------
    def gen_skills(self):
        self.skill_title = {}
        for sid, s in self.c.get("skills", {}).items():
            self.skill_title[sid] = self.claim(s["name"], "skill")
            self.add_term(s["name"], self.skill_title[sid])

    def write_skills(self):
        granted = defaultdict(list)
        for iid, i in self.c["items"].items():
            for t in i.get("tags") or []:
                if t.startswith("grants-skill:"):
                    granted[t.split(":", 1)[1]].append(iid)
        rows = []
        for sid, s in self.c.get("skills", {}).items():
            title = self.skill_title[sid]
            cost = s.get("cost") or {}
            props = [f"Cost: {cost.get('amount', 0)} {cost.get('resource', 'mana').capitalize()}"]
            target = (s.get("target") or {}).get("kind", "")
            props.append("Target: " + {"self": "Yourself", "chat_user": "A player in chat"}.get(target, target))
            lines = (s.get("description") or "").split("\n")
            ib = {"rarity": "skill", "name": s["name"], "properties": props, "mods": lines}
            if s.get("requiresItemGrant"):
                ib["help"] = "Granted by an item. Usable only while that item is equipped."
            seen = set()
            body = [f"**{s['name']}** is a [[Skill|skill]]."]
            kt = self.keyword_text(s["name"], title, seen)
            if kt:
                body.append(kt)
            if granted.get(sid):
                body.append("## Granted by\n\n" + "\n".join(f"- {link(self.item_title[i])}" for i in granted[sid]))
            self.add(title, {"categories": ["Skills"], "itembox": ib, "navbox": "mechanics"}, "\n\n".join(body))
            rows.append(f"| {tlink(title)} | {cost.get('amount', 0)} | {cell(s.get('description', ''))} |")
        self.add(self.fixed("List of skills"), {"categories": ["Lists", "Skills"], "navbox": "mechanics"},
                 "| Skill | Mana cost | Effect |\n|---|---|---|\n" + "\n".join(rows))

    def gen_buffs(self):
        self.buff_title = {}
        for bid, b in self.c.get("buffs", {}).items():
            self.buff_title[bid] = self.claim(b["name"], "buff")
            self.add_term(b["name"], self.buff_title[bid])

    def write_buffs(self):
        rows = []
        for bid, b in self.c.get("buffs", {}).items():
            title = self.buff_title[bid]
            debuff = b.get("category") == "debuff"
            kind = "Curse" if b.get("curse") else ("Debuff" if debuff else "Buff")
            props = [kind]
            if b.get("defaultDurationMs"):
                props.append(f"Duration: {fmt_ms(b['defaultDurationMs'])}")
            if b.get("stackMode"):
                props.append("Stacking: " + re.sub(r"([A-Z])", r" \1", b["stackMode"]).strip())
            lines = [l for l in (b.get("description") or "").split("\n") if l]
            if not lines:
                lines = mt.modifier_lines([{**m, "min": m.get("value", m.get("bps")), "max": m.get("value", m.get("bps"))}
                                           for m in b.get("modifiers") or []], merge=True)
            ib = {"rarity": "debuff" if debuff else "buff", "name": b["name"], "properties": props, "mods": lines}
            seen = set()
            body = [f"**{b['name']}** is a [[{'Debuff' if debuff else 'Buff'}|{kind.lower()}]]."]
            kt = self.keyword_text(b["name"], title, seen)
            if kt:
                body.append(kt)
            self.add(title, {"categories": ["Debuffs" if debuff else "Buffs"], "itembox": ib, "navbox": "mechanics"},
                     "\n\n".join(body))
            rows.append(f"| {tlink(title)} | {kind} | {cell(fmt_ms(b['defaultDurationMs']) if b.get('defaultDurationMs') else '—')} | "
                        f"{cell('<br>'.join(lines))} |")
        self.add(self.fixed("List of buffs and debuffs"),
                 {"categories": ["Lists", "Buffs", "Debuffs"], "navbox": "mechanics"},
                 "| Name | Kind | Duration | Effect |\n|---|---|---|---|\n" + "\n".join(rows))

    def gen_passives(self):
        nodes = self.c["tree"]["nodes"]
        self.node_title = {}
        for nid, n in nodes.items():
            if n["type"] in ("keystone", "notable"):
                self.node_title[nid] = self.claim(n["displayName"], n["type"])
                if n["type"] == "keystone":
                    self.add_term(n["displayName"], self.node_title[nid])

    def write_passives(self):
        nodes = self.c["tree"]["nodes"]
        ks_rows, nt_rows = [], []
        attr_names = Counter()
        for nid, n in nodes.items():
            if n["type"] not in ("keystone", "notable"):
                continue
            title = self.node_title[nid]
            kind = n["type"]
            lines = [l for l in (n.get("description") or "").split("\n") if l]
            ib = {"rarity": kind, "name": n["displayName"],
                  "properties": ["Keystone" if kind == "keystone" else "Notable Passive Skill"], "mods": lines}
            if n.get("cost"):
                ib["properties"].append(n["cost"])
            if n.get("flavour"):
                ib["flavour"] = n["flavour"]
            if n.get("when"):
                ib["help"] = n["when"]
            seen = set()
            body = [f"**{n['displayName']}** is a {link('Category:Keystones', 'keystone') if kind == 'keystone' else link('Category:Notable passives', 'notable passive skill')} "
                    f"on the {link('Passive Skill Tree')}."]
            kt = self.keyword_text(n["displayName"], title, seen)
            if kt:
                body.append(kt)
            neighbours = [nodes[e] for e in n.get("edges", []) if e in nodes]
            if neighbours:
                body.append("## Connected nodes\n\n" + "\n".join(
                    f"- {link(self.node_title[x['id']]) if x['id'] in self.node_title else x['displayName']}"
                    f" ({x['type']}){': ' + x['description'].replace(chr(10), '; ') if x.get('description') else ''}"
                    for x in neighbours))
            if n.get("command"):
                body.append(f"Chat command: `{n['command']}`")
            body.append(f"Internal id: `{nid}`. [View on the tree map](../Passive_Skill_Tree/#node={nid}).")
            self.add(title, {"categories": ["Keystones" if kind == "keystone" else "Notable passives", "Passive skills"],
                             "itembox": ib, "navbox": "passives"}, "\n\n".join(body))
            row = f"| {tlink(title)} | {cell('<br>'.join(lines))} |"
            (ks_rows if kind == "keystone" else nt_rows).append((n["displayName"].lower(), row))
            attr_names[n.get("attribute")] += 1
        ks_rows.sort()
        nt_rows.sort()
        self.add(self.fixed("List of keystones"), {"categories": ["Lists", "Keystones"], "navbox": "passives"},
                 "| Keystone | Effect |\n|---|---|\n" + "\n".join(r for _, r in ks_rows))
        self.add(self.fixed("List of notable passives"),
                 {"categories": ["Lists", "Notable passives"], "navbox": "passives"},
                 "| Notable | Effect |\n|---|---|\n" + "\n".join(r for _, r in nt_rows))

        # Tree page + data for the interactive map
        counts = Counter(n["type"] for n in nodes.values())
        meta = self.c["tree"].get("metadata", {})
        body = [
            f"The **Passive Skill Tree** is where players spend Passive Skill Points. It has "
            f"{len(nodes)} nodes: {counts['small']} small passives, {counts['notable']} "
            f"{link('List of notable passives', 'notables')}, {counts['keystone']} "
            f"{link('List of keystones', 'keystones')}, {counts['jewel']} jewel sockets and "
            f"{counts['gateway']} gateways. {meta.get('description', '')}",
            "Drag to move, scroll or pinch to zoom, and hover over a node to read it. Search to highlight nodes.",
            '<div id="tree-map"><div class="tree-toolbar"><input type="search" id="tree-search" '
            'placeholder="Search passives…" autocomplete="off"><span id="tree-count"></span>'
            '<span class="tree-legend"><i class="lg-small"></i>Small <i class="lg-notable"></i>Notable '
            '<i class="lg-keystone"></i>Keystone <i class="lg-jewel"></i>Jewel socket</span></div>'
            '<svg id="tree-svg"></svg><div id="tree-tip" hidden></div></div>',
        ]
        kt = self.keyword_text("Passive Skill", "Passive Skill Tree", set())
        if kt:
            body.insert(1, kt)
        self.add(self.fixed("Passive Skill Tree"),
                 {"categories": ["Passive skills"], "navbox": "passives", "notoc": True, "body_class": "wide"},
                 "\n\n".join(body))

        tree = {"nodes": [], "edges": []}
        groups = self.c["tree"]["groups"]
        radii = [0, 82, 162, 335, 493, 662, 846]
        per_orbit = [1, 6, 16, 16, 40, 72, 72]
        import math
        pos = {}
        for nid, n in nodes.items():
            p = n["placement"]
            g = groups.get(p["group"], {"x": 0, "y": 0})
            o = p.get("orbit", 0)
            ang = 2 * math.pi * p.get("slot", 0) / per_orbit[o]
            x = g["x"] + radii[o] * math.sin(ang)
            y = g["y"] - radii[o] * math.cos(ang)
            pos[nid] = (round(x), round(y))
            entry = {"i": nid, "x": pos[nid][0], "y": pos[nid][1], "t": n["type"], "n": n["displayName"],
                     "d": n.get("description", "")}
            if nid in self.node_title:
                entry["u"] = "wiki/" + self.node_title[nid].replace(" ", "_") + "/"
            tree["nodes"].append(entry)
        done = set()
        for nid, n in nodes.items():
            for e in n.get("edges", []):
                if e in nodes and (e, nid) not in done:
                    done.add((nid, e))
                    tree["edges"].append([nid, e])
        tree["start"] = self.c["tree"].get("startNodes", [])
        self.static["tree.json"] = tree

    # ---- lootbox tree, challenges, rules ---------------------------------
    def gen_lootbox_tree(self):
        lt = self.c.get("lootboxTree", [])
        by_branch = defaultdict(list)
        names = {n["id"]: n["displayName"] for n in lt}
        for n in lt:
            by_branch[n["branch"]].append(n)
        body = []
        kt = self.keyword_text("Lootbox Tree", "Lootbox Tree", set())
        if kt:
            body.append(kt)
        body.append(f"The Lootbox Tree has {len(lt)} nodes in {len(by_branch) - 1} branches.")
        for branch, ns in sorted(by_branch.items(), key=lambda kv: (kv[0] != "root", kv[0])):
            ns.sort(key=lambda n: (n.get("stage", 0), n["displayName"]))
            rows = [f"| {cell(n['displayName'])} | {cell(n['kind'])} | {n.get('stage', '')} | "
                    f"{cell(n.get('description') or '—')} | {cell(', '.join(names.get(x, x) for x in n.get('needs', [])) or '—')} |"
                    for n in ns]
            body.append(f"## {branch.capitalize()}\n\n| Node | Kind | Stage | Effect | Requires |\n"
                        f"|---|---|---|---|---|\n" + "\n".join(rows))
        self.add(self.fixed("Lootbox Tree"), {"categories": ["Lootboxes", "Passive skills"], "navbox": "passives"},
                 "\n\n".join(body))

    def gen_challenges(self):
        rows = [f"| {cell(c['name'])} | {cell(c.get('description', ''))} | {c.get('passivePoints', 0)} | "
                f"{cell(c.get('source', ''))} |" for c in self.c.get("challenges", {}).values()]
        body = []
        kt = self.keyword_text("League Challenges", "League challenges", set()) or \
            self.keyword_text("Challenge", "League challenges", set())
        if kt:
            body.append(kt)
        body.append("| Challenge | Requirement | Passive points | Source |\n|---|---|---|---|\n" + "\n".join(rows))
        self.add(self.fixed("League challenges"), {"categories": ["Progression"], "navbox": "mechanics"},
                 "\n\n".join(body))

    def gen_rules(self):
        r = self.c.get("rules", {})
        body = [f"These are the numbers the game runs on, taken from game data version **{self.version}**."]
        ch = (self.c.get("characters") or {}).get("viewer")
        if ch:
            rows = [f"| {cell(mt.humanize(k))} | {mt.ee(v)} |" for k, v in ch.get("baseStats", {}).items()]
            body.append(f"## Starting character\n\n{self.autolink(ch.get('summary', ''), 'Game rules')}\n\n"
                        "| Stat | Base value |\n|---|---|\n" + "\n".join(rows))
        attrs = r.get("attributes") or {}
        if attrs.get("scaling"):
            rows = []
            for s in attrs["scaling"]:
                g = s["grantedModifier"]
                text = mt.line(s["targetStat"], g.get("value", 0), g.get("kind"))
                rows.append(f"| {cell(mt.FLAT_LABELS.get(s['sourceStat'], s['sourceStat'].capitalize()))} | "
                            f"{s['perPointsOfSource']} | {cell(text)} |")
            base = ", ".join(f"{v} {k.capitalize()}" for k, v in (attrs.get("base") or {}).items())
            body.append(f"## Attributes\n\nEvery player starts with {base}.\n\n"
                        "| Attribute | Every | Grants |\n|---|---|---|\n" + "\n".join(rows))
        caps = r.get("statCaps") or {}
        if caps:
            rows = [f"| {cell(mt.humanize(k))} | `{k}` | {cell(mt.ee(v / 100) + '%' if k.endswith('Bps') else mt.ee(v))} |"
                    for k, v in caps.items() if isinstance(v, (int, float))]
            body.append("## Stat caps\n\n| Stat | Key | Cap |\n|---|---|---|\n" + "\n".join(rows))

        def dump(name, obj):
            rows = []
            for k, v in obj.items():
                if isinstance(v, (dict, list)):
                    v = json.dumps(v, ensure_ascii=False)
                    if len(v) > 240:
                        v = v[:240] + "…"
                    v = f"`{v}`"
                rows.append(f"| `{k}` | {cell(v)} |")
            return f"## {name}\n\n| Setting | Value |\n|---|---|\n" + "\n".join(rows)
        for key in r:
            if key in ("statCaps", "attributes"):
                continue
            if isinstance(r[key], dict):
                body.append(dump(re.sub(r"([A-Z])", r" \1", key).strip().capitalize(), r[key]))
        self.add(self.fixed("Game rules"), {"categories": ["Mechanics"], "navbox": "mechanics"},
                 "\n\n".join(body))

    # ---- glossary (keywords) ---------------------------------------------
    def gen_glossary_titles(self):
        self.kw_title = {}
        for k in self.c.get("keywords", []):
            existing = self.titles.get(k["name"].lower())
            if existing:  # merged into an item/skill/buff/keystone page
                self.kw_title[k["id"]] = existing
            elif k.get("text"):
                self.kw_title[k["id"]] = self.claim(k["name"], GROUPS.get(k["group"], (k["group"],))[0].lower())
            else:
                continue
            for term in [k["name"]] + list(k.get("forms") or []):
                self.add_term(term, self.kw_title[k["id"]])

    def write_glossary(self):
        by_group = defaultdict(list)
        for k in self.c.get("keywords", []):
            title = self.kw_title.get(k["id"])
            if not title or title in self.pages:
                continue
            group_name = GROUPS.get(k["group"], (k["group"].capitalize(),))[0]
            seen = set()
            body = ["\n\n".join(self.autolink(p, title, seen) for p in k["text"].split("\n\n"))]
            if k.get("lines"):
                body.append("\n".join(f"- {{{{c|mod|{l}}}}}" for l in k["lines"]))
            if k.get("tags"):
                body.append("**Tags:** " + ", ".join(self.autolink(t.replace("_", " ").title(), title, seen)
                                                     for t in k["tags"]))
            if k.get("carriers"):
                body.append("**Includes:** " + ", ".join(
                    link(self.titles[c.lower()], c) if c.lower() in self.titles else c for c in k["carriers"]))
            meta = {"categories": ["Mechanics", group_name], "navbox": "mechanics"}
            if k.get("caption"):
                meta["summary"] = f"{k['caption']}. {k['text'][:200]}"
            self.add(title, meta, "\n\n".join(body))
            by_group[group_name].append(title)
        # Glossary index
        body = ["Every game term with a description, grouped by topic. Terms used in descriptions across "
                "the wiki link here."]
        for g in sorted(by_group):
            body.append(f"## {g}\n\n" + " · ".join(link(t) for t in sorted(by_group[g], key=str.lower)))
        self.add(self.fixed("Glossary"), {"categories": ["Mechanics"], "navbox": "mechanics"},
                 "\n\n".join(body))

    def merge_keywords(self):
        """Put a game term's description on the page that shares its name, if it isn't there yet."""
        for k in self.c.get("keywords", []):
            title = self.kw_title.get(k["id"])
            if not title or title not in self.pages or not k.get("text"):
                continue
            meta, body = self.pages[title]
            if k["text"][:40] in body or k["text"].split("\n")[0][:40] in body:
                continue
            seen = set(re.findall(r"\[\[([^\]|]+)", body))
            text = "\n\n".join(self.autolink(p, title, seen) for p in k["text"].split("\n\n"))
            parts = body.split("\n\n", 1)
            if parts[0].startswith(("|", "#")):
                body = text + "\n\n" + body
            else:
                body = parts[0] + "\n\n" + text + ("\n\n" + parts[1] if len(parts) > 1 else "")
            self.pages[title] = (meta, body)

    # ---- main --------------------------------------------------------------
    def run(self):
        self.static = {}
        # 1. claim titles (order decides who gets the plain name)
        self.gen_skills()
        self.gen_buffs()
        self.gen_passives()
        self.gen_items()
        for name in FIXED_PAGES + sorted({item_class(i)[1] for i in self.c["items"].values()}) + \
                sorted(set(SLOT_TO_MODPAGE.values()) | {"Jewel modifiers"}):
            self.fixed(name)
        self.gen_glossary_titles()
        self.build_linker()
        # 2. write pages
        self.write_items()
        self.write_skills()
        self.write_buffs()
        self.write_passives()
        self.gen_item_lists()
        self.gen_modifiers()
        self.gen_lootbox_tree()
        self.gen_challenges()
        self.gen_rules()
        self.write_glossary()
        self.merge_keywords()
        self.static["game.json"] = {
            "version": self.version,
            "counts": {
                "items": len(self.c["items"]),
                "uniques": sum(i["rarity"] == "unique" for i in self.c["items"].values()),
                "affixes": len(self.affixes),
                "passives": len(self.c["tree"]["nodes"]),
                "keystones": sum(n["type"] == "keystone" for n in self.c["tree"]["nodes"].values()),
                "keywords": len(self.c.get("keywords", [])),
            },
        }


FIXED_PAGES = ["Passive Skill Tree", "Lootbox Tree", "Game rules", "Glossary", "Modifiers",
               "League challenges", "List of unique items", "List of skills", "List of buffs and debuffs",
               "List of keystones", "List of notable passives"]

AUTOLINK_SKIP = {"More", "Less", "Increased", "Reduced", "Normal", "Lucky", "Unlucky", "Rare",
                 "Magic", "Unique", "Stash", "Chat", "Media", "Skill", "Skills", "Item", "Items"}

GROUPS = {  # keyword group -> (category name,)
    "wording": ("Wording",), "attributes": ("Attributes",), "ban": ("Timeouts and bans",),
    "media": ("Media",), "mediaTypes": ("Media types",), "charges": ("Charges",), "chat": ("Chat",),
    "items": ("Item mechanics",), "crafting": ("Crafting",), "progression": ("Progression",),
    "loot": ("Loot",), "marbles": ("Pawn races",), "combat": ("Combat",), "site": ("Hideout",),
    "tags": ("Tags",), "skills": ("Skills",), "buffs": ("Buffs",), "keystones": ("Keystones",),
}
SLOT_TO_MODPAGE = {
    "head": "Helmet modifiers", "body": "Body armour modifiers", "gloves": "Glove modifiers",
    "feet": "Boot modifiers", "belt": "Belt modifiers", "ring": "Ring modifiers", "amulet": "Amulet modifiers",
}
MOD_PAGE_FOR_CLASS = {
    "Helmets": "Helmet modifiers", "Body Armours": "Body armour modifiers", "Gloves": "Glove modifiers",
    "Boots": "Boot modifiers", "Belts": "Belt modifiers", "Rings": "Ring modifiers",
    "Amulets": "Amulet modifiers", "Jewels": "Jewel modifiers",
}


def write_output(gen):
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "pages").mkdir(parents=True)
    (OUT / "static").mkdir(parents=True)
    used = set()
    for title, (meta, body) in gen.pages.items():
        name = re.sub(r'[\\/:*?"<>|]', "_", title.replace(" ", "_"))
        while name.lower() in used:
            name += "_"
        used.add(name.lower())
        text = "---\n" + yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=10000) + "---\n" + body + "\n"
        (OUT / "pages" / f"{name}.md").write_text(text, encoding="utf-8")
    for name, obj in gen.static.items():
        (OUT / "static" / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(gen.pages)


def main(do_fetch=False):
    if do_fetch:
        fetch()
    if not CONTENT.exists():
        print("No data/content.json. Run: python generate.py --fetch")
        sys.exit(1)
    data = json.loads(CONTENT.read_text(encoding="utf-8"))
    gen = Gen(data)
    gen.run()
    n = write_output(gen)
    print(f"Generated {n} pages from game data version {gen.version}")
    return gen


if __name__ == "__main__":
    main("--fetch" in sys.argv)
