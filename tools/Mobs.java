import com.mojang.authlib.GameProfile;
import io.netty.channel.embedded.EmbeddedChannel;
import java.io.*;
import java.lang.reflect.Field;
import java.util.*;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.Connection;
import net.minecraft.network.protocol.PacketFlow;
import net.minecraft.network.protocol.game.*;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.*;
import net.minecraft.server.network.*;
import net.minecraft.util.RandomSource;
import net.minecraft.world.*;
import net.minecraft.world.entity.*;
import net.minecraft.world.entity.ai.goal.WrappedGoal;
import net.minecraft.world.entity.animal.Animal;
import net.minecraft.world.entity.monster.Zombie;
import net.minecraft.world.item.*;
import net.minecraft.world.level.*;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.levelgen.LegacyRandomSource;
import net.minecraft.world.phys.Vec3;

/**
 * Plays scenes with mobs in vanilla's own code, in a server of its own that nobody can join, and prints where each of them is after every tick, to
 * the last bit. Every mob gets its random numbers from a seed that the scene gives, so that ours can be asked for exactly the same.
 * tools/mobs.py starts it, and says what scenes look like.
 */
public class Mobs {
    static final PrintStream out = new PrintStream(new BufferedOutputStream(new FileOutputStream(FileDescriptor.out), 1 << 16));
    static MinecraftServer server;
    static ServerLevel level;
    static final Map<Integer, LivingEntity> all = new LinkedHashMap<>();
    static final Map<Integer, EmbeddedChannel> wires = new HashMap<>();
    static final List<BlockPos> changed = new ArrayList<>();
    static boolean talks, changes;
    static int ticks, births, guests;

    static Object get(Object of, Class<?> in, String name) throws Exception {
        Field f = in.getDeclaredField(name);
        f.setAccessible(true);
        return f.get(of);
    }

    /** The server that runs in the thread of that name. */
    static MinecraftServer find() throws Exception {
        for (Thread t : Thread.getAllStackTraces().keySet()) {
            if (!t.getName().equals("Server thread")) continue;
            Object task = get(get(t, Thread.class, "holder"), Class.forName("java.lang.Thread$FieldHolder"), "task");
            if (task == null) continue;
            for (Field f : task.getClass().getDeclaredFields()) {
                f.setAccessible(true);
                if (f.get(task) instanceof java.util.concurrent.atomic.AtomicReference<?> r && r.get() instanceof MinecraftServer s) return s;
            }
        }
        return null;
    }

    static void on(ThrowingRunnable r) { server.submit(() -> { try { r.run(); } catch (Exception e) { e.printStackTrace(); out.flush(); Runtime.getRuntime().halt(1); } }).join(); }
    interface ThrowingRunnable { void run() throws Exception; }

    static ItemStack item(String name) { return name.equals("none") ? ItemStack.EMPTY : new ItemStack(BuiltInRegistries.ITEM.get(ResourceLocation.parse(name))); }
    static double d(String s) { return Double.parseDouble(s); }
    static int i(String s) { return Integer.parseInt(s); }
    static String hex(double v) { return Long.toHexString(Double.doubleToRawLongBits(v)); }
    static String hex(float v) { return Integer.toHexString(Float.floatToRawIntBits(v)); }

    static void player(String[] w) {
        GameProfile p = new GameProfile(net.minecraft.core.UUIDUtil.createOfflinePlayerUUID("P" + guests), "P" + guests++);
        CommonListenerCookie cookie = CommonListenerCookie.createInitial(p, false);
        ServerPlayer sp = new ServerPlayer(server, level, p, cookie.clientInformation());
        sp.setId(i(w[1]));
        Connection c = new Connection(PacketFlow.SERVERBOUND);
        EmbeddedChannel ch = new EmbeddedChannel(c);
        server.getPlayerList().placeNewPlayer(c, sp, cookie);
        sp.setGameMode(GameType.byId(i(w[7])));
        sp.moveTo(d(w[2]), d(w[3]), d(w[4]), Float.parseFloat(w[5]), Float.parseFloat(w[6]));
        sp.setYHeadRot(sp.getYRot());
        sp.setOnGround(true);
        try {
            Field f = ServerGamePacketListenerImpl.class.getDeclaredField("awaitingPositionFromClient");
            f.setAccessible(true);
            f.set(sp.connection, null);
            Field safe = ServerPlayer.class.getDeclaredField("spawnInvulnerableTime");
            safe.setAccessible(true);
            safe.set(sp, 0);
        } catch (Exception e) { throw new RuntimeException(e); }
        sp.connection.resetPosition();
        all.put(sp.getId(), sp);
        wires.put(sp.getId(), ch);
        ch.outboundMessages().clear();
    }

    static void mob(String[] w) {
        Mob m = (Mob) BuiltInRegistries.ENTITY_TYPE.get(ResourceLocation.parse(w[2])).create(level);
        m.setId(i(w[1]));
        m.moveTo(d(w[3]), d(w[4]), d(w[5]), Float.parseFloat(w[6]), 0.0F);
        m.setYHeadRot(m.getYRot());
        m.setYBodyRot(m.getYRot());
        m.getRandom().setSeed(Long.parseLong(w[7]));
        int age = i(w[8]);
        if (m instanceof AgeableMob a) a.setAge(age); else if (age < 0 && m instanceof Zombie z) z.setBaby(true);
        // Made the way it is when it appears by itself, with chances from the same seed.
        if (w.length > 9 && !w[9].equals("-")) {
            level.random.setSeed(Long.parseLong(w[9]));
            m.finalizeSpawn(level, level.getCurrentDifficultyAt(m.blockPosition()), MobSpawnType.NATURAL, null);
        }
        level.addFreshEntity(m);
        all.put(m.getId(), m);
    }

    static void state(int id, LivingEntity e) throws Exception {
        StringBuilder s = new StringBuilder();
        Vec3 v = e.getDeltaMovement();
        s.append(ticks).append(' ').append(id).append(' ').append(e instanceof ServerPlayer ? "p" : "m");
        if (e.isRemoved()) { out.println(s + " gone"); return; }
        if (e instanceof ServerPlayer p) {
            s.append(" hp=").append(hex(e.getHealth()));
        } else {
            s.append(" at=").append(hex(e.getX())).append(',').append(hex(e.getY())).append(',').append(hex(e.getZ()));
            s.append(" v=").append(hex(v.x)).append(',').append(hex(v.y)).append(',').append(hex(v.z));
            s.append(" turn=").append(hex(e.getYRot())).append(',').append(hex(e.yHeadRot)).append(',').append(hex(e.yBodyRot)).append(',').append(hex(e.getXRot()));
            s.append(" ground=").append(e.onGround() ? 1 : 0);
            s.append(" hp=").append(hex(e.getHealth()));
            s.append(" fire=").append(Math.max(e.getRemainingFireTicks(), 0));
            s.append(" age=").append(e instanceof AgeableMob a ? a.getAge() : e.isBaby() ? -1 : 0);
            s.append(" love=").append(e instanceof Animal a ? a.getInLoveTime() : 0);
            s.append(" foe=").append(((Mob) e).getTarget() == null ? 0 : ((Mob) e).getTarget().getId());
            s.append(" seed=").append(Long.toHexString(((AtomicLong) get(e.getRandom(), LegacyRandomSource.class, "seed")).get()));
            if (talks) {
                s.append(" goals=");
                for (String list : new String[] {"targetSelector", "goalSelector"})
                    for (WrappedGoal g : ((net.minecraft.world.entity.ai.goal.GoalSelector) get(e, Mob.class, list)).getAvailableGoals()) if (g.isRunning()) s.append(g.getGoal().getClass().getSimpleName()).append(',');
                var path = ((Mob) e).getNavigation().getPath();
                s.append(" path=");
                if (path != null) { s.append(path.getNextNodeIndex()).append('/'); for (int n = 0; n < path.getNodeCount(); n++) s.append(path.getNode(n).x).append(':').append(path.getNode(n).y).append(':').append(path.getNode(n).z).append(';'); }
            }
        }
        out.println(s);
    }

    /** Numbers and seeds of those who are born come from nowhere, so they get ones that ours can have too. */
    static void born(Mob m) throws Exception {
        Object lookup = get(get(level, ServerLevel.class, "entityManager"), net.minecraft.world.level.entity.PersistentEntitySectionManager.class, "visibleEntityStorage");
        var all = (net.minecraft.world.level.entity.EntityLookup<Entity>) lookup;
        var ticking = (net.minecraft.world.level.entity.EntityTickList) get(level, ServerLevel.class, "entityTickList");
        level.getChunkSource().removeEntity(m);
        all.remove(m);
        ticking.remove(m);
        m.setId(2000 + ++births);
        all.add(m);
        ticking.add(m);
        level.getChunkSource().addEntity(m);
        m.getRandom().setSeed(m.getId());
        m.setYHeadRot(0.0F);
        Mobs.all.put(m.getId(), m);
    }

    static void tick() throws Exception {
        level.tick(() -> false);
        for (LivingEntity e : List.copyOf(all.values())) if (e instanceof ServerPlayer p) p.connection.tick();
        ticks++;
        // Mobs that were born or called for.
        List<Mob> young = new ArrayList<>();
        for (Entity e : level.getAllEntities()) if (e instanceof Mob m && !all.containsValue(m)) young.add(m);
        for (Mob m : young) born(m);
        for (var e : all.entrySet()) state(e.getKey(), e.getValue());
        all.values().removeIf(e -> e.isRemoved() && !(e instanceof ServerPlayer));
        for (var w : wires.values()) w.outboundMessages().clear();
    }

    static void act(String[] w) throws Exception {
        ServerPlayer p = w.length > 1 && !List.of("tnt", "look").contains(w[0]) && all.get(i(w[1])) instanceof ServerPlayer s ? s : null;
        // Someone who is gone by now has nothing done to them.
        if (!List.of("player", "mob", "set", "power", "tnt", "look", "run").contains(w[0]) && (all.get(i(w[1])) == null || all.get(i(w[1])).isRemoved())) return;
        switch (w[0]) {
            case "player" -> player(w);
            case "mob" -> mob(w);
            case "love" -> ((Animal) all.get(i(w[1]))).setInLoveTime(i(w[2]));
            case "fire" -> all.get(i(w[1])).igniteForTicks(i(w[2]));
            case "push" -> all.get(i(w[1])).setDeltaMovement(d(w[2]), d(w[3]), d(w[4]));
            case "hold" -> p.setItemInHand(InteractionHand.MAIN_HAND, item(w[2]));
            case "wear" -> p.setItemSlot(EquipmentSlot.byName(w[2]), item(w[3]));
            case "move" -> p.connection.handleMovePlayer(new ServerboundMovePlayerPacket.PosRot(d(w[2]), d(w[3]), d(w[4]), Float.parseFloat(w[5]), Float.parseFloat(w[6]), w[7].equals("1")));
            case "attack" -> { if (all.get(i(w[2])) != null) p.connection.handleInteract(ServerboundInteractPacket.createAttackPacket(all.get(i(w[2])), false)); }
            case "use" -> { if (all.get(i(w[2])) != null) p.connection.handleInteract(ServerboundInteractPacket.createInteractionPacket(all.get(i(w[2])), false, InteractionHand.MAIN_HAND)); }
            case "set" -> put(i(w[1]), i(w[2]), i(w[3]), i(w[4]));
            case "power" -> {
                BlockPos b = new BlockPos(i(w[1]), i(w[2]), i(w[3]));
                level.setBlock(b, Block.stateById(i(w[4])), 3);
                changed.add(b);
            }
            case "tnt" -> {
                net.minecraft.world.entity.item.PrimedTnt t = new net.minecraft.world.entity.item.PrimedTnt(level, d(w[1]), d(w[2]), d(w[3]), null);
                t.setDeltaMovement(Vec3.ZERO);
                t.setFuse(i(w[4]));
                level.addFreshEntity(t);
            }
            case "look" -> {
                for (BlockPos b : BlockPos.betweenClosed(i(w[1]) - 2, i(w[2]) - 1, i(w[3]) - 2, i(w[1]) + 2, i(w[2]) + 2, i(w[3]) + 2)) {
                    var shape = level.getBlockState(b).getCollisionShape(level, b);
                    out.println("# " + b.getX() + " " + b.getY() + " " + b.getZ() + " " + Block.getId(level.getBlockState(b)) + " " + level.getPathTypeCache().getOrCompute(level, b).ordinal() + " " + (shape.isEmpty() ? -1.0 : shape.max(net.minecraft.core.Direction.Axis.Y)) + " light " + level.getMaxLocalRawBrightness(b));
                }
            }
            case "run" -> {
                for (int n = 0; n < i(w[1]); n++) {
                    // A server's light thread has time to catch up between ticks.
                    if (changes) for (int x = -1; x <= 0; x++) for (int z = -1; z <= 0; z++) {
                        var engine = level.getChunkSource().getLightEngine();
                        var done = engine.waitForPendingTasks(x, z);
                        while (!done.isDone()) { engine.tryScheduleUpdate(); Thread.onSpinWait(); }
                    }
                    tick();
                }
            }
            default -> throw new IllegalArgumentException(w[0]);
        }
    }

    static void sweep() {
        List<Entity> rest = new ArrayList<>();
        for (Entity e : level.getAllEntities()) rest.add(e);
        for (Entity e : rest) e.discard();
    }

    static void clear() {
        for (LivingEntity e : all.values()) if (e instanceof ServerPlayer p) server.getPlayerList().remove(p); else e.discard();
        all.clear();
        wires.clear();
        // What mobs remember of blocks that pistons moved.
        try { Arrays.fill((Object[]) get(level.getPathTypeCache(), net.minecraft.world.level.pathfinder.PathTypeCache.class, "pathTypes"), null); } catch (Exception e) { throw new RuntimeException(e); }
        sweep();
        for (BlockPos b : changed) level.setBlock(b, net.minecraft.world.level.block.Blocks.AIR.defaultBlockState(), 2 | 16);
        changed.clear();
    }

    public static void main(String[] args) throws Exception {
        PrintStream log = new PrintStream(new FileOutputStream("log.txt"));
        System.setOut(log);
        talks = args.length > 1;
        net.minecraft.server.Main.main(new String[] {"--nogui"});
        for (int n = 0; server == null || !server.isReady(); n++) {
            Thread.sleep(50);
            server = find();
            if (n > 1200) { System.err.println("No server within a minute: see log.txt"); Runtime.getRuntime().halt(1); }
        }
        BufferedReader in = new BufferedReader(new FileReader(args[0]));
        on(() -> {
            level = server.overworld();
            // What drops or is born must not get a number that a scene gives to someone.
            ((java.util.concurrent.atomic.AtomicInteger) get(null, Entity.class, "ENTITY_COUNTER")).set(1000000);
            for (int x = -3; x <= 3; x++) for (int z = -3; z <= 3; z++) level.setChunkForced(x, z, true);
            GameRules r = level.getGameRules();
            r.getRule(GameRules.RULE_DOMOBSPAWNING).set(false, server);
            r.getRule(GameRules.RULE_DAYLIGHT).set(false, server);
            r.getRule(GameRules.RULE_WEATHER_CYCLE).set(false, server);
            r.getRule(GameRules.RULE_RANDOMTICKING).set(0, server);
        });
        List<String[]> before = new ArrayList<>(), then = new ArrayList<>();
        boolean acting = false;
        for (String line; (line = in.readLine()) != null; ) {
            String[] w = line.trim().split(" +");
            switch (w[0]) {
                case "scene" -> { before.clear(); then.clear(); acting = false; out.println(line); }
                case "time", "difficulty", "block", "fill", "rule" -> before.add(w);
                case "end" -> {
                    on(() -> {
                        clear();
                        for (String[] b : before) switch (b[0]) {
                            case "time" -> level.setDayTime(Long.parseLong(b[1]));
                            case "difficulty" -> server.setDifficulty(Difficulty.byId(i(b[1])), true);
                            case "rule" -> server.getCommands().performPrefixedCommand(server.createCommandSourceStack(), "gamerule " + b[1] + " " + b[2]);
                            case "block" -> put(i(b[1]), i(b[2]), i(b[3]), i(b[4]));
                            case "fill" -> { for (int x = i(b[1]); x <= i(b[4]); x++) for (int y = i(b[2]); y <= i(b[5]); y++) for (int z = i(b[3]); z <= i(b[6]); z++) put(x, y, z, i(b[7])); }
                        }
                    });
                    // Light is worked out in another thread.
                    Thread.sleep(100);
                    for (int x = -2; x <= 2; x++) for (int z = -2; z <= 2; z++) level.getChunkSource().getLightEngine().waitForPendingTasks(x, z).join();
                    on(() -> {
                        ticks = births = 0;
                        changes = then.stream().anyMatch(a -> a[0].equals("set") || a[0].equals("power"));
                        while (!level.isPositionEntityTicking(new BlockPos(0, 200, 0))) level.tick(() -> true);
                        sweep(); // A cow may have come by itself before we said that none should, and only be there now.
                        for (String[] a : then) act(a);
                        out.println("end");
                        out.flush();
                    });
                }
                default -> then.add(w);
            }
        }
        out.flush();
        Runtime.getRuntime().halt(0);
    }

    static void put(int x, int y, int z, int state) {
        BlockPos b = new BlockPos(x, y, z);
        level.setBlock(b, Block.stateById(state), 2 | 16);
        changed.add(b);
    }
}
