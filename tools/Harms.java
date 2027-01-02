import com.google.gson.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.zip.*;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.ResourceLocation;

/**
 * Prints the tables in src/harms.blood: every way to get hurt, from vanilla's own files. docs/building.md says how to run it,
 * with the path of the server's jar as well.
 */
public class Harms {
    static final Map<String, JsonObject> types = new TreeMap<>(), tags = new TreeMap<>();

    static boolean has(String tag, String type) {
        for (JsonElement e : tags.get(tag).getAsJsonArray("values")) {
            String one = e.getAsString().replace("minecraft:", "");
            if (one.startsWith("#") ? has(one.substring(1), type) : one.equals(type)) return true;
        }
        return false;
    }

    static int sound(String name) { return BuiltInRegistries.SOUND_EVENT.getId(BuiltInRegistries.SOUND_EVENT.get(ResourceLocation.parse(name))); }

    public static void main(String[] args) throws Exception {
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();
        try (ZipFile z = new ZipFile(args[0])) {
            for (var e : Collections.list(z.entries())) {
                String name = e.getName();
                if (!name.endsWith(".json") || !name.startsWith("data/minecraft/damage_type/") && !name.startsWith("data/minecraft/tags/damage_type/")) continue;
                (name.contains("/tags/") ? tags : types).put(name.substring(name.lastIndexOf('/') + 1, name.length() - 5),
                    JsonParser.parseString(new String(z.getInputStream(e).readAllBytes(), StandardCharsets.UTF_8)).getAsJsonObject());
            }
        }
        List<String> flags = List.of("bypasses_armor", "bypasses_shield", "bypasses_effects", "bypasses_enchantments", "bypasses_invulnerability", "bypasses_resistance", "bypasses_cooldown",
            "no_impact", "no_knockback", "damages_helmet", "is_drowning", "is_fall", "is_fire", "is_explosion", "is_freezing", "is_projectile", "always_most_significant_fall", "burn_from_stepping", "panic_causes", "no_anger");
        tags.putIfAbsent("bypasses_cooldown", JsonParser.parseString("{\"values\": []}").getAsJsonObject());
        StringBuilder out = new StringBuilder("""
            /// Every way to get hurt. Printed by tools/Harms.java from vanilla's own files. Don't change this by hand.
            namespace bloodcraft.harms

            /// What is so of some of them. The names are those of vanilla's tags.
            """);
        for (int i = 0; i < flags.size(); i++) out.append("pub const " + flags.get(i).toUpperCase() + ": u32 = " + (1 << i) + "\n");
        out.append("""

            @derive(Copy)
            pub struct Harm {
                /// How hungry it makes.
                pub tires: f32
                /// Whether it is worse in harder games, whatever caused it.
                pub scales: bool
                /// How whoever it hurts sounds.
                pub sound: i32
                pub flags: u32
            }

            """);
        int n = 0;
        for (String t : types.keySet()) out.append("pub const " + t.toUpperCase() + ": u8 = " + n++ + "\n");
        StringBuilder says = new StringBuilder("\n/// What the message about each is called.\npub const SAYS: [str; " + types.size() + "] = [\n");
        out.append("\n/// By the number that packets have for them.\npub const ALL: [Harm; " + types.size() + "] = [\n");
        for (var t : types.entrySet()) {
            JsonObject o = t.getValue();
            int all = 0;
            for (int i = 0; i < flags.size(); i++) if (has(flags.get(i), t.getKey())) all |= 1 << i;
            String how = o.has("effects") ? o.get("effects").getAsString() : "hurt";
            String heard = switch (how) {
                case "hurt" -> "entity.player.hurt";
                case "thorns" -> "enchant.thorns.hit";
                case "drowning" -> "entity.player.hurt_drown";
                case "burning" -> "entity.player.hurt_on_fire";
                case "poking" -> "entity.player.hurt_sweet_berry_bush";
                case "freezing" -> "entity.player.hurt_freeze";
                default -> throw new IllegalStateException(how);
            };
            says.append("    \"" + o.get("message_id").getAsString() + "\",\n");
            out.append("    Harm { tires: " + o.get("exhaustion").getAsFloat() + ", scales: " + o.get("scaling").getAsString().equals("always")
                + ", sound: " + sound(heard) + ", flags: " + all + " }, // " + t.getKey() + "\n");
        }
        out.append("]\n").append(says).append("]\n\n");
        for (String s : List.of("entity.player.death", "entity.player.small_fall", "entity.player.big_fall", "entity.player.splash", "entity.player.splash.high_speed", "entity.player.attack.crit", "entity.player.attack.knockback", "entity.player.attack.nodamage", "entity.player.attack.strong",
            "entity.player.attack.sweep", "entity.player.attack.weak", "entity.player.burp", "entity.player.levelup", "entity.generic.eat", "entity.generic.drink", "item.honey_bottle.drink", "item.shield.break", "item.shield.block",
            "block.honey_block.slide"))
            out.append("pub const " + s.replace("entity.", "").replace("item.", "").replace("block.", "").replace('.', '_').toUpperCase() + ": i32 = " + sound(s) + "\n");
        System.out.print("\n" + out);
    }
}
