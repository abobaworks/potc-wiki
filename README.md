# PoTC Wiki

An unofficial wiki for **Path of Twitch Chat** (potc.quin69.tv), styled like the Path of Exile wiki. It has item boxes with rarity colours, hover tooltips on item links, an interactive passive tree, sortable tables, categories and search. It's built as a static site and hosted free on GitHub Pages.

Most pages are **generated from the game's public data** at `GET https://potc.quin69.tv/api/v1/content`:

| Generated | From |
|---|---|
| A page per item (285), with an in-game style item box | `items` |
| Item class lists (Helmets, Rings, Currency …) and the list of uniques | `items` |
| Modifier tables per item class (prefixes, suffixes, tiers, item levels) | `affixes` |
| Keystone and notable pages, an interactive tree map | `tree` |
| Skills, buffs and debuffs | `skills`, `buffs` |
| A glossary page per game term, linked automatically from other pages | `keywords` |
| Lootbox Tree, League challenges, Game rules (stat caps, scaling) | `lootboxTree`, `challenges`, `rules` |

Modifier text such as `(8-14)% increased Ban Armour` is produced by `modtext.py`, a port of the game client's own wording rules. It reproduces the game's descriptions for all 1,106 passive nodes that have modifiers.

## Publish on GitHub Pages

1. Create a repository on GitHub and push this folder to its `main` branch:
   ```
   git init -b main
   git add .
   git commit -m "Initial wiki"
   git remote add origin https://github.com/<you>/potc-wiki.git
   git push -u origin main
   ```
2. On GitHub, open **Settings → Pages** and set **Source** to **GitHub Actions**.
3. `.github/workflows/deploy.yml` builds and deploys on every push and once a day. Each build downloads the latest game data, so the wiki follows patches without you doing anything. If the API is unreachable it uses the saved `data/content.json`.

The site appears at `https://<you>.github.io/potc-wiki/`.

## Editing

- **Hand-written pages** (guides, builds, notes) go in `pages/` as Markdown. A hand-written page with the same title as a generated one replaces it.
- **Generated pages** shouldn't be edited directly. Change `generate.py` to change all pages of a kind.
- The in-wiki **Editing guide** (`pages/Editing_guide.md`) covers wiki links, templates, infoboxes and item boxes.

| Path | What it is |
|---|---|
| `pages/` | Hand-written articles. `Main_Page.md` is the home page. |
| `data/content.json` | Saved copy of the game data |
| `generate.py` | Turns the game data into pages (`_generated/`) |
| `modtext.py` | Modifier wording (stat keys to text) |
| `build.py` | Renders all pages into the static site (`_site/`) |
| `data/navboxes.yml`, `data/categories.yml` | Navboxes and category descriptions |
| `static/` | CSS, JS (search, tooltips, tree map), logo |
| `templates/base.html` | Page layout |
| `wiki.yml` | Site name, tagline, repo for edit/history links |

## Build locally

```
pip install -r requirements.txt
python build.py --fetch --serve   # download latest data, build, serve at http://localhost:8000
python build.py                   # build from the saved data
```

The build warns about red links, unknown templates and duplicate titles.

Path of Twitch Chat is a game by its own creators; this wiki is a fan project and not affiliated with it.
