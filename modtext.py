"""
Turns PoTC modifier data into the text the game shows, e.g.
    {"key": "banArmorFlat", "kind": "AddPct", "min": 800, "max": 1400}
        -> "(8-14)% increased Ban Armour"

This is a port of the wording rules in the potc.quin69.tv web client.
Stats it doesn't know fall back to a readable version of the stat key.
"""
import re

# redemption_type:<x> tag -> display name
REDEMPTION = {
    "tts": "TTS", "resub_tts": "Resub TTS", "ai_song": "AI Song", "mediashare": "Mediashare",
    "camfx": "CamFX", "camfx_attachment": "Attachment", "camfx_ai_filter": "AI Filter",
    "camfx_mask": "Mask", "voicefx": "VoiceFX", "add_emote": "Add Emote", "show_emote": "Show Emote",
    "emote_overlay": "Emote Overlay", "emote_only": "Emote Only", "message_overlay": "Message Overlay",
    "sfx": "SFX", "song": "Song Request", "message": "Message", "skip": "Skip", "blacklist": "Blacklist",
    "filter": "Filter", "emote": "Emote", "media": "Media", "main_overlay": "Main Overlay Media",
    "skill": "Skill Effect", "buff": "Buff", "stun": "Stun", "gift_wall": "Gift Wall",
    "spillover": "Spillover", "boost": "Boost", "emote_effect_comet": "Comet",
    "emote_effect_rain": "Rain", "emote_effect_explosion": "Explosion",
    "emote_effect_fountain": "Fountain", "emote_effect_float": "Float",
    "emote_effect_random": "a random Emote Effect",
}
TRIGGERS = {
    "media_skipped": "your Media is Skipped", "refund": "you Refund a Redemption",
    "charge_spent": "you spend a Charge", "skill_used": "you use a Skill",
    "stun_avoided": "you Avoid a Stun",
}
PER_SOURCES = {
    "level": ("Level", "Levels"), "uniques": ("Unique item equipped", "Unique items equipped"),
    "keystones": ("Allocated Keystone", "Allocated Keystones"),
    "corruptedItems": ("Corrupted item equipped", "Corrupted items equipped"),
    "runes": ("Rune affecting you", "Runes affecting you"),
    "corruptedJewels": ("Corrupted Jewel affecting you", "Corrupted Jewels affecting you"),
    "strength": ("Strength", "Strength"), "dexterity": ("Dexterity", "Dexterity"),
    "intelligence": ("Intelligence", "Intelligence"), "luck": ("Luck", "Luck"),
    "maxMana": ("maximum Mana", "maximum Mana"), "banArmour": ("Ban Armour", "Ban Armour"),
}
FLAT_LABELS = {  # "+X to <label>"
    "maxLife": "maximum Life", "maxMana": "maximum Mana", "banShieldFlat": "maximum Ban Shield",
    "banArmorFlat": "Ban Armour", "banEvasionRatingFlat": "Ban Evasion Rating", "luck": "Luck",
    "strength": "Strength", "dexterity": "Dexterity", "intelligence": "Intelligence",
    "chatLengthFlat": "maximum Chat Length", "emotesPerMessageFlat": "maximum Emotes per Message",
    "gifsPerDayFlat": "maximum GIFs per 24 Hours", "audioLayersFlat": "maximum Audio Layers",
    "videoLayersFlat": "maximum Video Layers",
}
LOCAL_LABELS = {"banShieldFlat": "Ban Shield"}
PLUS_PCT = {  # "+X% to <label>"
    "banResistanceBps": "Ban Resistance", "maximumBanResistanceBps": "maximum Ban Resistance",
    "skipAvoidanceBps": "Skip Avoidance", "luckChanceBps": "Luck Chance",
}
INCREASED = {  # "X% increased <label>"
    "experienceBps": "Experience gain", "lootQuantityBps": "Quantity of Items found in Lootboxes",
    "goldFoundBps": "Gold found in Lootboxes", "marbleSizeBps": "Pawn Size",
    "marbleSpeedBps": "Pawn Speed", "marbleWeightBps": "Pawn Weight", "messageSizeBps": "Message Size",
    "toxicityMultiplierBps": "Toxicity gained",
    "songSkipVotesNeededBps": "quinSkip Votes required to Skip your Song Requests",
    "stunRecoveryBps": "Stun Recovery",
}
LOOT_CHANCE = {
    "lootCurrencyChanceBps": "Currency", "lootConsumablesChanceBps": "Consumables",
    "lootGearChanceBps": "Gear", "lootJewelryChanceBps": "Jewellery", "lootUniqueChanceBps": "Uniques",
}
REDUCED = {  # positive value reads as "reduced"
    "skillManaCostReductionBps": "Mana Cost of Skills",
    "reducedAttributeRequirementsBps": "Attribute Requirements",
    "goldRespecCostReductionBps": "Gold Cost of Refunding Passive Skills",
    "slopGoldCostReductionBps": "Gold Cost of AI Slop Machine jobs",
}
MORE = {"goldMoreBps": "Gold gained"}
REGEN = {"lifeRegenPerMinute": "Life", "manaRegenPerMinute": "Mana"}
CONVERSIONS = ["conversionBps", "gainAsExtraBps", "chargeConversionFlat", "chargeGainInsteadFlat",
               "chargeEchoChanceBps", "chargeMaximumEqualFlat"]
CONVERSION_NAMES = {
    "conversionBps": "Conversion", "gainAsExtraBps": "Gain as Extra",
    "chargeConversionFlat": "maximum Charges Converted", "chargeGainInsteadFlat": "Charges gained instead",
    "chargeEchoChanceBps": "chance to gain a Charge when you spend a Charge",
    "chargeMaximumEqualFlat": "maximum Charges made equal",
}
CONV_STAT_LABELS = {
    "maxLife": "maximum Life", "maxMana": "maximum Mana", "banShieldFlat": "maximum Ban Shield",
    "banArmorFlat": "Ban Armour", "banEvasionRatingFlat": "Ban Evasion Rating", "strength": "Strength",
    "dexterity": "Dexterity", "intelligence": "Intelligence", "luck": "Luck",
}
FLAGS = {
    "CANNOT_BE_STUNNED": "You cannot be Stunned",
    "CANNOT_BE_TREETARDED": "Treetarded cannot be inflicted on you",
    "DEAD_MAN_WALKING": "You are unaffected by the Timeout Experience Penalty",
}
ATTRS = ["strength", "dexterity", "intelligence"]
DEFENCES = ["banArmorFlat", "banEvasionRatingFlat", "banShieldFlat"]
NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def ee(x):
    if float(x).is_integer():
        return str(int(x))
    return f"{round(x, 2):g}"


def sign(x):
    return "+" if x >= 0 else ""


def plural(n, word, many=None):
    return word if abs(n) == 1 else (many or word + "s")


def article(word):
    return "an" if re.match(r"^([AEIOU]|SFX)", word) else "a"


def humanize(key):
    key = re.sub(r"(Bps|Flat)$", "", key)
    return re.sub(r"([A-Z])", r" \1", key).strip().capitalize()


def tag_value(tags, prefix):
    for t in tags or []:
        if t.startswith(prefix):
            return t[len(prefix):]
    return None


def redemption_name(tags):
    t = tag_value(tags, "redemption_type:")
    return REDEMPTION.get(t, t) if t else None


def trigger_suffix(tags):
    t = tag_value(tags, "on:")
    return f" when {TRIGGERS[t]}" if t in TRIGGERS else ""


def is_percent(stat, kind=None, percent=False):
    return kind in ("AddPct", "MorePct") or bool(percent) or stat.endswith("Bps")


def pct_word(v, label, more=False):
    word = ("less" if more else "reduced") if v < 0 else ("more" if more else "increased")
    return f"{ee(abs(v))}% {word} {label}"


def per_text(per):
    every = per.get("every", 1)
    n = "" if every == 1 else f"{every} "
    src = per.get("source")
    if src in ("charges", "maxCharges"):
        typ = f"{REDEMPTION.get(per.get('type'), per.get('type'))} " if per.get("type") else ""
        return f"per {n}{'maximum ' if src == 'maxCharges' else ''}{typ}{plural(every, 'Charge')}"
    forms = PER_SOURCES.get(src, (src, src))
    return f"per {n}{forms[0] if every == 1 else forms[1]}"


def when_text(w):
    if "mana" in w:
        return "while on Full Mana" if w["mana"] == "full" else "while on Low Mana"
    if "charges" in w:
        return "while you have no Charges"
    if w.get("recently") == "charge_spent":
        return "of each type you've spent Recently"
    neg = w.get("not") is True
    return {
        "media_skipped": ("if your Media has not been Skipped Recently", "if your Media has been Skipped Recently"),
        "timed_out": ("if you haven't been Timed Out Recently", "if you've been Timed Out Recently"),
        "farkle_lost": ("if you haven't lost at Farkle Recently", "if you've lost at Farkle Recently"),
    }.get(w.get("recently"), ("", ""))[0 if neg else 1]


def _conv_label(spec):
    stat, _, typ = spec.partition("/")
    t = REDEMPTION.get(typ, typ) if typ else None
    if stat == "durationBps":
        return f"increased {t + ' ' if t else ''}Duration"
    if stat == "emoteEffectChanceBps":
        return f"{re.sub(r'^an? ', '', t or 'Emote Effect')} chance"
    if stat == "chargeCapFlat":
        return f"maximum {t + ' ' if t else ''}Charges"
    return CONV_STAT_LABELS.get(stat, stat)


def _conversion(stat, v, tags):
    frm, to = tag_value(tags, "convert_from:"), tag_value(tags, "convert_to:")
    if not (frm and to):
        return f"{ee(v / 100 if is_percent(stat) else v)}{'%' if is_percent(stat) else ''} {CONVERSION_NAMES.get(stat, stat)}"
    a = ("your " if frm.split("/")[0] == "emoteEffectChanceBps" else "") + _conv_label(frm)
    b = _conv_label(to)
    cf, ct = REDEMPTION.get(frm, frm), REDEMPTION.get(to, to)
    if stat == "conversionBps":
        return f"{ee(v / 100)}% of {a} Converted to {b}"
    if stat == "gainAsExtraBps":
        return f"Gain {ee(v / 100)}% of {a} as Extra {b}"
    if stat == "chargeConversionFlat":
        return (f"{ee(v)} maximum {cf} {plural(v, 'Charge')} Converted to maximum {ct} {plural(v, 'Charge')}")
    if stat == "chargeGainInsteadFlat":
        return f"Gain {ct} Charges instead of {cf} Charges"
    if stat == "chargeEchoChanceBps":
        return (f"{sign(v)}{ee(v / 100)}% chance to gain {article(ct)} {ct} Charge "
                f"when you spend {article(cf)} {cf} Charge")
    return f"Your maximum {ct} Charges is equal to your maximum {cf} Charges"


def _core(stat, value, kind=None, tags=None, percent=False):
    tags = tags or []
    n = redemption_name(tags)
    rt = tag_value(tags, "redemption_type:")
    pct = is_percent(stat, kind, percent)
    i = value / 100 if pct else value
    c = f"{sign(i)}{ee(i)}"

    def d(p):
        return f"{n} {p}" if n else p

    if stat in CONVERSIONS:
        return _conversion(stat, value, tags)
    if stat == "allAttributes":
        return f"{sign(i)}{ee(i)} to all Attributes"
    if stat == "chargeCapFlat":
        return f"{c} to maximum {n + ' ' if n else ''}Charges"
    if stat == "baseDurationFlat":
        secs = ee(round(value / 1000, 3))
        return f"{sign(value)}{secs} {plural(float(secs), 'second')} to {d('Base Duration')}"
    if stat == "durationBps":
        return pct_word(i, d("Duration"), kind == "MorePct")
    if stat == "songSkipVotesFlat":
        return f"Your quinSkip casts {ee(i)} additional {plural(i, 'Vote')} to Skip Song Requests"
    if stat == "resubChargeChanceBps":
        what = f"{article(n)} {n} Charge" if n else "a Charge of each type"
        return f"{c}% chance to gain {what} when you Resubscribe"
    if stat == "triggerChargeChanceBps":
        what = "a random Charge" if rt == "random" else (f"{article(n)} {n} Charge" if n else "a Charge")
        return f"{c}% chance to gain {what}{trigger_suffix(tags)}"
    if stat == "triggerManaFlat":
        return f"Gain {ee(i)} Mana{trigger_suffix(tags)}"
    if stat == "triggerLifeFlat":
        return f"Gain {ee(i)} Life{trigger_suffix(tags)}"
    if stat == "chargeNotConsumedChanceBps":
        return f"{c}% chance to not consume {f'{article(n)} {n} Charge' if n else 'a Charge'}"
    if stat == "refundChanceBps":
        return f"{c}% chance to Refund {n + ' ' if n else ''}Redemptions"
    simple = {
        "banEvasionChanceBps": f"{c}% chance to Evade Timeouts",
        "stunAvoidChanceBps": f"{c}% chance to Avoid being Stunned",
        "curseAvoidChanceBps": f"{c}% chance to Avoid being Cursed",
        "jewelleryEffectBps": f"{ee(abs(i))}% {'reduced' if i < 0 else 'increased'} bonuses gained from Equipped Rings and Amulets",
        "jewelEffectBps": f"{ee(abs(i))}% {'reduced' if i < 0 else 'increased'} effect of your other socketed Jewels",
        "timeoutDurationCapHours": f"Timeouts on you cannot last longer than {ee(i)} {plural(i, 'hour')}",
        "streamerTimeoutMoreBps": f"{ee(abs(i))}% {'less' if i < 0 else 'more'} Duration of the Streamer's Timeouts on you",
        "emoteEffectChanceBps": f"{c}% Surpassing chance for your Emote Overlay Media to gain {n or 'an Emote Effect'}",
        "spilloverChanceBps": f"{c}% chance to Spillover per emote you send in chat",
        "goldSurpassChanceBps": f"{c}% Surpassing chance to gain 1 Gold per hour watched",
        "banShieldRechargeSoonerBps": f"{ee(abs(i))}% {'slower' if i < 0 else 'faster'} start of Ban Shield Recharge",
    }
    if stat in simple:
        return simple[stat]
    if stat == "cooldownRecoveryBps":
        return pct_word(i, d("Cooldown Recovery Rate"))
    if stat in LOOT_CHANCE:
        return f"Lootboxes are {ee(abs(i))}% {'less' if i < 0 else 'more'} likely to drop {LOOT_CHANCE[stat]}"
    if stat in PLUS_PCT:
        return f"{c}% to {d(PLUS_PCT[stat])}"
    if stat in INCREASED:
        return pct_word(i, d(INCREASED[stat]), kind == "MorePct")
    if stat in REDUCED:
        return pct_word(-i, d(REDUCED[stat]))
    if stat in MORE:
        return pct_word(i, d(MORE[stat]), True)
    multiplicative = kind in ("AddPct", "MorePct") or bool(percent)
    if stat in REGEN:
        if multiplicative:
            return pct_word(i, f"{REGEN[stat]} Regeneration Rate", kind == "MorePct")
        per_hour = ee(round(i * 60, 2))
        return (f"{per_hour} to {REGEN[stat]} Regeneration per hour" if i < 0
                else f"Regenerate {per_hour} {REGEN[stat]} per hour")
    label = FLAT_LABELS.get(stat)
    if label and not multiplicative:
        return f"{c} to {d(label)}"
    if label:
        word = LOCAL_LABELS.get(stat, label) if "local" in tags else label
        return pct_word(i, d(word), kind == "MorePct")
    return f"{c}{'%' if pct else ''} {d(humanize(stat))}"


def line(stat, value, kind=None, tags=None, per=None, when=None, percent=False):
    """One modifier at one value."""
    text = _core(stat, value, kind, tags, percent)
    extra = " ".join(x for x in [per_text(per) if per else "", when_text(when) if when else ""] if x)
    return f"{text} {extra}" if extra else text


def _display_number(stat, v, kind, percent):
    if stat == "baseDurationFlat":
        return ee(round(v / 1000, 3))
    if stat == "chargeCapFlat":
        return ee(v)
    pct = is_percent(stat, kind, percent)
    return ee(v / 100 if pct else v)


def _range(stat, lo, hi, kind, percent, reverse=False):
    def num(v):
        return _display_number(stat, abs(v), kind, percent)
    if lo >= 0:
        return f"{num(lo)}-{num(hi)}"
    if hi <= 0:
        return f"{num(hi)}-{num(lo)}"

    def signed(v):
        return ("-" if v < 0 else "") + num(v)
    return f"{signed(-hi)}-{signed(-lo)}" if reverse else f"{signed(lo)}-{signed(hi)}"


def range_line(stat, lo, hi, kind=None, tags=None, per=None, when=None, percent=False):
    """One modifier with a roll range, e.g. '+(20-35) to maximum Life'."""
    if lo == hi:
        return line(stat, lo, kind, tags, per, when, percent)
    text = line(stat, lo if hi <= 0 else hi, kind, tags, per, when, percent)
    rng = _range(stat, lo, hi, kind, percent)
    return NUM_RE.sub(f"({rng})", text, count=1)


def flag_line(flag):
    return FLAGS.get(flag) or " ".join(w.capitalize() for w in str(flag).split("_"))


def modifier_lines(mods, tags=None, merge=False):
    """Format a list of modifiers (with key/min/max).

    merge=True joins attributes/defences that share a value into one line, as the
    game does for passive nodes and for a single affix that rolls them together.
    Items roll each line separately, so they are not merged."""
    out, used = [], set()
    mods = [m for m in mods or []]

    def plain(m):
        return not m.get("tags") and not m.get("per") and not m.get("when")

    for idx, m in enumerate(mods):
        if idx in used:
            continue
        if m.get("kind") == "Flag":
            used.add(idx)
            out.append(flag_line(m.get("flag")))
            continue
        stat = m.get("key") or m.get("stat")
        kind = m.get("kind", "AddFlat")
        lo = m.get("min", m.get("value", m.get("bps", 0)))
        hi = m.get("max", lo)
        # Merge attributes / defences that share a roll range.
        for group, gkind in ((ATTRS, "AddFlat"), (DEFENCES, "AddPct")):
            if merge and stat in group and kind == gkind and plain(m):
                same = [j for j, o in enumerate(mods) if j not in used and o.get("kind", "AddFlat") == gkind
                        and (o.get("key") or o.get("stat")) in group and plain(o)
                        and o.get("min") == m.get("min") and o.get("max") == m.get("max")]
                if len(same) >= 2:
                    used.update(same)
                    names = [(mods[j].get("key") or mods[j].get("stat")) for j in same]
                    names.sort(key=group.index)
                    labels = [FLAT_LABELS[s] for s in names]
                    joined = labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]
                    if gkind == "AddFlat":
                        text = (f"{sign(hi)}{ee(hi)} to all Attributes" if len(same) == 3
                                else f"{sign(hi)}{ee(hi)} to {joined}")
                        rng = _range(stat, lo, hi, kind, False)
                    else:
                        text = pct_word(hi / 100, joined)
                        rng = _range(stat, lo, hi, kind, False)
                    out.append(NUM_RE.sub(f"({rng})", text, count=1) if lo != hi else text)
                    break
        else:
            used.add(idx)
            out.append(range_line(stat, lo, hi, kind, (m.get("tags") or []) + (tags or []),
                                  m.get("per"), m.get("when"), m.get("percent", False)))
            continue
    return out


def item_tag_lines(tags):
    """Lines implied by special item tags (mod caps, locked implicits, magnitudes)."""
    out = []
    for kind in ("prefix", "suffix"):
        total = 0
        for t in tags or []:
            m = re.match(rf"^mod-cap:{kind}:([+-]?\d+)$", t)
            if m:
                total += int(m.group(1))
        if total:
            out.append(f"{'+' if total > 0 else ''}{total} {'Prefix' if kind == 'prefix' else 'Suffix'} "
                       f"Modifier{'' if abs(total) == 1 else 's'} allowed")
    if "implicit-locked" in (tags or []):
        out.append("Implicit Modifiers Cannot Be Changed")
    for t in tags or []:
        m = re.match(r"^mod-magnitude:(prefix|suffix|explicit):\+?(\d+)$", t)
        if m:
            out.append(f"{m.group(2)}% increased {m.group(1).capitalize()} Modifier magnitudes")
    return out
