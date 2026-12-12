---
title: Editing guide
categories: [Help]
---
The wiki has two kinds of pages:

- **Generated pages:** every item, unique, modifier list, passive skill, skill, buff and glossary term. These are made by `generate.py` from the game's public data (`GET https://potc.quin69.tv/api/v1/content`, saved in `data/content.json`). GitHub Actions downloads fresh data every day, so they follow each patch. Don't edit these by hand; your changes would be overwritten.
- **Hand-written pages:** plain [Markdown](https://www.markdownguide.org/basic-syntax/) files in the `pages/` folder, such as guides, builds and this page. If a hand-written page has the same title as a generated one, it replaces it. The **Write page** tab on a generated page starts one.

When a change is pushed to the `main` branch, GitHub Actions rebuilds the site and publishes it.

## Creating a page

Make a new file in `pages/` named after the article, with underscores for spaces, e.g. `pages/Leveling_guide.md`:

```
---
title: Leveling guide
categories: [Guides]
aliases: [Leveling]
navbox: passives
---
This guide covers leveling a new character. Link to game
terms like [[Ban Armour]] and the [[Passive Skill Tree]].

## First steps
...
```

Everything between the `---` lines is the *front matter*. Everything after it is the article.

| Field | Purpose |
|---|---|
| `title` | Page title. Defaults to the file name. |
| `categories` | List of categories. Category pages are made automatically. |
| `aliases` | Other names. Links and searches using them go to this page. |
| `navbox` | Name (or list of names) of navboxes from `data/navboxes.yml`: `items`, `passives` or `mechanics`. |
| `infobox` | The info panel at the top right. See below. |
| `itembox` | An in-game style item tooltip. See below. |
| `summary` | Optional text shown in search results. |
| `notoc` | Set to `true` to hide the table of contents. |

## Wiki links

- `[[Ban Armour]]` links to a page. Case doesn't matter, and spaces and underscores are the same.
- `[[Ban Armour|armour]]` links with different text.
- `[[Game rules#Stat caps]]` links to a section.
- `[[Category:Unique items]]` links to a category page.
- Links to pages that don't exist show up <a class="new">red</a>, and clicking one opens a new-file form on GitHub.
- Links to pages with an item box take the item's rarity colour, and you can hover over them to see the item, e.g. [[The Doorframe]] or [[Fent User]].

## Templates

| Template | Result |
|---|---|
| `{{main|Passive Skill Tree}}` | A "Main article" note |
| `{{see also|Ban Armour|Ban Shield}}` | A "See also" note |
| `{{quote|Text|Speaker}}` | A centred quotation |
| `{{c|mod|+10 to maximum Life}}` | Coloured text: {{c|mod|+10 to maximum Life}} (`mod`, `unique`, `rare`, `magic`, `currency`, `flavour`, `cursed`, `value`, `label`) |
| `{{itemtable|Unique items}}` | A table of every item in a category |
| `{{game|version}}` | The game data version ({{game|version}}). Also `items`, `uniques`, `affixes`, `passives`, `keystones` |
| `{{cattable|Guides|Author}}` | A table of infobox fields for every page in a category |
| `{{pagelist|Keystones}}` | A list of the pages in a category |
| `{{itembox|The Doorframe}}` | Shows another page's item box |
| `{{pagecount}}` | The number of articles ({{pagecount}}) |

## Infoboxes

```
infobox:
  image: tree_build.png      # optional, file in static/images/
  caption: The finished tree # optional
  Author: someone            # a row with no section heading
  Build:                     # a section heading…
    Keystone: "[[Fent User]]"     # …and its rows
    Uniques: [The Doorframe, Convictions]   # a list is shown one per line
```

Wiki links in YAML must be in quotes, because `[` means a list in YAML.

## Item boxes

```
itembox:
  rarity: unique        # normal, magic, rare, unique, currency, keystone, notable, skill, buff, debuff
  name: The Doorframe
  base: Champion's Helm     # second header line (unique/rare)
  properties:
    - "Helmet"
    - "Rune Sockets: 0 (max 1)"        # "Label: value"
  requirements: Level 55, 114 Str
  implicits: [+(290-352) to Ban Armour]
  mods:
    - (8-14)% increased Ban Armour
  description: [White text, as on currency]
  corrupted: false      # true adds a red "Corrupted" line
  flavour: |
    Line one of italic flavour text
    Line two
  help: Gray help text at the bottom.
```

## Building locally

```
pip install -r requirements.txt
python build.py --fetch --serve   # download the latest game data, build, serve
```

Then open <http://localhost:8000>. The build prints warnings for red links, unknown templates and duplicate titles.
