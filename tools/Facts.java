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
        grids.add("    Grid { x: " + points(at[0]) + ", y: " + points(at[1]) + ", z: " + points(at[2]) + ", nx: " + nx + ", ny: " + ny + ", nz: " + nz + ", cells: " + from + ", sides: " + sidesOf(s) + " }, // " + grids.size());
        gridShapes.add(s);
        keys.put(key, grids.size() - 1);
        return grids.size() - 1;
    }

    static final Map<String, Integer> keys = new HashMap<>();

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
        if (b instanceof CarpetBlock) return "Carpet";
        if (b instanceof LeavesBlock) return "Leaves";
        if (b instanceof HugeMushroomBlock) return "Mushroom";
        if (b instanceof IceBlock && b.getClass() == IceBlock.class) return "Ice";
        if (b == Blocks.SOUL_SAND || b == Blocks.MAGMA_BLOCK) return "Vent";
        if (b == Blocks.SLIME_BLOCK) return "Slime";
        if (b == Blocks.HONEY_BLOCK) return "Honey";
        if (b instanceof SimpleWaterloggedBlock) return "Soaks";
        return "Plain";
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
            boolean ours = !(b instanceof DoorBlock || b instanceof TrapDoorBlock || b instanceof CopperBulbBlock);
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
                    case "Turf", "Ice" -> true;
                    case "Leaves" -> s.isRandomlyTicking();
                    default -> next != null && ours;
                };
                List<String> flags = new ArrayList<>();
                if (s.isAir()) flags.add("AIR");
                if (s.liquid()) flags.add("LIQUID");
                if (s.canBeReplaced()) flags.add("REPLACEABLE");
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
                long bits = 0;
                for (Direction way : WAYS) if (s.isFaceSturdy(G, P, way)) bits |= 1 << way.ordinal();
                int covers = 0;
                for (int i = 0; i < 5; i++) if (!Shapes.joinIsNotEmpty(tests[i], c.getFaceShape(Direction.DOWN), BooleanOp.ONLY_FIRST)) covers |= 1 << i;
                int dry = !s.hasProperty(BlockStateProperties.WATERLOGGED) ? 0
                    : Block.getId(s.setValue(BlockStateProperties.WATERLOGGED, false)) - Block.getId(s.setValue(BlockStateProperties.WATERLOGGED, true));
                int age = b instanceof WeatheringCopper w ? w.getAge().ordinal() + 1 : 0;
                int feel = place(feels, "(" + b.getFriction() + ", " + b.getSpeedFactor() + ", " + b.getJumpFactor() + ")");
                String kind = "Kind { family: ." + family + ", grid: " + gridOf(c) + ", light: " + light + ", takes: " + s.getLightBlock(G, P) + ", glow: " + s.getLightEmission()
                    + ", water: " + (water ? 1 + Block.getId(f.createLegacyBlock()) - Block.getId(Blocks.WATER.defaultBlockState()) : 0) + ", feel: " + feel + ", sturdy: " + bits + ", covers: " + covers + ", age: " + age + ", dry: " + dry
                    + ", flags: " + (flags.isEmpty() ? "0" : String.join(" | ", flags)) + " }";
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
        List<Integer> sideAt = new ArrayList<>();
        for (String s : sides) sideAt.add(place(six, Arrays.stream(s.substring(1, s.length() - 1).split(", ")).map(n -> "" + unlike.indexOf(meet.get(Integer.parseInt(n)))).toList().toString()));
        var number = java.util.regex.Pattern.compile("(light|sides): (\\d+)");
        kinds.replaceAll(k -> number.matcher(k).replaceAll(m -> m.group(1) + ": " + sideAt.get(Integer.parseInt(m.group(2)))));
        grids.replaceAll(k -> number.matcher(k).replaceAll(m -> m.group(1) + ": " + sideAt.get(Integer.parseInt(m.group(2)))));

        System.out.println("pub const STATES: u16 = " + kindOf.size() + "\n");
        list("/// Which of `KINDS` each state is.", "KIND", "u16", kindOf, 24);
        kinds.add("Kind { family: .Plain, grid: 0, light: 0, takes: 15, glow: 0, water: 0, feel: 0, sturdy: 0, covers: 0, age: 0, dry: 0, flags: 0 }, // A chunk that isn't loaded");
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
        list("/// The first state of every block.", "STARTS", "u16", starts, 24);
        list("/// Kinds of copper that age, and what each turns into, by their first states.", "AGES", "(u16, u16)", ages, 6);
        System.err.println(kinds.size() + " kinds, " + grids.size() + " grids, " + unlike.size() + " faces, " + six.size() + " sides, " + cells.size() + " words of cells, " + points.size() + " points");
        System.err.println("reach out of their block other than upward: " + wide);
    }
}
