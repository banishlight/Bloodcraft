import java.io.*;
import java.util.*;
import java.util.stream.*;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.level.EmptyBlockGetter;
import net.minecraft.world.level.block.*;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.material.*;
import net.minecraft.world.phys.shapes.*;

/**
 * Prints the tables in src/facts.blood, from vanilla's own registries. docs/building.md says how to run it.
 *
 * Every number comes from asking vanilla about a state, except for what it only knows once a world is open: tags,
 * which are read from its files.
 */
public class Facts {
    static final EmptyBlockGetter G = EmptyBlockGetter.INSTANCE;
    static final BlockPos P = BlockPos.ZERO;
    static final Direction[] WAYS = Direction.values();
    /** How finely faces are compared. No shape needs more. */
    static final int FINE = 64;

    static final List<String> grids = new ArrayList<>();
    static final List<VoxelShape> gridShapes = new ArrayList<>();
    static final List<BitSet> faces = new ArrayList<>();
    static final List<String> sides = new ArrayList<>(), feels = new ArrayList<>();
    static final List<Double> points = new ArrayList<>();
    static final Map<String, Integer> pointsAt = new HashMap<>();
    static final List<Long> cells = new ArrayList<>();

    static int place(List<String> all, String one) {
        if (!all.contains(one)) all.add(one);
        return all.indexOf(one);
    }

    static Set<Block> tag(String name) throws IOException {
        Set<Block> all = new HashSet<>();
        String text = new String(Facts.class.getResourceAsStream("/data/minecraft/tags/block/" + name + ".json").readAllBytes());
        for (var value : com.google.gson.JsonParser.parseString(text).getAsJsonObject().getAsJsonArray("values")) {
            String s = value.getAsString();
            if (s.startsWith("#")) all.addAll(tag(s.substring("#minecraft:".length())));
            else all.add(BuiltInRegistries.BLOCK.get(net.minecraft.resources.ResourceLocation.parse(s)));
        }
        return all;
    }

    /** Where the cells of a shape begin and end, along each axis. */
    static double[][] coords(VoxelShape s) throws ReflectiveOperationException {
        double[][] at = new double[3][];
        var m = VoxelShape.class.getDeclaredMethod("getCoords", Direction.Axis.class);
        m.setAccessible(true);
        for (Direction.Axis a : Direction.Axis.values()) at[a.ordinal()] = ((it.unimi.dsi.fastutil.doubles.DoubleList) m.invoke(s, a)).toDoubleArray();
        return at;
    }

    static DiscreteVoxelShape cells(VoxelShape s) throws ReflectiveOperationException {
        var f = VoxelShape.class.getDeclaredField("shape");
        f.setAccessible(true);
        return (DiscreteVoxelShape) f.get(s);
    }

    /** What a shape covers of one side of its block. Vanilla looks at the outermost layer of cells, even if that is empty. */
    static BitSet face(VoxelShape s, Direction way) throws ReflectiveOperationException {
        BitSet all = new BitSet();
        Direction.Axis axis = way.getAxis();
        boolean far = way.getAxisDirection() == Direction.AxisDirection.POSITIVE;
        if (s.isEmpty() || Math.abs(far ? s.max(axis) - 1 : s.min(axis)) > 1e-7) return all;
        Direction.Axis u = axis == Direction.Axis.X ? Direction.Axis.Y : Direction.Axis.X, v = axis == Direction.Axis.Z ? Direction.Axis.Y : Direction.Axis.Z;
        double[][] at = coords(s);
        DiscreteVoxelShape d = cells(s);
        int layer = far ? d.getSize(axis) - 1 : 0;
        for (Direction.Axis a : List.of(u, v)) for (double p : at[a.ordinal()]) if (p * FINE != Math.rint(p * FINE)) throw new IllegalStateException("finer than expected: " + s);
        for (int m = 0; m < d.getSize(u); m++) for (int n = 0; n < d.getSize(v); n++) {
            if (!(axis == Direction.Axis.X ? d.isFull(layer, m, n) : axis == Direction.Axis.Y ? d.isFull(m, layer, n) : d.isFull(m, n, layer))) continue;
            for (int i = Math.max(0, (int) (at[u.ordinal()][m] * FINE)); i < at[u.ordinal()][m + 1] * FINE && i < FINE; i++)
                for (int k = Math.max(0, (int) (at[v.ordinal()][n] * FINE)); k < at[v.ordinal()][n + 1] * FINE && k < FINE; k++) all.set(i * FINE + k);
        }
        return all;
    }

    /** The number of a shape's six faces. */
    static int sidesOf(VoxelShape s) throws ReflectiveOperationException {
        List<Integer> six = new ArrayList<>();
        for (Direction way : WAYS) {
            BitSet f = face(s, way);
            if (!faces.contains(f)) faces.add(f);
            six.add(faces.indexOf(f));
        }
        return place(sides, six.toString());
    }

    static int points(double[] some) {
        return pointsAt.computeIfAbsent(Arrays.toString(some), k -> {
            for (double d : some) points.add(d);
            return points.size() - some.length;
        });
    }

    /** The number of a collision shape. */
    static int gridOf(VoxelShape s) throws ReflectiveOperationException {
        if (s.isEmpty()) return 0;
        if (s == Shapes.block()) return 1;
        double[][] at = coords(s);
        DiscreteVoxelShape d = cells(s);
        BitSet full = new BitSet();
        int nx = at[0].length - 1, ny = at[1].length - 1, nz = at[2].length - 1;
        for (int x = 0; x < nx; x++) for (int y = 0; y < ny; y++) for (int z = 0; z < nz; z++) if (d.isFull(x, y, z)) full.set((x * ny + y) * nz + z);
        String key = Arrays.deepToString(at) + full;
        if (keys.containsKey(key)) return keys.get(key);
        int from = cells.size();
        long[] words = full.toLongArray();
        for (int i = 0; i * 64 < nx * ny * nz; i++) cells.add(i < words.length ? words[i] : 0);
        grids.add("    Grid { x: " + points(at[0]) + ", y: " + points(at[1]) + ", z: " + points(at[2]) + ", nx: " + nx + ", ny: " + ny + ", nz: " + nz + ", cells: " + from + ", sides: " + (aimed ? 0 : sidesOf(s)) + " }, // " + grids.size());
        gridShapes.add(s);
        keys.put(key, grids.size() - 1);
        return grids.size() - 1;
    }

    static final Map<String, Integer> keys = new HashMap<>();
    /** Whether shapes are only for aiming at from here on. Nothing asks what their sides cover. */
    static boolean aimed = false;

    /** Adds a row about a state, or has the last one go on if it says the same. */
    static void extend(List<int[]> rows, int state, int... what) {
        int[] last = rows.isEmpty() ? null : rows.get(rows.size() - 1);
        if (last != null && last[1] == state - 1 && Arrays.equals(Arrays.copyOfRange(last, 2, last.length), what)) {
            last[1] = state;
            return;
        }
        int[] row = new int[what.length + 2];
        row[0] = row[1] = state;
        System.arraycopy(what, 0, row, 2, what.length);
        rows.add(row);
    }

    static List<String> rows(List<int[]> rows) { return rows.stream().map(r -> "(" + Arrays.stream(r).mapToObj(Integer::toString).collect(Collectors.joining(", ")) + ")").toList(); }

    /** Gives blocks and water their tags, which vanilla only does once a world is open. */
    static void bindTags() throws Exception {
        bind(BuiltInRegistries.BLOCK, "block");
        bind(BuiltInRegistries.FLUID, "fluid");
        Blocks.rebuildCache();
    }

    static <T> void bind(net.minecraft.core.Registry<T> registry, String folder) throws Exception {
        Map<net.minecraft.tags.TagKey<T>, List<net.minecraft.core.Holder<T>>> all = new HashMap<>();
        var jar = Facts.class.getResource("/data/minecraft/tags/" + folder).toURI();
        try (var in = java.nio.file.FileSystems.newFileSystem(jar, Map.of()); var files = java.nio.file.Files.walk(in.getPath("/data/minecraft/tags/" + folder))) {
            var root = in.getPath("/data/minecraft/tags/" + folder);
            for (var f : files.filter(f -> f.toString().endsWith(".json")).toList()) {
                String name = root.relativize(f).toString().replace(".json", "");
                List<net.minecraft.core.Holder<T>> some = new ArrayList<>();
                for (String one : new TreeSet<>(members(folder, name))) some.add(registry.getHolderOrThrow(net.minecraft.resources.ResourceKey.create(registry.key(), net.minecraft.resources.ResourceLocation.parse(one))));
                all.put(net.minecraft.tags.TagKey.create(registry.key(), net.minecraft.resources.ResourceLocation.withDefaultNamespace(name)), some);
            }
        }
        registry.bindTags(all);
    }

    static Set<String> members(String folder, String name) throws IOException {
        Set<String> all = new HashSet<>();
        String text = new String(Facts.class.getResourceAsStream("/data/minecraft/tags/" + folder + "/" + name + ".json").readAllBytes());
        for (var value : com.google.gson.JsonParser.parseString(text).getAsJsonObject().getAsJsonArray("values")) {
            String s = value.getAsString();
            if (s.startsWith("#")) all.addAll(members(folder, s.substring("#minecraft:".length())));
            else all.add(s);
        }
        return all;
    }

    /** What may stand on a block or hang from it. Their order is that of the constants in src/facts.blood, after a sturdy side and a full one for each way. */
    static final List<String> BEARS = List.of("CENTER_UP", "CENTER_DOWN", "HANGS", "RIGID", "HARD", "LAYERS", "THERE", "SOIL", "DRY", "ROSE", "FUNGUS", "ROOTS", "AZALEA", "MUSHROOM", "OPAQUE", "SEAGRASS", "PICKLE", "DRIPLEAF", "COVERS", "WHOLE", "CONDUCTS", "CHOKES", "DUST", "PLATE", "CAPPED");

    /** Whether a plant can grow on a block, as the plant itself says. */
    static boolean grows(Block plant, BlockState on) throws ReflectiveOperationException {
        for (Class<?> c = plant.getClass(); c != Block.class; c = c.getSuperclass()) {
            try {
                var m = c.getDeclaredMethod("mayPlaceOn", BlockState.class, net.minecraft.world.level.BlockGetter.class, BlockPos.class);
                m.setAccessible(true);
                return (boolean) m.invoke(plant, on, G, P);
            } catch (NoSuchMethodException e) { }
        }
        throw new IllegalStateException("not a plant: " + plant);
    }

    static long bears(BlockState s) throws ReflectiveOperationException {
        VoxelShape c = s.getCollisionShape(G, P);
        long bits = 0;
        for (Direction way : WAYS) {
            if (s.isFaceSturdy(G, P, way)) bits |= 1L << way.ordinal();
            if (Block.isFaceFull(s.getBlockSupportShape(G, P), way) || Block.isFaceFull(c, way)) bits |= 1L << 6 + way.ordinal();
        }
        boolean down = s.isFaceSturdy(G, P, Direction.DOWN, SupportType.CENTER);
        boolean[] all = {
            s.isFaceSturdy(G, P, Direction.UP, SupportType.CENTER), down, down && !s.is(net.minecraft.tags.BlockTags.UNSTABLE_BOTTOM_CENTER), s.isFaceSturdy(G, P, Direction.UP, SupportType.RIGID), s.isSolid(),
            !s.is(net.minecraft.tags.BlockTags.SNOW_LAYER_CANNOT_SURVIVE_ON) && (s.is(net.minecraft.tags.BlockTags.SNOW_LAYER_CAN_SURVIVE_ON) || Block.isFaceFull(c, Direction.UP) || s.is(Blocks.SNOW) && s.getValue(SnowLayerBlock.LAYERS) == 8),
            !s.isAir(), grows(Blocks.DANDELION, s), grows(Blocks.DEAD_BUSH, s), grows(Blocks.WITHER_ROSE, s), grows(Blocks.CRIMSON_FUNGUS, s), grows(Blocks.CRIMSON_ROOTS, s), grows(Blocks.AZALEA, s),
            s.is(net.minecraft.tags.BlockTags.MUSHROOM_GROW_BLOCK), grows(Blocks.RED_MUSHROOM, s), grows(Blocks.SEAGRASS, s), grows(Blocks.SEA_PICKLE, s), grows(Blocks.SMALL_DRIPLEAF, s), Block.isFaceFull(c, Direction.DOWN), s.isCollisionShapeFullBlock(G, P), s.isRedstoneConductor(G, P), s.isSuffocating(G, P),
            s.isFaceSturdy(G, P, Direction.UP) || s.is(Blocks.HOPPER), s.isFaceSturdy(G, P, Direction.UP, SupportType.RIGID) || s.isFaceSturdy(G, P, Direction.UP, SupportType.CENTER), Block.isFaceFull(c, Direction.UP)};
        if (all.length != BEARS.size()) throw new IllegalStateException();
        for (int i = 0; i < all.length; i++) if (all[i]) bits |= 1L << 12 + i;
        return bits;
    }

    /** Which side the block is on that a block needs to stay, and what that one must bear. Null if it needs none. */
    static Object[] needs(BlockState s) {
        Block b = s.getBlock();
        if (b instanceof DoublePlantBlock && s.getValue(DoublePlantBlock.HALF) == net.minecraft.world.level.block.state.properties.DoubleBlockHalf.UPPER) return null;
        if (b instanceof WallTorchBlock || b instanceof RedstoneWallTorchBlock || b instanceof LadderBlock || b instanceof BaseCoralWallFanBlock || b instanceof AmethystClusterBlock || b instanceof TripWireHookBlock) {
            Direction way = b instanceof AmethystClusterBlock ? s.getValue(AmethystClusterBlock.FACING) : s.getValue(HorizontalDirectionalBlock.FACING);
            return new Object[] {way.getOpposite(), way.ordinal()};
        }
        if (b instanceof DoorBlock) return s.getValue(DoorBlock.HALF) == net.minecraft.world.level.block.state.properties.DoubleBlockHalf.UPPER ? null : new Object[] {Direction.DOWN, Direction.UP.ordinal()};
        if (b instanceof FaceAttachedHorizontalDirectionalBlock && !(b instanceof GrindstoneBlock)) { // Those stay anywhere.
            Direction way = switch (s.getValue(FaceAttachedHorizontalDirectionalBlock.FACE)) {
                case FLOOR -> Direction.UP;
                case CEILING -> Direction.DOWN;
                default -> s.getValue(HorizontalDirectionalBlock.FACING);
            };
            return new Object[] {way.getOpposite(), way.ordinal()};
        }
        if (b instanceof CakeBlock || b instanceof CandleCakeBlock) return new Object[] {Direction.DOWN, "HARD"};
        if (b instanceof WallSignBlock) return new Object[] {s.getValue(WallSignBlock.FACING).getOpposite(), "HARD"};
        if (b instanceof StandingSignBlock) return new Object[] {Direction.DOWN, "HARD"};
        if (b instanceof CeilingHangingSignBlock) return new Object[] {Direction.UP, "CENTER_DOWN"};
        if (b instanceof LanternBlock) return s.getValue(LanternBlock.HANGING) ? new Object[] {Direction.UP, "HANGS"} : new Object[] {Direction.DOWN, "CENTER_UP"};
        if (b instanceof SporeBlossomBlock) return new Object[] {Direction.UP, "HANGS"};
        if (b instanceof HangingRootsBlock) return new Object[] {Direction.UP, Direction.DOWN.ordinal()};
        String what = b instanceof BaseTorchBlock || b instanceof CandleBlock ? "CENTER_UP" : b instanceof BaseRailBlock || b instanceof DiodeBlock ? "RIGID" : b instanceof RedStoneWireBlock ? "DUST" : b instanceof BasePressurePlateBlock ? "PLATE" : b instanceof SnowLayerBlock ? "LAYERS" : b instanceof CarpetBlock ? "THERE"
            : b instanceof DeadBushBlock ? "DRY" : b instanceof WitherRoseBlock ? "ROSE" : b instanceof FungusBlock ? "FUNGUS" : b instanceof RootsBlock || b instanceof NetherSproutsBlock ? "ROOTS"
            : b instanceof AzaleaBlock ? "AZALEA" : b instanceof MushroomBlock ? "MUSHROOM" : b instanceof SeagrassBlock ? "SEAGRASS" : b instanceof SeaPickleBlock ? "PICKLE" : b instanceof SmallDripleafBlock ? "DRIPLEAF"
            : b instanceof FlowerBlock || b instanceof TallGrassBlock || b instanceof PinkPetalsBlock || b.getClass() == DoublePlantBlock.class || b instanceof TallFlowerBlock ? "SOIL" : null;
        if (b instanceof BaseCoralPlantTypeBlock) return new Object[] {Direction.DOWN, Direction.UP.ordinal()};
        return what == null ? null : new Object[] {Direction.DOWN, what};
    }

    /** What a block does, as far as src/build.blood and src/react.blood know. */
    static String family(Block b) {
        if (b == Blocks.WATER) return "Water";
        if (b == Blocks.BUBBLE_COLUMN) return "Bubbles";
        if (b instanceof SpreadingSnowyDirtBlock) return "Turf";
        if (b instanceof SnowyDirtBlock) return "Snowy";
        if (b instanceof ConcretePowderBlock) return "Powder";
        if (b instanceof ColoredFallingBlock) return "Sand";
        if (b instanceof SlabBlock) return "Slab";
        if (b instanceof StairBlock) return "Stairs";
        if (b instanceof FenceBlock) return "Fence";
        if (b instanceof FenceGateBlock) return "Gate";
        if (b instanceof WallBlock) return "Wall";
        if (b instanceof IronBarsBlock) return "Pane";
        if (b instanceof RailBlock) return "Rail";
        if (b instanceof PoweredRailBlock) return "Booster";
        if (b instanceof DetectorRailBlock) return "Detector";
        if (b instanceof PoweredBlock) return "Power";
        if (b instanceof RedStoneWireBlock) return "Dust";
        if (b instanceof RedstoneTorchBlock) return "Torch";
        if (b instanceof RepeaterBlock) return "Repeater";
        if (b instanceof ComparatorBlock) return "Comparator";
        if (b instanceof ObserverBlock) return "Observer";
        if (b instanceof RedstoneLampBlock) return "Lamp";
        if (b instanceof CopperBulbBlock) return "Bulb";
        if (b instanceof TargetBlock) return "Target";
        if (b instanceof DaylightDetectorBlock) return "Daylight";
        if (b instanceof BasePressurePlateBlock) return "Plate";
        if (b instanceof NoteBlock) return "Note";
        if (b instanceof net.minecraft.world.level.block.piston.PistonBaseBlock) return "Piston";
        if (b instanceof net.minecraft.world.level.block.piston.PistonHeadBlock) return "Head";
        if (b instanceof net.minecraft.world.level.block.piston.MovingPistonBlock) return "Moving";
        if (b instanceof TntBlock) return "Tnt";
        if (b instanceof RedStoneOreBlock) return "Ore";
        if (b instanceof TripWireBlock) return "Tripwire";
        if (b instanceof TripWireHookBlock) return "Hook";
        if (b instanceof TrappedChestBlock) return "Trapped";
        if (b instanceof ChestBlock) return "Chest";
        if (b instanceof EnderChestBlock) return "Ender";
        if (b instanceof BarrelBlock) return "Barrel";
        if (b instanceof ShulkerBoxBlock) return "Shulker";
        if (b instanceof HopperBlock) return "Hopper";
        if (b instanceof DropperBlock) return "Dropper";
        if (b instanceof DispenserBlock) return "Dispenser";
        if (b instanceof CraftingTableBlock && !(b instanceof SmithingTableBlock || b instanceof FletchingTableBlock)) return "Table";
        if (b instanceof FurnaceBlock) return "Furnace";
        if (b instanceof BlastFurnaceBlock) return "Blaster";
        if (b instanceof SmokerBlock) return "Smoker";
        if (b instanceof CoralBlock) return "Reef";
        if (b instanceof CoralPlantBlock || b instanceof CoralFanBlock || b instanceof CoralWallFanBlock) return "Coral";
        if (b instanceof BuddingAmethystBlock) return "Budding";
        if (b instanceof NyliumBlock) return "Nylium";
        if (b instanceof MultifaceBlock) return "Vein";
        if (b instanceof SnowLayerBlock) return "Layers";
        if (b instanceof MushroomBlock) return "Toadstool";
        if (b instanceof DoublePlantBlock && (needs(b.defaultBlockState()) != null)) return "Tall";
        if (b instanceof DoorBlock) return "Door";
        if (b instanceof TrapDoorBlock) return "Trapdoor";
        if (b instanceof LeverBlock) return "Lever";
        if (b instanceof ButtonBlock) return "Button";
        if (b instanceof BedBlock) return "Bed";
        if (b instanceof CakeBlock) return "Cake";
        if (b instanceof CandleCakeBlock) return "Candled";
        if (b instanceof CeilingHangingSignBlock || b instanceof WallHangingSignBlock) return "Hanging";
        if (b instanceof SignBlock) return "Sign";
        if (needs(b.defaultBlockState()) != null) return "Held";
        if (b instanceof LeavesBlock) return "Leaves";
        if (b instanceof HugeMushroomBlock) return "Mushroom";
        if (b instanceof IceBlock && b.getClass() == IceBlock.class) return "Ice";
        if (b == Blocks.SOUL_SAND || b == Blocks.MAGMA_BLOCK) return "Vent";
        if (b == Blocks.SLIME_BLOCK) return "Slime";
        if (b == Blocks.HONEY_BLOCK) return "Honey";
        if (b instanceof SimpleWaterloggedBlock) return "Soaks";
        return "Plain";
    }

    /** 1 more than what a comparator reads from a block, or 0 if it reads nothing. What depends on more than the state, such as what is in a chest, counts as empty. */
    static int reads(BlockState s) {
        if (!s.hasAnalogOutputSignal()) return 0;
        if (s.getBlock() instanceof CopperBulbBlock) return s.getValue(CopperBulbBlock.LIT) ? 16 : 1;
        try {
            return 1 + s.getAnalogOutputSignal(null, P);
        } catch (NullPointerException e) {
            return 1;
        }
    }

    /** How a mob that looks for its way sees a block. */
    static int walk(BlockState s) throws ReflectiveOperationException {
        var m = net.minecraft.world.level.pathfinder.WalkNodeEvaluator.class.getDeclaredMethod("getPathTypeFromState", net.minecraft.world.level.BlockGetter.class, BlockPos.class);
        m.setAccessible(true);
        var one = new net.minecraft.world.level.BlockGetter() {
            public net.minecraft.world.level.block.entity.BlockEntity getBlockEntity(BlockPos p) { return null; }
            public BlockState getBlockState(BlockPos p) { return s; }
            public FluidState getFluidState(BlockPos p) { return s.getFluidState(); }
            public int getHeight() { return 384; }
            public int getMinBuildHeight() { return -64; }
        };
        return ((net.minecraft.world.level.pathfinder.PathType) m.invoke(null, one, P)).ordinal();
    }

    static final List<String> blasts = new ArrayList<>(List.of("0.0")), hards = new ArrayList<>(List.of("0.0"));

    /** How much an explosion loses on the way through a block, as a place in `blasts`. It loses nothing in air. */
    static int blast(BlockState s) {
        if (s.isAir() && s.getFluidState().isEmpty()) return 0;
        float most = Math.max(s.getBlock().getExplosionResistance(), fluidResistance(s.getFluidState()));
        return place(blasts, Float.toString((most + 0.3F) * 0.3F));
    }

    static float fluidResistance(FluidState f) {
        try {
            var m = Fluid.class.getDeclaredMethod("getExplosionResistance");
            m.setAccessible(true);
            return (float) m.invoke(f.getType());
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException(e);
        }
    }

    /** What a piston does to a block: 0 if it moves it, 1 if it breaks it, 2 if it can't, and 3 if it only pushes it. */
    static int push(BlockState s) {
        if (s.getBlock() instanceof net.minecraft.world.level.block.piston.PistonBaseBlock) return s.getValue(net.minecraft.world.level.block.piston.PistonBaseBlock.EXTENDED) ? 2 : 0;
        if (s.isAir()) return 0;
        boolean fixed = s.is(Blocks.OBSIDIAN) || s.is(Blocks.CRYING_OBSIDIAN) || s.is(Blocks.RESPAWN_ANCHOR) || s.is(Blocks.REINFORCED_DEEPSLATE) || s.getDestroySpeed(G, P) == -1;
        if (fixed && s.getPistonPushReaction() == PushReaction.DESTROY) throw new IllegalStateException("breaks, but can't be broken: " + s);
        if (fixed) return 2;
        return switch (s.getPistonPushReaction()) {
            case DESTROY -> 1;
            case BLOCK -> 2;
            case PUSH_ONLY -> s.hasBlockEntity() ? 2 : 3;
            default -> s.hasBlockEntity() ? 2 : 0;
        };
    }

    static final List<String> clicks = new ArrayList<>();

    static Object field(Block b, Class<?> of, String name) throws ReflectiveOperationException {
        var f = of.getDeclaredField(name);
        f.setAccessible(true);
        return f.get(b);
    }

    /** How something that opens or is pressed sounds, and what hands can do with it. */
    static void clicks(Block b, int first) throws ReflectiveOperationException {
        net.minecraft.sounds.SoundEvent on, off;
        int time = 1;
        if (b instanceof FenceGateBlock) {
            var type = (net.minecraft.world.level.block.state.properties.WoodType) field(b, FenceGateBlock.class, "type");
            on = type.fenceGateOpen();
            off = type.fenceGateClose();
        } else if (b instanceof DoorBlock d) {
            on = d.type().doorOpen();
            off = d.type().doorClose();
            time = d.type().canOpenByHand() ? 1 : 0;
        } else if (b instanceof TrapDoorBlock) {
            var type = (net.minecraft.world.level.block.state.properties.BlockSetType) field(b, TrapDoorBlock.class, "type");
            on = type.trapdoorOpen();
            off = type.trapdoorClose();
            time = type.canOpenByHand() ? 1 : 0;
        } else if (b instanceof ButtonBlock) {
            var type = (net.minecraft.world.level.block.state.properties.BlockSetType) field(b, ButtonBlock.class, "type");
            on = type.buttonClickOn();
            off = type.buttonClickOff();
            time = (int) field(b, ButtonBlock.class, "ticksToStayPressed");
        } else if (b instanceof BasePressurePlateBlock) {
            var type = (net.minecraft.world.level.block.state.properties.BlockSetType) field(b, BasePressurePlateBlock.class, "type");
            on = type.pressurePlateClickOn();
            off = type.pressurePlateClickOff();
            time = b instanceof WeightedPressurePlateBlock ? 10 : 20;
        } else {
            return;
        }
        clicks.add("(" + first + ", " + BuiltInRegistries.SOUND_EVENT.getId(on) + ", " + BuiltInRegistries.SOUND_EVENT.getId(off) + ", " + time + ")");
    }

    static void list(String about, String name, String type, List<?> all, int wide) {
        System.out.println(about + "\npriv const " + name + ": [" + type + "; " + all.size() + "] = [");
        for (int i = 0; i < all.size(); i += wide) System.out.println("    " + all.subList(i, Math.min(i + wide, all.size())).stream().map(n -> n + ",").collect(Collectors.joining(" ")));
        System.out.println("]\n");
    }

    public static void main(String[] args) throws Exception {
        PrintStream out = System.out; // Starting vanilla sends the usual one to its log.
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();
        System.setOut(out);
        bindTags();
        Set<Block> walls = tag("walls"), fences = tag("fences"), wooden = tag("wooden_fences"), logs = tag("logs"), fire = tag("fire"), signs = tag("signs"), post = tag("wall_post_override"), shulkers = tag("shulker_boxes"), snow = tag("snow");
        for (Block b : BuiltInRegistries.BLOCK) if (walls.contains(b) != b instanceof WallBlock || fences.contains(b) != b instanceof FenceBlock) throw new IllegalStateException("tags differ from classes: " + b);

        faces.add(new BitSet());
        sidesOf(Shapes.empty());
        grids.add("    Grid { x: 0, y: 0, z: 0, nx: 0, ny: 0, nz: 0, cells: 0, sides: 0 }, // Nothing.");
        gridShapes.add(Shapes.empty());
        points(new double[] {0, 1});
        cells.add(1L);
        grids.add("    Grid { x: 0, y: 0, z: 0, nx: 1, ny: 1, nz: 1, cells: 0, sides: " + sidesOf(Shapes.block()) + " }, // A full cube.");
        gridShapes.add(Shapes.block());
        VoxelShape[] tests = {Block.box(7, 0, 0, 9, 16, 9), Block.box(7, 0, 7, 9, 16, 16), Block.box(0, 0, 7, 9, 16, 9), Block.box(7, 0, 7, 16, 16, 9), Block.box(7, 0, 7, 9, 16, 9)};

        List<String> kinds = new ArrayList<>();
        Map<String, Integer> kindAt = new HashMap<>();
        List<Integer> kindOf = new ArrayList<>(), starts = new ArrayList<>();
        List<String> ages = new ArrayList<>();
        Map<Integer, VoxelShape> lightShapes = new HashMap<>();
        Set<String> wide = new TreeSet<>();
        for (Block b : BuiltInRegistries.BLOCK) {
            int first = Block.getId(b.getStateDefinition().getPossibleStates().get(0));
            starts.add(first);
            Block next = WeatheringCopper.NEXT_BY_BLOCK.get().get(b);
            String family = family(b);
            if (b instanceof CoralBlock || b instanceof CoralPlantBlock || b instanceof CoralFanBlock || b instanceof CoralWallFanBlock) {
                var dead = b.getClass().getDeclaredField("deadBlock");
                dead.setAccessible(true);
                next = (Block) dead.get(b);
            }
            if (b == Blocks.SMALL_AMETHYST_BUD) next = Blocks.MEDIUM_AMETHYST_BUD;
            if (b == Blocks.MEDIUM_AMETHYST_BUD) next = Blocks.LARGE_AMETHYST_BUD;
            if (b == Blocks.LARGE_AMETHYST_BUD) next = Blocks.AMETHYST_CLUSTER;
            boolean ours = b instanceof WeatheringCopper;
            clicks(b, first);
            if (next != null) ages.add("(" + first + ", " + Block.getId(next.getStateDefinition().getPossibleStates().get(0)) + ")");
            for (BlockState s : b.getStateDefinition().getPossibleStates()) {
                VoxelShape c = s.getCollisionShape(G, P);
                boolean shaped = s.canOcclude() && s.useShapeForLightOcclusion();
                int light = shaped ? sidesOf(s.getOcclusionShape(G, P)) : 0;
                if (shaped) lightShapes.putIfAbsent(light, s.getOcclusionShape(G, P));
                FluidState f = s.getFluidState();
                boolean water = f.is(Fluids.WATER) || f.is(Fluids.FLOWING_WATER);
                if (!c.isEmpty() && (c.min(Direction.Axis.X) < 0 || c.min(Direction.Axis.Y) < 0 || c.min(Direction.Axis.Z) < 0 || c.max(Direction.Axis.X) > 1 || c.max(Direction.Axis.Z) > 1)) wide.add(b.toString());
                boolean large = !c.isEmpty() && c.max(Direction.Axis.Y) > 1;

                boolean barred = b instanceof DoorBlock || signs.contains(b) || b == Blocks.LADDER || b == Blocks.SUGAR_CANE || b == Blocks.BUBBLE_COLUMN
                    || b == Blocks.NETHER_PORTAL || b == Blocks.END_PORTAL || b == Blocks.END_GATEWAY || b == Blocks.STRUCTURE_VOID || s.blocksMotion();
                boolean flow = !barred, source = !barred;
                if (b instanceof LiquidBlockContainer l) {
                    flow = l.canPlaceLiquid(null, G, P, s, Fluids.FLOWING_WATER);
                    source = l.canPlaceLiquid(null, G, P, s, Fluids.WATER);
                }
                boolean restless = switch (family) {
                    case "Turf", "Ice", "Nylium", "Budding", "Layers", "Toadstool" -> true;
                    case "Leaves", "Ore" -> s.isRandomlyTicking();
                    // Only the lower half of a door ages, and the upper one follows.
                    default -> next != null && ours && !(b instanceof DoorBlock && needs(s) == null);
                };
                List<String> flags = new ArrayList<>();
                if (s.isAir()) flags.add("AIR");
                if (s.liquid()) flags.add("LIQUID");
                if (s.canBeReplaced()) flags.add("REPLACEABLE");
                if (s.requiresCorrectToolForDrops()) flags.add("PICKY");
                if (s.hasBlockEntity()) flags.add("MORE");
                if (s.blocksMotion()) flags.add("BLOCKS");
                if (s.isSolid()) flags.add("SOLID");
                if (large) flags.add("TALL");
                if (b instanceof LeavesBlock || b == Blocks.BARRIER || b == Blocks.CARVED_PUMPKIN || b == Blocks.JACK_O_LANTERN || b == Blocks.MELON || b == Blocks.PUMPKIN || shulkers.contains(b)) flags.add("LOOSE");
                if (s.isAir() || fire.contains(b) || s.liquid() || s.canBeReplaced()) flags.add("FREE");
                if (flow) flags.add("HOLDS_FLOW");
                if (source) flags.add("HOLDS_SOURCE");
                if (b instanceof LiquidBlockContainer) flags.add("SOAKS");
                if (post.contains(b)) flags.add("POST");
                if (restless) flags.add("RESTLESS");
                if (logs.contains(b)) flags.add("LOG");
                if (wooden.contains(b)) flags.add("WOODEN");
                if (snow.contains(b)) flags.add("SNOW");
                Object[] needs = family.equals("Plain") || family.equals("Soaks") ? null : needs(s);
                if (b.defaultBlockState().isSignalSource()) flags.add("SIGNAL");
                if (s.is(net.minecraft.tags.BlockTags.CLIMBABLE)) flags.add("CLIMBS");
                if (s.is(net.minecraft.tags.BlockTags.FALL_DAMAGE_RESETTING)) flags.add("CATCHES");
                if (b instanceof BaseCoralPlantTypeBlock) flags.add("DEEP");
                if (b instanceof WeightedPressurePlateBlock || b instanceof PressurePlateBlock && ((net.minecraft.world.level.block.state.properties.BlockSetType) field(b, BasePressurePlateBlock.class, "type")).pressurePlateSensitivity() == net.minecraft.world.level.block.state.properties.BlockSetType.PressurePlateSensitivity.EVERYTHING) flags.add("FEELS_ALL");
                if (needs != null && (b instanceof BushBlock || b instanceof SnowLayerBlock || b instanceof CarpetBlock) || family.equals("Tall")) flags.add("FUSSY");
                if (b instanceof CandleBlock || b instanceof BaseRailBlock) flags.add("FLOATS");
                if (s.isPathfindable(net.minecraft.world.level.pathfinder.PathComputationType.LAND)) flags.add("PASSABLE");
                if (b.getClass() == AmethystBlock.class || s.is(net.minecraft.tags.BlockTags.CRYSTAL_SOUND_BLOCKS)) flags.add("CHIMES");
                if (s.is(net.minecraft.tags.BlockTags.CAULDRONS)) flags.add("CAULDRON");
                var monster = net.minecraft.world.entity.EntityType.ZOMBIE;
                if (s.isValidSpawn(G, P, monster)) flags.add("SPAWNS");
                if (net.minecraft.world.level.NaturalSpawner.isValidEmptySpawnBlock(G, P, s, s.getFluidState(), monster) && !(b instanceof BaseRailBlock) && !fire.contains(b) && !(b instanceof CampfireBlock && s.getValue(CampfireBlock.LIT))) flags.add("ROOMY");
                int held = needs == null ? 6 : ((Direction) needs[0]).ordinal();
                int by = needs == null ? 0 : needs[1] instanceof Integer n ? n : 12 + BEARS.indexOf((String) needs[1]);
                int covers = 0;
                for (int i = 0; i < 5; i++) if (!Shapes.joinIsNotEmpty(tests[i], c.getFaceShape(Direction.DOWN), BooleanOp.ONLY_FIRST)) covers |= 1 << i;
                int dry = !s.hasProperty(BlockStateProperties.WATERLOGGED) ? 0
                    : Block.getId(s.setValue(BlockStateProperties.WATERLOGGED, false)) - Block.getId(s.setValue(BlockStateProperties.WATERLOGGED, true));
                int age = b instanceof WeatheringCopper w ? w.getAge().ordinal() + 1 : 0;
                int feel = place(feels, "(" + b.getFriction() + ", " + b.getSpeedFactor() + ", " + b.getJumpFactor() + ")");
                String kind = "Kind { family: ." + family + ", grid: " + gridOf(c) + ", light: " + light + ", takes: " + s.getLightBlock(G, P) + ", glow: " + s.getLightEmission()
                    + ", water: " + (water ? 1 + Block.getId(f.createLegacyBlock()) - Block.getId(Blocks.WATER.defaultBlockState()) : 0) + ", feel: " + feel + ", bears: 0x" + Long.toHexString(bears(s)).toUpperCase() + ", held: " + held + ", needs: " + by + ", covers: " + covers + ", age: " + age + ", dry: " + dry + ", reads: " + reads(s) + ", tune: " + s.instrument().ordinal() + ", push: " + push(s) + ", blast: " + blast(s)
                    + ", hard: " + place(hards, Float.toString(s.getDestroySpeed(G, P))) + ", walk: " + walk(s) + ", flags: " + (flags.isEmpty() ? "0" : String.join(" | ", flags)) + " }";
                Integer at = kindAt.get(kind);
                if (at == null) {
                    at = kinds.size();
                    kindAt.put(kind, at);
                    kinds.add(kind);
                }
                kindOf.add(at);
                if (kindOf.size() != Block.getId(s) + 1) throw new IllegalStateException("states out of order");
            }
        }

        // Which faces cover a whole side together. Vanilla must agree, for every two shapes and each way.
        List<Set<Integer>> meet = new ArrayList<>();
        for (BitSet a : faces) {
            Set<Integer> with = new TreeSet<>();
            for (int k = 0; k < faces.size(); k++) {
                BitSet both = (BitSet) a.clone();
                both.or(faces.get(k));
                if (both.cardinality() == FINE * FINE) with.add(k);
            }
            meet.add(with);
        }
        for (Direction way : WAYS) {
            for (VoxelShape a : gridShapes) for (VoxelShape b : gridShapes)
                if (meet.get(faces.indexOf(face(a, way))).contains(faces.indexOf(face(b, way.getOpposite()))) != Shapes.mergedFaceOccludes(a, b, way)) throw new IllegalStateException(a.toAabbs() + " and " + b.toAabbs() + " " + way + face(a, way).cardinality() + "," + face(b, way.getOpposite()).cardinality());
            for (VoxelShape a : lightShapes.values()) for (VoxelShape b : lightShapes.values())
                if (meet.get(faces.indexOf(face(a, way))).contains(faces.indexOf(face(b, way.getOpposite()))) != Shapes.faceShapeOccludes(Shapes.getFaceShape(a, way), Shapes.getFaceShape(b, way.getOpposite()))) throw new IllegalStateException(a.toAabbs() + " and " + b.toAabbs() + " " + way + face(a, way).cardinality() + "," + face(b, way.getOpposite()).cardinality());
        }

        // Faces that meet the same others are as good as the same, and so are shapes with the same faces.
        List<Set<Integer>> unlike = new ArrayList<>(new LinkedHashSet<>(meet));
        if (unlike.size() > 64) throw new IllegalStateException("too many faces: " + unlike.size());
        List<String> six = new ArrayList<>();
        // What people aim at, which is often more than what stops them. Some of it isn't quite in the middle, depending on where it is.
        aimed = true;
        List<Integer> outlines = new ArrayList<>();
        List<int[]> insides = new ArrayList<>();
        var offset = net.minecraft.world.level.block.state.BlockBehaviour.BlockStateBase.class.getDeclaredField("offsetFunction");
        var far = net.minecraft.world.level.block.state.BlockBehaviour.class.getDeclaredMethod("getMaxHorizontalOffset");
        offset.setAccessible(true);
        far.setAccessible(true);
        BlockPos there = new BlockPos(3, 0, 5);
        for (Block b : BuiltInRegistries.BLOCK) for (BlockState s : b.getStateDefinition().getPossibleStates()) {
            int id = Block.getId(s);
            VoxelShape moved = s.getShape(G, there);
            var off = s.getOffset(G, there);
            offset.set(s, null);
            VoxelShape o = s.getShape(G, there);
            int leans = 0;
            if (!o.isEmpty() && !o.bounds().equals(moved.bounds())) {
                if (!o.move(off.x, off.y, off.z).bounds().equals(moved.bounds()) || off.y != 0) throw new IllegalStateException("leans some other way: " + s);
                leans = (float) far.invoke(b) == 0.25F ? 1 : 2;
                if (leans == 2 && (float) far.invoke(b) != 0.125F) throw new IllegalStateException("leans further: " + s);
            }
            int grid = gridOf(o);
            if (grid >= 1 << 14 || outlines.size() != id) throw new IllegalStateException("too many shapes, or out of order");
            outlines.add(leans << 14 | grid);
            VoxelShape in = s.getInteractionShape(G, P);
            if (!in.isEmpty()) extend(insides, id, gridOf(in));
        }

        List<Integer> sideAt = new ArrayList<>();
        for (String s : sides) sideAt.add(place(six, Arrays.stream(s.substring(1, s.length() - 1).split(", ")).map(n -> "" + unlike.indexOf(meet.get(Integer.parseInt(n)))).toList().toString()));
        var number = java.util.regex.Pattern.compile("(light|sides): (\\d+)");
        kinds.replaceAll(k -> number.matcher(k).replaceAll(m -> m.group(1) + ": " + sideAt.get(Integer.parseInt(m.group(2)))));
        grids.replaceAll(k -> number.matcher(k).replaceAll(m -> m.group(1) + ": " + sideAt.get(Integer.parseInt(m.group(2)))));

        System.out.println("/// How many states there are.\npub const STATES: u16 = " + kindOf.size() + "\n");
        list("/// Which of `KINDS` each state is.", "KIND", "u16", kindOf, 24);
        kinds.add("Kind { family: .Plain, grid: 0, light: 0, takes: 15, glow: 0, water: 0, feel: 0, bears: 0xFFFFFFFFFFFFFFC0, held: 6, needs: 0, covers: 0, age: 0, dry: 0, reads: 0, tune: 0, push: 2, blast: 0, hard: 0, walk: 0, flags: 0 }, // A chunk that isn't loaded");
        list("/// Everything we know about states, each combination once.", "KINDS", "Kind", kinds, 1);
        System.out.println("priv const GRIDS: [Grid; " + grids.size() + "] = [");
        grids.forEach(System.out::println);
        System.out.println("]\n");
        list("/// Where the cells of grids begin and end, along one axis.", "POINTS", "f64", points, 12);
        list("/// Which cells of grids are full, one bit each, by x, then y, then z.", "CELLS", "u64", cells.stream().map(n -> "0x" + Long.toHexString(n).toUpperCase()).toList(), 6);
        list("/// The faces of a shape, places in `MEET`: below, above, north, south, west and east.", "SIDES", "[u8; 6]", six, 8);
        list("/// For each face, a bit for every other that covers a whole side of a block together with it.", "MEET", "u64", unlike.stream().map(m -> {
            long n = 0;
            for (int k : m) n |= 1L << unlike.indexOf(meet.get(k));
            return "0x" + Long.toHexString(n).toUpperCase();
        }).toList(), 6);
        list("/// How slippery some blocks are, how fast one walks on them, and how high one jumps from them.", "FEELS", "(f32, f32, f32)", feels, 1);
        list("/// How much explosions lose on the way through a block. Only air takes nothing.", "BLASTS", "f32", blasts, 12);
        list("/// How long blocks take to break, by hand or otherwise. -1 if nobody can.", "HARDNESS", "f32", hards, 12);
        list("/// The first state of every block.", "STARTS", "u16", starts, 24);
        list("/// Copper that ages, coral that dies and amethyst that grows, and what each turns into, by their first states.", "AGES", "(u16, u16)", ages, 6);
        list("/// What opens or can be pressed, by first states: the sounds of that and of the opposite, and how many ticks a button or a pressure plate stays pressed. 0 if hands can't open it.", "CLICKS", "(u16, i32, i32, u8)", clicks, 6);
        List<String> lands = new ArrayList<>(), landsAt = new ArrayList<>(), teaches = new ArrayList<>();
        for (Block b : BuiltInRegistries.BLOCK) {
            SoundType sound = b.defaultBlockState().getSoundType();
            landsAt.add("" + place(lands, "(" + BuiltInRegistries.SOUND_EVENT.getId(sound.getFallSound()) + ", " + sound.getVolume() + ", " + sound.getPitch() + ")"));
            String range = b instanceof DropExperienceBlock ? field(b, DropExperienceBlock.class, "xpRange").toString()
                : b instanceof RedStoneOreBlock ? "[1-5]" : b == Blocks.SPAWNER ? "[15-43]" : b instanceof SculkCatalystBlock || b instanceof SculkSensorBlock || b instanceof SculkShriekerBlock ? "5" : "0";
            var ends = java.util.regex.Pattern.compile("(\\d+)(?:-(\\d+))?").matcher(range);
            if (!ends.find()) throw new IllegalStateException(range);
            if (!range.equals("0")) teaches.add("(" + Block.getId(b.getStateDefinition().any()) + ", " + ends.group(1) + ", " + (ends.group(2) == null ? ends.group(1) : ends.group(2)) + ")");
        }
        list("/// For each block, how it sounds when someone falls on it, a place in `LANDINGS`.", "LANDS", "u8", landsAt, 24);
        list("/// The sounds of that, how loud they are and how high.", "LANDINGS", "(i32, f32, f32)", lands, 6);
        list("/// What people aim at in each state: a place in `GRIDS`. 16384 more if it leans to some side by up to a quarter of a block, and 32768 for half that.", "OUTLINES", "u16", outlines, 24);
        list("/// What is hollow, from one state to another: which face is clicked inside it is decided by this shape.", "INSIDES", "(u16, u16, u16)", rows(insides), 6);
        list("/// What gives experience when it breaks, by first states, and how much at least and at most.", "TEACHES", "(u16, i32, i32)", teaches, 6);
        System.err.println(kinds.size() + " kinds, " + grids.size() + " grids, " + unlike.size() + " faces, " + six.size() + " sides, " + cells.size() + " words of cells, " + points.size() + " points");
        System.err.println("reach out of their block other than upward: " + wide);
    }
}
