#!/usr/bin/env python3
"""Prints src/recipes.blood: every recipe, in vanilla's order, and what teaches players each.

usage: python3 tools/recipes.py VANILLA_PORT SERVER_JAR > src/recipes.blood

The recipes come from what a real vanilla 1.21 server tells those who join. docs/ticking.md says how to set it up. What teaches them is only in the
jar's own advancements. SERVER_JAR is the inner one, versions/1.21/server-1.21.jar. It stops at anything it doesn't know.
"""
import json, struct, sys, time, zipfile, zlib

from compare import Client, Fields, pump

SPECIAL = ["armor_dye", "book_cloning", "map_cloning", "map_extending", "firework_rocket", "firework_star", "firework_star_fade", "tipped_arrow", "banner_duplicate", "shield_decoration",
           "shulker_box_coloring", "suspicious_stew", "repair_item"]
SHAPED, SHAPELESS, SMELTING, CAMPFIRE, CUTTING, TRANSFORM, TRIM, POT = 0, 1, 15, 18, 19, 20, 21, 22
AT_ONCE, TEN_SLOTS, IN_WATER = 0xFFFF, 0xFFFE, 0xFFFD


class Joins(Client):
    recipes = None

    def take(self, data):
        if self.phase == "play" and not self.recipes:
            p = Fields(data)
            p = Fields(zlib.decompress(data[p.at:]) if p.varint() else data[p.at:])
            if p.varint() == 0x77:
                self.recipes = p
        super().take(data)


def text(p):
    return p.recv(p.varint()).decode()


def plain(name):
    assert name.startswith("minecraft:"), name
    return name[len("minecraft:"):]


def stack(p):
    count, item = p.varint(), p.varint()
    assert count and (p.varint(), p.varint()) == (0, 0)
    return item, count


sets, parts, groups, heats = [], [], [""], [(0.0, 0)]


def code(items):
    """A kind of thing that goes in one place: an item, or one of several, or nothing."""
    if len(items) < 2:
        return items[0] if items else 0
    if items not in sets:
        sets.append(items)
    return 0x8000 + sets.index(items)


def add(codes):
    """Where a row of these begins. Many recipes share one."""
    for i in range(len(parts) - len(codes) + 1):
        if parts[i:i + len(codes)] == codes:
            return i
    parts.extend(codes)
    return len(parts) - len(codes)


def index(all, one):
    if one not in all:
        all.append(one)
    return all.index(one)


def ingredient(p):
    return code([stack(p)[0] for _ in range(p.varint())])


c = Joins(int(sys.argv[1]), "Recipes%d" % (time.time() % 100000))
end = time.monotonic() + 20
while not c.recipes and time.monotonic() < end:
    pump([c], time.monotonic() + 0.1)
p = c.recipes
rows = []
for _ in range(p.varint()):
    name, kind = plain(text(p)), p.varint()
    group, category, wide, high, all, makes, quiet, heat = "", 0, 0, 0, [], (0, 0), False, (0.0, 0)
    if kind == SHAPED:
        group, category, wide, high = text(p), p.varint(), p.varint(), p.varint()
        all = [ingredient(p) for _ in range(wide * high)]
        makes, quiet = stack(p), p.recv(1) == b"\0"
    elif kind == SHAPELESS:
        group, category = text(p), p.varint()
        all = [ingredient(p) for _ in range(p.varint())]
        makes = stack(p)
    elif SMELTING <= kind <= CAMPFIRE:
        group, category, all, makes = text(p), p.varint(), [ingredient(p)], stack(p)
        heat = struct.unpack(">f", p.recv(4))[0], p.varint()
    elif kind == CUTTING:
        group, all, makes = text(p), [ingredient(p)], stack(p)
    elif kind == TRANSFORM:
        all, makes = [ingredient(p) for _ in range(3)], stack(p)
    elif kind == TRIM:
        all = [ingredient(p) for _ in range(3)]
    else:
        assert kind == POT or SPECIAL[kind - 2] == name, (kind, name)
        category = p.varint()
    rows.append([name, kind, index(groups, group), category, wide, high, len(all), add(all), *makes, int(quiet), index(heats, (round(heat[0], 4), heat[1]))])
assert p.at == len(p.data)

jar = zipfile.ZipFile(sys.argv[2])
ITEMS = {n: i for i, n in enumerate(__import__("re").findall(r'"([^"]+)"', __import__("re").search(r"const ITEMS: .*?= \[(.*?)\n\]", open("src/names.blood").read(), 16)[1]))}


def tagged(name):
    """The items of a tag."""
    out = []
    for v in json.loads(jar.read("data/minecraft/tags/item/%s.json" % name))["values"]:
        out += tagged(plain(v[1:])) if v[0] == "#" else [ITEMS[plain(v)]]
    return list(dict.fromkeys(out))


taught = {}
for file in jar.namelist():
    if not file.startswith("data/minecraft/advancement/") or not file.endswith(".json"):
        continue
    a = json.loads(jar.read(file))
    if not a.get("rewards", {}).get("recipes"):
        continue
    (name,), (ways,) = a["rewards"]["recipes"], a["requirements"]
    name, by = plain(name), []
    assert name not in taught and sorted(ways) == sorted(a["criteria"]) and "display" not in a, file
    for c in a["criteria"].values():
        what, when = plain(c["trigger"]), c.get("conditions", {})
        if what == "recipe_unlocked":
            assert when == {"recipe": "minecraft:" + name}, file
        elif what == "inventory_changed" and list(when) == ["items"]:
            (one,) = when["items"]
            assert list(one) == ["items"], file
            one = one["items"]
            by.append(code(tagged(plain(one[1:]))) if one[0] == "#" else ITEMS[plain(one)])
        elif what == "inventory_changed":
            assert when == {"slots": {"occupied": {"min": 10}}}, file
            by.append(TEN_SLOTS)
        elif what == "enter_block":
            assert when == {"block": "minecraft:water"}, file
            by.append(IN_WATER)
        else:
            assert what == "tick" and not when, file
            by.append(AT_ONCE)
    taught[name] = by
for r in rows:
    by = taught.pop(r[0], [])
    assert bool(by) == (r[1] in (SHAPED, SHAPELESS) or SMELTING <= r[1] <= TRIM), r
    r += [len(by), add(by)]
assert not taught


# How long things burn, in ticks, as `AbstractFurnaceBlockEntity.getFuel` has it, and in its order. Later ones count.
FUEL = """lava_bucket 20000|coal_block 16000|blaze_rod 2400|coal 1600|charcoal 1600|#logs 300|#bamboo_blocks 300|#planks 300|bamboo_mosaic 300|#wooden_stairs 300|bamboo_mosaic_stairs 300|#wooden_slabs 150|bamboo_mosaic_slab 150
#wooden_trapdoors 300|#wooden_pressure_plates 300|#wooden_fences 300|#fence_gates 300|note_block 300|bookshelf 300|chiseled_bookshelf 300|lectern 300|jukebox 300|chest 300|trapped_chest 300|crafting_table 300|daylight_detector 300|#banners 300
bow 300|fishing_rod 300|ladder 300|#signs 200|#hanging_signs 800|wooden_shovel 200|wooden_sword 200|wooden_hoe 200|wooden_axe 200|wooden_pickaxe 200|#wooden_doors 200|#boats 1200|#wool 100|#wooden_buttons 100|stick 100|#saplings 100|bowl 100
#wool_carpets 67|dried_kelp_block 4001|crossbow 300|bamboo 50|dead_bush 100|scaffolding 50|loom 300|barrel 300|cartography_table 300|fletching_table 300|smithing_table 300|composter 300|azalea 100|flowering_azalea 100|mangrove_roots 300"""
fuels = {}
for one in FUEL.replace("\n", "|").split("|"):
    name, ticks = one.split()
    for item in tagged(name[1:]) if name[0] == "#" else [ITEMS[name]]:
        if item not in tagged("non_flammable_wood"):
            fuels[item] = int(ticks)


def table(what, name, kind, all, each=24):
    print("\n/// %s\npriv const %s: [%s; %d] = [" % (what, name, kind, len(all)))
    for i in range(0, len(all), each):
        print("    " + " ".join("%s," % x for x in all[i:i + each]))
    print("]")


print("""/// Every recipe, what teaches it to players, and what burns in furnaces, as `craft.blood`, `book.blood` and `furnace.blood` need it.
///
/// Printed by `tools/recipes.py`. The order is vanilla's: of several recipes that fit, the first counts, and clients show them in this order.
namespace bloodcraft.recipes

pub const COUNT: u64 = %d

// What kinds of recipe there are, by the number that clients know them by.
pub const SHAPED: u8 = 0
pub const SHAPELESS: u8 = 1""" % len(rows))
for i, n in enumerate(SPECIAL):
    print("pub const %s: u8 = %d" % (n.upper(), i + 2))
print("""pub const SMELTING: u8 = 15
pub const BLASTING: u8 = 16
pub const SMOKING: u8 = 17
pub const CAMPFIRE: u8 = 18
pub const CUTTING: u8 = 19
pub const TRANSFORM: u8 = 20
pub const TRIM: u8 = 21
pub const POT: u8 = 22

/// What teaches a recipe other than having some item: nothing, having ten slots full, or being in water.
pub const AT_ONCE: u16 = 0xFFFF
pub const TEN_SLOTS: u16 = 0xFFFE
pub const IN_WATER: u16 = 0xFFFD

@derive(Copy)
pub struct Recipe {
    pub kind: u8
    /// Which tab of the book it is in.
    pub category: u8
    /// How large the shape is, if it has one.
    pub wide: u64
    pub high: u64
    pub item: u16
    pub count: u8
    /// Clients don't point out that it was learned.
    pub quiet: bool
}

pub fn of(i: u64) -> Recipe requires i < COUNT {
    Recipe { kind: ALL[i].1, category: ALL[i].3, wide: ALL[i].4.to_u64(), high: ALL[i].5.to_u64(), item: ALL[i].8, count: ALL[i].9, quiet: ALL[i].10 != 0 }
}

/// What it is called, without `minecraft:`.
pub fn name(i: u64) -> str requires i < COUNT { ALL[i].0 }

/// Those that belong together have the same. The book shows them as one.
pub fn group(i: u64) -> str requires i < COUNT { GROUPS[ALL[i].2.to_u64()] }

/// How many parts it has.
pub fn len(i: u64) -> u64 requires i < COUNT { ALL[i].6.to_u64() }

/// What goes in it, row by row if it has a shape: 0 for nothing, an item, or a set of them that `is_in` knows.
pub fn part(i: u64, which: u64) -> u16 requires i < COUNT { PARTS[ALL[i].7.to_u64() + which] }

pub fn parts(i: u64) -> Vec<u16> requires i < COUNT { std.Vec.from_fn(len(i), { k => part(i, k) }) }

/// How much experience it gives, and how many ticks it takes to cook.
pub fn heat(i: u64) -> (f32, i32) requires i < COUNT { HEATS[ALL[i].11.to_u64()] }

/// Goes through what teaches it. Any one of them is enough.
pub fn lessons(i: u64, each: |u16|) requires i < COUNT { for k in 0..ALL[i].12.to_u64() { each(PARTS[ALL[i].13.to_u64() + k]) } }

/// All the items that a part stands for.
pub fn items(part: u16) -> Vec<u16> {
    if part < 0x8000 { return if part == 0 { [] } else { [part] } }
    let (from, to) = bounds(part)
    SETS[from..to].to_vec()
}

priv fn bounds(part: u16) -> (u64, u64) {
    let i = (part - 0x8000).to_u64()
    if i + 1 < STARTS.len() { (STARTS[i].to_u64(), STARTS[i + 1].to_u64()) } else { (0, 0) }
}

/// Whether an item, or 0 for nothing, is what a part stands for.
pub fn is_in(item: u16, part: u16) -> bool {
    if part < 0x8000 { return item == part }
    let (from, to) = bounds(part)
    for i in from..to { if SETS[i] == item { return true } }
    false
}

/// How many ticks something burns in a furnace, or 0 if it doesn't.
pub fn fuel(item: u16) -> i32 {
    let (from, to): (u64, u64) = (0, FUELS.len())
    while from < to {
        let middle = (from + to) / 2
        if FUELS[middle].0 == item { return FUELS[middle].1.to_i32() }
        if FUELS[middle].0 < item { from = middle + 1 } else { to = middle }
    }
    0
}

/// The recipe called that, without `minecraft:`.
pub fn find(wanted: str) -> Option<u64> {
    let (from, to): (u64, u64) = (0, COUNT)
    while from < to {
        let middle = (from + to) / 2
        let i = SORTED[middle].to_u64()
        if ALL[i].0 == wanted { return .Some(i) }
        if ALL[i].0 < wanted { from = middle + 1 } else { to = middle }
    }
    .None
}

""", end="")
table("Recipes sorted by name.", "SORTED", "u16", sorted(range(len(rows)), key=lambda i: rows[i][0].encode()))
table("Parts of recipes, and lessons.", "PARTS", "u16", parts)
starts = [0]
for s in sets:
    starts.append(starts[-1] + len(s))
table("Where the items of each set begin.", "STARTS", "u16", starts)
table("Items of sets.", "SETS", "u16", [i for s in sets for i in s])
table("Experience and ticks.", "HEATS", "(f32, i32)", ["(%r, %d)" % h for h in heats], 8)
table("What burns, and how long.", "FUELS", "(u16, u16)", ["(%d, %d)" % f for f in sorted(fuels.items())], 12)
table("Groups.", "GROUPS", "str", ['"%s"' % g for g in groups], 6)
assert max(len(parts), starts[-1]) < 0x8000 and max(len(groups), len(heats)) < 256
table("A name, its kind, group, category, width and height, how many parts and where those begin, what it makes and how many, whether it is quiet, its\n/// heat, how many lessons and where those begin.", "ALL", "(str, u8, u8, u8, u8, u8, u8, u16, u16, u8, u8, u8, u8, u16)", ['("%s", %s)' % (r[0], ", ".join(map(str, r[1:]))) for r in rows], 1)
print("%d recipes, %d parts, %d sets with %d items" % (len(rows), len(parts), len(sets), starts[-1]), file=sys.stderr)
