import io.netty.buffer.Unpooled;
import java.util.*;
import net.minecraft.core.RegistryAccess;
import net.minecraft.core.component.*;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.item.*;

/** Prints the tables in src/traits.blood, from vanilla's own registries. docs/items.md says how to run it. */
public class Traits {
    static <T> String hex(TypedDataComponent<T> c, RegistryAccess all) {
        RegistryFriendlyByteBuf b = new RegistryFriendlyByteBuf(Unpooled.buffer(), all);
        c.type().streamCodec().encode(b, c.value());
        StringBuilder s = new StringBuilder();
        while (b.isReadable()) s.append(String.format("%02x", b.readByte()));
        return s.toString();
    }

    public static void main(String[] args) {
        java.io.PrintStream out = System.out; // Starting vanilla sends the usual one to its log.
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();
        System.setOut(out);
        RegistryAccess all = RegistryAccess.fromRegistryOfRegistries(BuiltInRegistries.REGISTRY);
        List<String> traits = new ArrayList<>(), kits = new ArrayList<>(), worn = new ArrayList<>(), armor = new ArrayList<>();
        List<Integer> kitOf = new ArrayList<>();
        for (Item item : BuiltInRegistries.ITEM) {
            TreeMap<Integer, Integer> mine = new TreeMap<>();
            for (TypedDataComponent<?> c : item.components()) {
                int part = BuiltInRegistries.DATA_COMPONENT_TYPE.getId(c.type());
                String row = "(" + part + ", \"" + hex(c, all) + "\")";
                if (!traits.contains(row)) traits.add(row);
                mine.put(part, traits.indexOf(row));
            }
            String kit = "\"" + String.join(" ", mine.values().stream().map(String::valueOf).toList()) + "\"";
            if (!kits.contains(kit)) kits.add(kit);
            kitOf.add(kits.indexOf(kit));
            // Armor has these in a way of its own.
            var usual = item.getDefaultAttributeModifiers();
            if (!usual.modifiers().isEmpty() && item.components().getOrDefault(DataComponents.ATTRIBUTE_MODIFIERS, net.minecraft.world.item.component.ItemAttributeModifiers.EMPTY).modifiers().isEmpty())
                armor.add("(" + BuiltInRegistries.ITEM.getId(item) + ", \"" + hex(new TypedDataComponent<>(DataComponents.ATTRIBUTE_MODIFIERS, usual), all) + "\"), // " + BuiltInRegistries.ITEM.getKey(item).getPath());
            Equipable e = Equipable.get(new ItemStack(item));
            if (e != null && e.getEquipmentSlot() != EquipmentSlot.BODY) {
                int slot = switch (e.getEquipmentSlot()) { case FEET -> 0; case LEGS -> 1; case CHEST -> 2; case HEAD -> 3; case OFFHAND -> 4; default -> throw new IllegalStateException(); };
                worn.add("(" + BuiltInRegistries.ITEM.getId(item) + ", " + slot + ", " + (BuiltInRegistries.SOUND_EVENT.getId(e.getEquipSound().value()) + 1) + "), // " + BuiltInRegistries.ITEM.getKey(item).getPath());
            }
        }
        System.out.println("/// Each thing that is usual for some item: which part it is, and what is in it, as packets have it.");
        System.out.println("priv const TRAITS: [(u8, str); " + traits.size() + "] = [");
        traits.forEach(t -> System.out.println("    " + t + ","));
        System.out.println("]\n\n/// Places in `TRAITS` that go together.");
        System.out.println("priv const KITS: [str; " + kits.size() + "] = [");
        kits.forEach(k -> System.out.println("    " + k + ","));
        System.out.println("]\n\n/// Which of those each item has.");
        System.out.println("priv const KIT_OF: [u16; " + kitOf.size() + "] = [");
        for (int i = 0; i < kitOf.size(); i += 24) System.out.println("    " + String.join(" ", kitOf.subList(i, Math.min(i + 24, kitOf.size())).stream().map(n -> n + ",").toList()));
        System.out.println("]\n\n/// What can be worn, where (0 on the feet, 1 on the legs, 2 on the chest, 3 on the head, 4 in the other hand), and how that sounds.");
        System.out.println("priv const WORN: [(u16, u8, u16); " + worn.size() + "] = [");
        worn.forEach(w -> System.out.println("    " + w));
        System.out.println("]\n\n/// What armor does for whoever wears it, like the part with number 12.");
        System.out.println("priv const ARMOR: [(u16, str); " + armor.size() + "] = [");
        armor.forEach(a -> System.out.println("    " + a));
        System.out.println("]\n\n/// What vanilla counts about a player, by number: how much there is of it to begin with, and whether clients are told.");
        var body = net.minecraft.world.entity.player.Player.createAttributes().build();
        System.out.println("priv const BODY: [Option<(f64, bool)>; " + BuiltInRegistries.ATTRIBUTE.size() + "] = [");
        for (var a : BuiltInRegistries.ATTRIBUTE.asHolderIdMap()) System.out.println("    " + (body.hasAttribute(a) ? ".Some((" + body.getBaseValue(a) + ", " + a.value().isClientSyncable() + "))" : ".None") + ", // " + a.getRegisteredName().substring(10));
        System.out.println("]");
    }
}
