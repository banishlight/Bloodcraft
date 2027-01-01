import com.google.gson.*;
import java.util.*;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.storage.loot.BuiltInLootTables;

/**
 * Prints src/spoils.blood: what each block leaves behind, from vanilla's own files. docs/mining.md says how to run it.
 *
 * It stops at anything it doesn't know, rather than leave it out.
 */
public class Loot {
    static List<String> ops = new ArrayList<>();
    static Block block;

    static int item(String name) {
        ResourceLocation id = ResourceLocation.parse(name);
        if (!BuiltInRegistries.ITEM.containsKey(id)) throw new IllegalStateException(name);
        if (BuiltInRegistries.BLOCK.getKey(block).equals(id)) return 0; // Itself, so that many blocks can share a table.
        return BuiltInRegistries.ITEM.getId(BuiltInRegistries.ITEM.get(id));
    }

    static String kind(JsonObject o, String key) { return o.get(key).getAsString().replace("minecraft:", ""); }

    static JsonArray list(JsonObject o, String key) { return o.has(key) ? o.getAsJsonArray(key) : new JsonArray(); }

    static void only(JsonObject o, String... keys) { if (!Set.of(keys).containsAll(o.keySet())) throw new IllegalStateException(o.toString()); }

    static void tests(JsonArray all) { for (JsonElement e : all) test(e.getAsJsonObject()); }

    static void test(JsonObject o) {
        switch (kind(o, "condition")) {
            case "any_of" -> {
                ops.add(".Any { of: " + o.getAsJsonArray("terms").size() + " }");
                tests(o.getAsJsonArray("terms"));
            }
            case "inverted" -> {
                ops.add(".Not");
                test(o.getAsJsonObject("term"));
            }
            case "survives_explosion" -> ops.add(".Whole");
            case "random_chance" -> ops.add(".Chance { part: " + o.get("chance").getAsFloat() + " }");
            case "table_bonus" -> {
                if (!kind(o, "enchantment").equals("fortune")) throw new IllegalStateException(o.toString());
                List<String> parts = new ArrayList<>();
                for (JsonElement e : o.getAsJsonArray("chances")) parts.add("" + e.getAsFloat());
                while (parts.size() < 5) parts.add(parts.get(parts.size() - 1));
                if (parts.size() > 5) throw new IllegalStateException(o.toString());
                ops.add(".Luck { parts: [" + String.join(", ", parts) + "] }");
            }
            case "entity_properties" -> {
                if (o.getAsJsonObject("predicate").size() > 0) throw new IllegalStateException(o.toString());
                ops.add(".Someone");
            }
            case "block_state_property" -> {
                if (!o.get("block").getAsString().equals(BuiltInRegistries.BLOCK.getKey(block).toString())) throw new IllegalStateException(block + ": " + o);
                JsonObject all = o.getAsJsonObject("properties");
                if (all.size() > 1) ops.add(".All { of: " + all.size() + " }");
                for (var p : all.entrySet()) ops.add(".Is { key: \"" + p.getKey() + "\", value: \"" + p.getValue().getAsString() + "\" }");
            }
            case "location_check" -> {
                only(o, "condition", "offsetY", "predicate");
                JsonObject there = o.getAsJsonObject("predicate").getAsJsonObject("block");
                if (!there.get("blocks").getAsString().equals(BuiltInRegistries.BLOCK.getKey(block).toString())) throw new IllegalStateException(block + ": " + o);
                ops.add(".Half { up: " + o.get("offsetY").getAsInt() + ", half: \"" + there.getAsJsonObject("state").get("half").getAsString() + "\" }");
            }
            case "match_tool" -> {
                JsonObject p = o.getAsJsonObject("predicate");
                if (p.has("items")) {
                    only(p, "items");
                    String s = p.get("items").getAsString();
                    ops.add(s.startsWith("#") ? ".Tagged { tag: \"" + s.substring("#minecraft:".length()) + "\" }" : ".Tool { item: " + BuiltInRegistries.ITEM.getId(BuiltInRegistries.ITEM.get(ResourceLocation.parse(s))) + " }");
                } else if (p.toString().equals("{\"predicates\":{\"minecraft:enchantments\":[{\"enchantments\":\"minecraft:silk_touch\",\"levels\":{\"min\":1}}]}}")) ops.add(".Silk");
                else throw new IllegalStateException(o.toString());
            }
            default -> throw new IllegalStateException(o.toString());
        }
    }

    static void acts(JsonArray all) {
        for (JsonElement e : all) {
            JsonObject o = e.getAsJsonObject();
            JsonArray tests = list(o, "conditions");
            if (tests.size() > 0) ops.add(".If { tests: " + tests.size() + " }");
            tests(tests);
            switch (kind(o, "function")) {
                case "set_count" -> {
                    String more = ", more: " + o.get("add").getAsBoolean() + " }";
                    JsonElement n = o.get("count");
                    if (n.isJsonPrimitive()) ops.add(".Count { least: " + Math.round(n.getAsFloat()) + ", most: " + Math.round(n.getAsFloat()) + more);
                    else if (kind(n.getAsJsonObject(), "type").equals("uniform")) ops.add(".Count { least: " + Math.round(n.getAsJsonObject().get("min").getAsFloat()) + ", most: " + Math.round(n.getAsJsonObject().get("max").getAsFloat()) + more);
                    else if (kind(n.getAsJsonObject(), "type").equals("binomial")) ops.add(".Tries { of: " + Math.round(n.getAsJsonObject().get("n").getAsFloat()) + ", part: " + n.getAsJsonObject().get("p").getAsFloat() + more);
                    else throw new IllegalStateException(o.toString());
                }
                case "explosion_decay" -> ops.add(".Decay");
                case "limit_count" -> {
                    JsonObject l = o.getAsJsonObject("limit");
                    ops.add(".Limit { least: " + (l.has("min") ? l.get("min").getAsInt() : 0) + ", most: " + (l.has("max") ? l.get("max").getAsInt() : 9999) + " }");
                }
                case "apply_bonus" -> {
                    if (!kind(o, "enchantment").equals("fortune")) throw new IllegalStateException(o.toString());
                    JsonObject p = o.has("parameters") ? o.getAsJsonObject("parameters") : null;
                    ops.add(switch (kind(o, "formula")) {
                        case "ore_drops" -> ".Ore";
                        case "uniform_bonus_count" -> ".Bonus { by: " + p.get("bonusMultiplier").getAsInt() + " }";
                        case "binomial_with_bonus_count" -> ".Extra { tries: " + p.get("extra").getAsInt() + ", part: " + p.get("probability").getAsFloat() + " }";
                        default -> throw new IllegalStateException(o.toString());
                    });
                }
                case "copy_components" -> ops.add(".Keep");
                case "copy_state" -> ops.add(".KeepHoney");
                default -> throw new IllegalStateException(o.toString());
            }
        }
    }

    static void entry(JsonObject o) {
        JsonArray tests = list(o, "conditions"), acts = list(o, "functions");
        switch (kind(o, "type")) {
            case "item" -> {
                only(o, "type", "name", "conditions", "functions");
                ops.add(".Item { item: " + item(o.get("name").getAsString()) + ", tests: " + tests.size() + ", acts: " + acts.size() + " }");
                tests(tests);
                acts(acts);
            }
            case "alternatives" -> {
                only(o, "type", "children", "conditions");
                ops.add(".First { tests: " + tests.size() + ", of: " + o.getAsJsonArray("children").size() + " }");
                tests(tests);
                for (JsonElement e : o.getAsJsonArray("children")) entry(e.getAsJsonObject());
            }
            case "dynamic" -> { // What decorated pots are made of. We have none.
                ops.add(".Parts { tests: " + tests.size() + " }");
                tests(tests);
            }
            default -> throw new IllegalStateException(o.toString());
        }
    }

    public static void main(String[] args) throws Exception {
        java.io.PrintStream out = System.out; // Starting vanilla sends the usual one to its log.
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();
        System.setOut(out);
        List<String> all = new ArrayList<>();
        Map<String, Integer> at = new LinkedHashMap<>();
        List<Integer> starts = new ArrayList<>();
        for (Block b : BuiltInRegistries.BLOCK) {
            block = b;
            ops = new ArrayList<>();
            if (b.getLootTable() == BuiltInLootTables.EMPTY) {
                starts.add(0);
                continue;
            }
            JsonObject t = JsonParser.parseString(new String(Loot.class.getResourceAsStream("/data/minecraft/loot_table/" + b.getLootTable().location().getPath() + ".json").readAllBytes())).getAsJsonObject();
            JsonArray pools = list(t, "pools"), acts = list(t, "functions");
            ops.add(".Table { pools: " + pools.size() + ", acts: " + acts.size() + " }");
            acts(acts);
            for (JsonElement e : pools) {
                JsonObject p = e.getAsJsonObject();
                only(p, "rolls", "bonus_rolls", "entries", "conditions", "functions");
                if (p.get("rolls").getAsFloat() != 1 || p.get("bonus_rolls").getAsFloat() != 0 || p.getAsJsonArray("entries").size() != 1) throw new IllegalStateException(p.toString());
                JsonArray tests = list(p, "conditions"), more = list(p, "functions");
                ops.add(".Pool { tests: " + tests.size() + ", acts: " + more.size() + " }");
                tests(tests);
                acts(more);
                entry(p.getAsJsonArray("entries").get(0).getAsJsonObject());
            }
            String whole = String.join(",", ops);
            if (!at.containsKey(whole)) {
                at.put(whole, all.size());
                all.addAll(ops);
            }
            starts.add(at.get(whole) + 1);
        }
        System.out.println("/// What blocks leave behind when they break, as steps that `loot.blood` goes through.\n///\n/// The tables are printed by `tools/Loot.java`.\nnamespace bloodcraft.spoils\n");
        System.out.println("/// One step. What belongs to one comes right after it: first the tests, then what is done, then what is in it.\npub enum Step {");
        System.out.println("    /// Everything about one block. What is done here is done to all that comes out.\n    Table { pools: u8, acts: u8 }\n    Pool { tests: u8, acts: u8 }\n    /// The first of these that passes its tests, and no other.\n    First { tests: u8, of: u8 }");
        System.out.println("    /// An item, or 0 for the block itself.\n    Item { item: u16, tests: u8, acts: u8 }\n    /// What it was made of.\n    Parts { tests: u8 }");
        System.out.println("    // --- Tests ---\n    Any { of: u8 }\n    All { of: u8 }\n    Not\n    /// Broken with silk touch, with shears or the like, or with any of a group of tools.\n    Silk\n    Tool { item: u16 }\n    Tagged { tag: str }");
        System.out.println("    /// It isn't lost in an explosion.\n    Whole\n    Chance { part: f32 }\n    /// The same, by how much fortune there is.\n    Luck { parts: [f32; 5] }\n    /// How the block was.\n    Is { key: str, value: str }\n    /// The other half of it is there.\n    Half { up: i32, half: str }\n    /// Someone or something did it, and not only the loss of what held it.\n    Someone");
        System.out.println("    // --- What is done ---\n    /// The next one is only done if these tests pass.\n    If { tests: u8 }\n    /// There are this many, or this many more.\n    Count { least: i32, most: i32, more: bool }\n    Tries { of: i32, part: f32, more: bool }\n    Limit { least: i32, most: i32 }\n    /// Each may be lost in an explosion.\n    Decay");
        System.out.println("    /// Fortune, in three ways.\n    Ore\n    Bonus { by: u64 }\n    Extra { tries: i32, part: f32 }\n    /// It keeps what the block had: its name, or everything in a shulker box.\n    Keep\n    KeepHoney\n}\n");
        System.out.println("/// Where the steps of each block begin, and 1 more. 0 if nothing is left of it.\npub const STARTS: [u16; " + starts.size() + "] = [");
        for (int i = 0; i < starts.size(); i += 24) System.out.println("    " + String.join(" ", starts.subList(i, Math.min(i + 24, starts.size())).stream().map(n -> n + ",").toList()));
        System.out.println("]\n\npub const STEPS: [Step; " + all.size() + "] = [");
        all.forEach(s -> System.out.println("    " + s + ","));
        System.out.println("]");
        System.err.println(at.size() + " tables, " + all.size() + " steps");
    }
}
