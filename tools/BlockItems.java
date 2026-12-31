import java.util.*;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.item.*;
import net.minecraft.world.level.EmptyBlockGetter;
import net.minecraft.world.level.block.*;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Prints the table in src/item.blood, from vanilla's own registries. docs/building.md says how to run it.
 *
 * A block is only listed if we can do exactly what vanilla does with it: a full cube of ordinary
 * slipperiness, whose class changes nothing about being placed, removed, used or next to another block that src/react.blood doesn't do.
 */
public class BlockItems {
    /** Classes checked by hand. What else they change needs something we don't have: drops, bone meal, beacons, mobs, arrows or redstone. */
    static final Set<String> PLAIN = Set.of(
        "Block", "DropExperienceBlock", "StainedGlassBlock", "TransparentBlock", "TintedGlassBlock", "CryingObsidianBlock",
        "InfestedBlock", "RootedDirtBlock", "NetherrackBlock", "MossBlock", "AmethystBlock", "SculkBlock", "PoweredBlock",
        "ColoredFallingBlock"); // Sand and gravel. See src/react.blood.
    /** These have a second state, one lower, for when there is snow on top. */
    static final Set<String> SNOWY = Set.of("GrassBlock", "MyceliumBlock", "SnowyDirtBlock");
    static final Set<String> PILLAR = Set.of("RotatedPillarBlock", "InfestedRotatedPillarBlock");
    /** Holding one of these, a creative player can't break blocks. */
    static final Set<String> GENTLE = Set.of("SwordItem", "TridentItem", "MaceItem", "DebugStickItem");

    static final List<String> SOUNDS = new ArrayList<>();

    /** Which of SOUNDS placing this block makes: the sound, and how high it is played. All are equally loud. */
    static int sound(BlockState state) {
        SoundType t = state.getSoundType();
        if (t.getVolume() != 1) throw new IllegalStateException("not as loud as the rest: " + state);
        String s = "    (" + BuiltInRegistries.SOUND_EVENT.getId(t.getPlaceSound()) + ", " + t.getPitch() * 0.8F + "), // " + BuiltInRegistries.SOUND_EVENT.getKey(t.getPlaceSound()).getPath();
        if (!SOUNDS.contains(s)) SOUNDS.add(s);
        return SOUNDS.indexOf(s);
    }

    public static void main(String[] args) {
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();
        List<String> rows = new ArrayList<>();
        for (Item item : BuiltInRegistries.ITEM) {
            int id = BuiltInRegistries.ITEM.getId(item);
            String name = BuiltInRegistries.ITEM.getKey(item).getPath();
            if (GENTLE.contains(item.getClass().getSimpleName())) rows.add(row(id, 0, "Gentle", 0, name));
            if (item.getClass() != BlockItem.class) continue;
            Block block = ((BlockItem) item).getBlock();
            BlockState state = block.defaultBlockState();
            String kind = block.getClass().getSimpleName();
            boolean cube = block.getFriction() == 0.6F && block.getSpeedFactor() == 1 && block.getJumpFactor() == 1;
            for (BlockState s : block.getStateDefinition().getPossibleStates()) cube &= s.isCollisionShapeFullBlock(EmptyBlockGetter.INSTANCE, BlockPos.ZERO);
            if (!cube || item.getDefaultMaxStackSize() != 64) continue;
            int first = Block.getId(block.getStateDefinition().getPossibleStates().get(0));
            if (PLAIN.contains(kind)) rows.add(row(id, Block.getId(state), "Cube", sound(state), name));
            if (SNOWY.contains(kind)) rows.add(row(id, Block.getId(state), "Snowy", sound(state), name));
            if (PILLAR.contains(kind)) rows.add(row(id, first, "Pillar", sound(state), name));
            if (kind.equals("ConcretePowderBlock")) rows.add(row(id, Block.getId(state), "Powder", sound(state), name));
            if (kind.equals("GlazedTerracottaBlock")) rows.add(row(id, first, "Facing", sound(state), name));
        }
        System.out.println("priv const TABLE: [(u16, u16, Kind, u8); " + rows.size() + "] = [");
        rows.forEach(System.out::println);
        System.out.println("]\n\npriv const SOUNDS: [(i32, f32); " + SOUNDS.size() + "] = [");
        SOUNDS.forEach(System.out::println);
        System.out.println("]\n");
        // Neighbours with the same limit share a row.
        List<int[]> limits = new ArrayList<>();
        for (Item item : BuiltInRegistries.ITEM) {
            int id = BuiltInRegistries.ITEM.getId(item);
            int most = item.getDefaultMaxStackSize();
            int[] last = limits.isEmpty() ? null : limits.get(limits.size() - 1);
            if (last != null && last[1] == id - 1 && last[2] == most) last[1] = id;
            else limits.add(new int[] {id, id, most});
        }
        limits.removeIf(l -> l[2] == 64);
        System.out.println("/// The first and last number of items next to each other that don't stack to 64, and what they do stack to.");
        System.out.println("priv const LIMITS: [(u16, u16, u8); " + limits.size() + "] = [");
        for (int[] l : limits) System.out.println("    (" + l[0] + ", " + l[1] + ", " + l[2] + "), // " + BuiltInRegistries.ITEM.getKey(BuiltInRegistries.ITEM.byId(l[0])).getPath() + (l[0] == l[1] ? "" : " to " + BuiltInRegistries.ITEM.getKey(BuiltInRegistries.ITEM.byId(l[1])).getPath()));
        System.out.println("]");
        BlockState facing = Blocks.WHITE_GLAZED_TERRACOTTA.defaultBlockState();
        for (net.minecraft.core.Direction d : net.minecraft.core.Direction.Plane.HORIZONTAL)
            System.err.println(d + " is state " + (Block.getId(facing.setValue(GlazedTerracottaBlock.FACING, d)) - Block.getId(Blocks.WHITE_GLAZED_TERRACOTTA.getStateDefinition().getPossibleStates().get(0))));
        System.err.println("void air: " + Block.getId(Blocks.VOID_AIR.defaultBlockState()));
        System.err.println("items: " + BuiltInRegistries.ITEM.size());
    }

    static String row(int id, int state, String kind, int sound, String name) {
        return "    (" + id + ", " + state + ", ." + kind + ", " + sound + "), // " + name;
    }
}
