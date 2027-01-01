import java.util.*;
import java.util.stream.*;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.item.Item;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;

/** Prints the tables in src/names.blood, from vanilla's own registries. docs/saving.md says how to run it. */
public class Names {
    static <T extends Comparable<T>> String values(Property<T> p) {
        return p.getName() + "=" + p.getPossibleValues().stream().map(p::getName).collect(Collectors.joining(","));
    }

    public static void main(String[] args) {
        java.io.PrintStream out = System.out; // Starting vanilla sends the usual one to its log.
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();
        System.setOut(out);
        List<String> blocks = new ArrayList<>(), items = new ArrayList<>(), rows = new ArrayList<>();
        int next = 0;
        for (Block block : BuiltInRegistries.BLOCK) {
            String name = BuiltInRegistries.BLOCK.getKey(block).getPath();
            List<BlockState> all = block.getStateDefinition().getPossibleStates();
            Collection<Property<?>> props = block.getStateDefinition().getProperties();
            // The reader counts states with the last property changing fastest. Make sure vanilla does.
            for (int i = 0; i < all.size(); i++) {
                int left = i;
                List<Property<?>> back = new ArrayList<>(props);
                Collections.reverse(back);
                for (Property<?> p : back) {
                    List<?> v = new ArrayList<>(p.getPossibleValues());
                    if (!all.get(i).getValue(p).equals(v.get(left % v.size()))) throw new IllegalStateException(name);
                    left /= v.size();
                }
                if (left != 0 || Block.getId(all.get(i)) != next + i) throw new IllegalStateException(name);
            }
            blocks.add(name);
            rows.add("    (" + next + ", " + Block.getId(block.defaultBlockState()) + ", \"" + name + "\", \"" + props.stream().map(Names::values).collect(Collectors.joining(";")) + "\"),");
            next += all.size();
        }
        for (Item item : BuiltInRegistries.ITEM) items.add(BuiltInRegistries.ITEM.getKey(item).getPath());
        for (Object key : BuiltInRegistries.BLOCK.keySet()) if (!key.toString().startsWith("minecraft:")) throw new IllegalStateException();
        System.out.println("/// How many block states there are.");
        System.out.println("pub const STATES: u16 = " + next + "\n");
        System.out.println("/// Each block's first state, its usual one, its name, and what sets its states apart. The last property");
        System.out.println("/// changes fastest from one state to the next.");
        System.out.println("priv const BLOCKS: [(u16, u16, str, str); " + rows.size() + "] = [");
        rows.forEach(System.out::println);
        System.out.println("]\n");
        order("BLOCKS_BY_NAME", "BLOCKS", blocks);
        System.out.println("/// The name of each item, by its number.");
        System.out.println("priv const ITEMS: [str; " + items.size() + "] = [");
        items.forEach(i -> System.out.println("    \"" + i + "\","));
        System.out.println("]\n");
        order("ITEMS_BY_NAME", "ITEMS", items);
        System.out.println();
        names("EFFECTS", BuiltInRegistries.MOB_EFFECT);
        names("POTIONS", BuiltInRegistries.POTION);
        names("ATTRIBUTES", BuiltInRegistries.ATTRIBUTE);
        names("INSTRUMENTS", BuiltInRegistries.INSTRUMENT);
        names("DECORATIONS", BuiltInRegistries.MAP_DECORATION_TYPE);
    }

    static <T> void names(String name, net.minecraft.core.Registry<T> of) {
        System.out.println("priv const " + name + ": [str; " + of.size() + "] = [");
        StringBuilder line = new StringBuilder("   ");
        for (T t : of) {
            String next = " \"" + of.getKey(t).getPath() + "\",";
            if (line.length() + next.length() > 150) { System.out.println(line); line = new StringBuilder("   "); }
            line.append(next);
        }
        System.out.println(line + "\n]" + (name.equals("DECORATIONS") ? "" : "\n"));
    }

    static void order(String name, String of, List<String> all) {
        System.out.println("/// Places in `" + of + "`, in the order of their names.");
        System.out.println("priv const " + name + ": [u16; " + all.size() + "] = [");
        List<Integer> order = IntStream.range(0, all.size()).boxed().sorted(Comparator.comparing(all::get)).toList();
        for (int i = 0; i < order.size(); i += 20) System.out.println("    " + order.subList(i, Math.min(i + 20, order.size())).stream().map(n -> n + ",").collect(Collectors.joining(" ")));
        System.out.println("]" + (name.startsWith("ITEMS") ? "" : "\n"));
    }
}
