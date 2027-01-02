import java.util.*;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.item.*;
import net.minecraft.world.level.EmptyBlockGetter;
import net.minecraft.world.level.block.*;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;

/**
 * Prints the table in src/item.blood, from vanilla's own registries. docs/building.md says how to run it.
 *
 * A block is only listed if we can do exactly what vanilla does with it. Only its class says that, so each was checked by hand.
 */
public class BlockItems {
    /**
     * What these change about being placed, removed, used or next to another block is in src/build.blood, src/react.blood
     * and src/fit.blood. What else they change needs something we don't have: drops, bone meal, beacons, mobs, arrows
     * or tools.
     */
    static final Map<String, String> KINDS = new HashMap<>();
    static void kind(String kind, String... classes) { for (String c : classes) KINDS.put(c, kind); }
    static {
        kind("Cube", "Block", "CakeBlock", "DropExperienceBlock", "StainedGlassBlock", "TransparentBlock", "TintedGlassBlock", "CryingObsidianBlock",
            "InfestedBlock", "RootedDirtBlock", "NetherrackBlock", "MossBlock", "AmethystBlock", "SculkBlock", "PoweredBlock",
            "ColoredFallingBlock", "HalfTransparentBlock", "IceBlock", "SoulSandBlock", "MagmaBlock", "SlimeBlock", "HoneyBlock", "MudBlock",
            "PumpkinBlock", "WeatheringCopperFullBlock", "CarpetBlock", "WoolCarpetBlock", "FlowerBlock", "WitherRoseBlock", "DeadBushBlock",
            "TallGrassBlock", "FungusBlock", "RootsBlock", "NetherSproutsBlock", "AzaleaBlock", "MushroomBlock", "SporeBlossomBlock", "CoralBlock",
            "BuddingAmethystBlock", "NyliumBlock", "TargetBlock", "CopperBulbBlock", "WeatheringCopperBulbBlock", "PressurePlateBlock", "WeightedPressurePlateBlock", "DaylightDetectorBlock", "TntBlock", "RedStoneOreBlock", "PowderSnowBlock");
        kind("Chest", "ChestBlock", "TrappedChestBlock");
        kind("Ender", "EnderChestBlock");
        kind("Aimed", "BarrelBlock", "DispenserBlock", "DropperBlock");
        kind("Shulker", "ShulkerBoxBlock");
        kind("Hopper", "HopperBlock");
        kind("Furnace", "FurnaceBlock", "BlastFurnaceBlock", "SmokerBlock");
        kind("Snowy", "GrassBlock", "MyceliumBlock", "SnowyDirtBlock"); // They have a second state, one lower, for when there is snow on top.
        kind("Pillar", "RotatedPillarBlock", "InfestedRotatedPillarBlock", "HayBlock");
        kind("Facing", "GlazedTerracottaBlock");
        kind("Powder", "ConcretePowderBlock");
        kind("Chain", "ChainBlock");
        kind("Soaks", "WaterloggedTransparentBlock", "WeatheringCopperGrateBlock", "MangroveRootsBlock", "HangingRootsBlock", "BaseCoralPlantBlock", "CoralPlantBlock");
        kind("Slab", "SlabBlock", "WeatheringCopperSlabBlock");
        kind("Stairs", "StairBlock", "WeatheringCopperStairBlock");
        kind("Linked", "FenceBlock", "WallBlock", "IronBarsBlock", "StainedGlassPaneBlock");
        kind("Seagrass", "SeagrassBlock");
        kind("Upright", "TorchBlock", "RedstoneTorchBlock", "BaseCoralFanBlock", "CoralFanBlock");
        kind("Sign", "StandingSignBlock");
        kind("Hanging", "CeilingHangingSignBlock");
        kind("Door", "DoorBlock", "WeatheringCopperDoorBlock");
        kind("Trapdoor", "TrapDoorBlock", "WeatheringCopperTrapDoorBlock");
        kind("Gate", "FenceGateBlock");
        kind("Switch", "LeverBlock", "ButtonBlock");
        kind("Bed", "BedBlock");
        kind("Ladder", "LadderBlock");
        kind("Hook", "TripWireHookBlock");
        kind("Wire", "TripWireBlock");
        kind("Rail", "RailBlock", "PoweredRailBlock", "DetectorRailBlock");
        kind("Lantern", "LanternBlock");
        kind("Cluster", "AmethystClusterBlock");
        kind("Vein", "GlowLichenBlock", "SculkVeinBlock");
        kind("Few", "CandleBlock", "SeaPickleBlock");
        kind("Petals", "PinkPetalsBlock");
        kind("Layers", "SnowLayerBlock");
        kind("Tall", "DoublePlantBlock", "TallFlowerBlock", "SmallDripleafBlock");
        kind("Dust", "RedStoneWireBlock");
        kind("Diode", "RepeaterBlock", "ComparatorBlock");
        kind("Observer", "ObserverBlock");
        kind("Lamp", "RedstoneLampBlock");
        kind("Note", "NoteBlock");
        kind("Piston", "PistonBaseBlock");
        kind("Mushroom", "HugeMushroomBlock");
        kind("Leaves", "LeavesBlock", "CherryLeavesBlock", "MangroveLeavesBlock");
    }
    /** For these the table has the first state of all, not the usual one. */
    static final Set<String> FIRST = Set.of("Chest", "Ender", "Aimed", "Shulker", "Hopper", "Furnace", "Hook", "Wire", "Pillar", "Facing", "Chain", "Slab", "Stairs", "Mushroom", "Ladder", "Lantern", "Cluster", "Petals", "Tall", "Sign", "Hanging", "Door", "Trapdoor", "Gate", "Switch", "Bed", "Dust", "Diode", "Observer", "Lamp", "Note", "Piston");
    /** Holding one of these, a creative player can't break blocks. */
    static final Set<String> GENTLE = Set.of("SwordItem", "TridentItem", "MaceItem", "DebugStickItem");

    /** These have more than one state, but are always placed in the same one. */
    static final Set<Class<?>> PLAIN = Set.of(CakeBlock.class, TargetBlock.class, CopperBulbBlock.class, WeatheringCopperBulbBlock.class, PressurePlateBlock.class, WeightedPressurePlateBlock.class, DaylightDetectorBlock.class, TntBlock.class, RedStoneOreBlock.class);

    /** How each item can be used. Others do more than place their block. */
    static final Set<Class<?>> PLACES = Set.of(BlockItem.class, StandingAndWallBlockItem.class, DoubleHighBlockItem.class, SignItem.class, HangingSignItem.class, BedItem.class, ItemNameBlockItem.class, SolidBucketItem.class);

    static final List<String> SOUNDS = new ArrayList<>();

    /** Which of SOUNDS placing this block makes: the sound, how loud it is, and how high it is played. */
    static int sound(BlockState state) {
        SoundType t = state.getSoundType();
        var made = state.is(Blocks.POWDER_SNOW) ? net.minecraft.sounds.SoundEvents.BUCKET_EMPTY_POWDER_SNOW : t.getPlaceSound(); // It comes from a bucket.
        String s = "    (" + BuiltInRegistries.SOUND_EVENT.getId(made) + ", " + (t.getVolume() + 1.0F) / 2.0F + ", " + t.getPitch() * 0.8F + "), // " + BuiltInRegistries.SOUND_EVENT.getKey(made).getPath();
        if (!SOUNDS.contains(s)) SOUNDS.add(s);
        return SOUNDS.indexOf(s);
    }

    public static void main(String[] args) throws Exception {
        java.io.PrintStream out = System.out; // Starting vanilla sends the usual one to its log.
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();
        System.setOut(out);
        List<String> rows = new ArrayList<>(), walls = new ArrayList<>();
        for (Item item : BuiltInRegistries.ITEM) {
            int id = BuiltInRegistries.ITEM.getId(item);
            String name = BuiltInRegistries.ITEM.getKey(item).getPath();
            if (GENTLE.contains(item.getClass().getSimpleName())) rows.add(row(id, 0, "Gentle", 0, name));
            if (!PLACES.contains(item.getClass())) continue;
            Block block = ((BlockItem) item).getBlock();
            BlockState state = block.defaultBlockState();
            String kind = KINDS.get(block.getClass().getSimpleName());
            if (kind == null) continue;
            if (kind.equals("Leaves")) state = state.setValue(LeavesBlock.PERSISTENT, true);
            if (state.hasProperty(BlockStateProperties.WATERLOGGED)) state = state.setValue(BlockStateProperties.WATERLOGGED, false); // Coral usually has some.
            if (item instanceof DoubleHighBlockItem != (kind.equals("Tall") && block != Blocks.PITCHER_PLANT || kind.equals("Door"))) throw new IllegalStateException("not as high as expected: " + block);
            if (item instanceof StandingAndWallBlockItem both) {
                var wall = StandingAndWallBlockItem.class.getDeclaredField("wallBlock");
                wall.setAccessible(true);
                walls.add("(" + first(block) + ", " + first((Block) wall.get(both)) + ")");
            }
            if (kind.equals("Cube") && !PLAIN.contains(block.getClass()) && block.getStateDefinition().getPossibleStates().size() > 1) throw new IllegalStateException("more to it than a cube: " + block);
            if (item.getDefaultMaxStackSize() != 64 && !(item instanceof SignItem || item instanceof BedItem || block == Blocks.CAKE || item instanceof SolidBucketItem || block instanceof ShulkerBoxBlock)) throw new IllegalStateException("doesn't stack: " + item);
            rows.add(row(id, FIRST.contains(kind) ? first(block) : Block.getId(state), kind, sound(state), name));
        }
        System.out.println("/// The number of each item, its first state, its kind, and its place in `SOUNDS`.\npriv const TABLE: [(u16, u16, Kind, u8); " + rows.size() + "] = [");
        rows.forEach(System.out::println);
        System.out.println("]\n\n/// Sounds of placing things: which one, how loud, and how high it is played.\npriv const SOUNDS: [(i32, f32, f32); " + SOUNDS.size() + "] = [");
        SOUNDS.forEach(System.out::println);
        System.out.println("]\n");
        System.out.println("/// Blocks that stand or hang from above, and what the same item places on a wall, by their first states.");
        System.out.println("priv const WALLS: [(u16, u16); " + walls.size() + "] = [");
        for (int i = 0; i < walls.size(); i += 8) System.out.println("    " + String.join(", ", walls.subList(i, Math.min(i + 8, walls.size()))) + ",");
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
        List<int[]> rare = new ArrayList<>();
        for (Item item : BuiltInRegistries.ITEM) {
            int id = BuiltInRegistries.ITEM.getId(item);
            int r = new ItemStack(item).getRarity().ordinal();
            int[] last = rare.isEmpty() ? null : rare.get(rare.size() - 1);
            if (last != null && last[1] == id - 1 && last[2] == r) last[1] = id;
            else rare.add(new int[] {id, id, r});
        }
        rare.removeIf(l -> l[2] == 0);
        System.out.println("\n/// The same for how special items are: 1 for uncommon, 2 for rare and 3 for epic.");
        System.out.println("priv const RARE: [(u16, u16, u8); " + rare.size() + "] = [");
        for (int[] l : rare) System.out.println("    (" + l[0] + ", " + l[1] + ", " + l[2] + "),");
        System.out.println("]");
        BlockState facing = Blocks.WHITE_GLAZED_TERRACOTTA.defaultBlockState();
        for (net.minecraft.core.Direction d : net.minecraft.core.Direction.Plane.HORIZONTAL)
            System.err.println(d + " is state " + (Block.getId(facing.setValue(GlazedTerracottaBlock.FACING, d)) - Block.getId(Blocks.WHITE_GLAZED_TERRACOTTA.getStateDefinition().getPossibleStates().get(0))));
        System.err.println("small bud: " + first(Blocks.SMALL_AMETHYST_BUD) + ", snow: " + first(Blocks.SNOW) + ", netherrack: " + first(Blocks.NETHERRACK));
        System.err.println("void air: " + Block.getId(Blocks.VOID_AIR.defaultBlockState()));
        System.err.println("items: " + BuiltInRegistries.ITEM.size());
    }

    static int first(Block block) { return Block.getId(block.getStateDefinition().getPossibleStates().get(0)); }

    static String row(int id, int state, String kind, int sound, String name) {
        return "    (" + id + ", " + state + ", ." + kind + ", " + sound + "), // " + name;
    }
}
