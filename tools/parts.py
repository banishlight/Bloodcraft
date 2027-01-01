#!/usr/bin/env python3
"""Prints the table in src/parts_tests.blood: items with every kind of data, as a real vanilla 1.21 server sends and saves them.

usage: python3 tools/parts.py VANILLA_PORT RCON_PORT RCON_PASSWORD VANILLA_WORLD
"""
import gzip, os, sys, time, uuid

from compare import Client, Rcon, pump
from ping import offline_id

ITEMS = r"""
stone[custom_data={a:1b,b:"x",c:[I;1,2],d:{e:[1.5d,2.5d]}}] 3
stone[max_stack_size=17] 17
stick[max_stack_size=1,max_damage=20,damage=3]
diamond_sword[damage=0]
diamond_sword[damage=5,unbreakable={show_in_tooltip:false}]
diamond_sword[unbreakable={}]
stone[custom_name='"Plain"',item_name='{"text":"Red","color":"red","bold":true,"italic":false}']
stone[custom_name='{"text":"A","extra":[{"text":"B","color":"#12ab9F"},"C",{"translate":"block.minecraft.stone","with":["x",{"text":"y","underlined":true}],"fallback":"f"}]}']
stone[custom_name='{"text":"click","clickEvent":{"action":"run_command","value":"/help"},"hoverEvent":{"action":"show_text","contents":{"text":"tip","obfuscated":true}},"insertion":"ins","font":"minecraft:alt"}']
stone[custom_name='"😀 café 中"']
stone[custom_name='["a",{"keybind":"key.jump"}]']
stone[lore=['"one"','{"text":"two","color":"gold"}','""']]
stone[rarity=epic]
stone[rarity=common]
diamond_pickaxe[enchantments={levels:{efficiency:5,unbreaking:3,mending:1}}]
diamond_pickaxe[enchantments={levels:{"minecraft:fortune":3},show_in_tooltip:false}]
enchanted_book[stored_enchantments={levels:{sharpness:5,wind_burst:255}}]
stone[can_place_on={predicates:[{blocks:stone},{blocks:"#minecraft:logs"},{blocks:["dirt","sand"],state:{a:"b",c:{min:"1",max:"5"},d:{min:"2"}}}],show_in_tooltip:false}]
stick[can_break={predicates:[{blocks:"#minecraft:climbable",nbt:{Lock:"x"}}]}]
stick[attribute_modifiers={modifiers:[{type:"generic.armor",id:"a:b",amount:3.5,operation:add_value,slot:head},{type:"generic.scale",id:"minecraft:c/d",amount:-0.1,operation:add_multiplied_total}],show_in_tooltip:false}]
stone[custom_model_data=77]
stone[custom_model_data=-5]
stone[hide_additional_tooltip={},hide_tooltip={}]
stone[repair_cost=31]
stone[enchantment_glint_override=true]
enchanted_golden_apple[enchantment_glint_override=false]
arrow[intangible_projectile={}]
stick[food={nutrition:4,saturation:2.5}]
stick[food={nutrition:1,saturation:0.5,can_always_eat:true,eat_seconds:0.5,using_converts_to:{id:bowl},effects:[{effect:{id:speed,duration:100,amplifier:2},probability:0.25},{effect:{id:poison,duration:-1,show_particles:false}}]}]
stick[fire_resistant={}]
stick[tool={rules:[{blocks:"#minecraft:mineable/pickaxe",speed:8.0,correct_for_drops:true},{blocks:[stone,dirt],speed:2.5},{blocks:glass}],default_mining_speed:2.0,damage_per_block:3}]
leather_boots[dyed_color={rgb:16711680}]
leather_boots[dyed_color={rgb:-1,show_in_tooltip:false}]
filled_map[map_color=255,map_id=12]
filled_map[map_decorations={x:{type:"minecraft:red_x",x:1.5d,z:-2.0d,rotation:180.0f}}]
crossbow[charged_projectiles=[{id:arrow,count:1},{id:spectral_arrow}]]
bundle[bundle_contents=[{id:stone,count:10},{id:diamond_sword,components:{damage:4}}]]
potion[potion_contents={potion:strong_healing}]
splash_potion[potion_contents={potion:water,custom_color:123456,custom_effects:[{id:night_vision,duration:200,ambient:true,hidden_effect:{amplifier:1,duration:900}}]}]
tipped_arrow[potion_contents={custom_effects:[{id:infested}]}] 9
suspicious_stew[suspicious_stew_effects=[{id:blindness},{id:saturation,duration:7}]]
writable_book[writable_book_content={pages:[{raw:"first"},{raw:"second",filtered:"s"}]}]
written_book[written_book_content={title:"Title",author:"Me",generation:2,pages:['"p1"','{"text":"p2","color":"blue"}'],resolved:true}]
iron_chestplate[trim={material:redstone,pattern:silence}]
iron_chestplate[trim={material:amethyst,pattern:bolt,show_in_tooltip:false}]
debug_stick[debug_stick_state={"minecraft:oak_fence":"east"}]
armor_stand[entity_data={id:"minecraft:armor_stand",Small:1b}]
axolotl_bucket[bucket_entity_data={Variant:3,Age:0}]
oak_sign[block_entity_data={id:"minecraft:sign",front_text:{has_glowing_text:1b,messages:['"a"','"b"','""','""']}}]
goat_horn[instrument="minecraft:dream_goat_horn"]
ominous_bottle[ominous_bottle_amplifier=4]
stone[jukebox_playable={song:"minecraft:pigstep",show_in_tooltip:false}]
music_disc_cat[jukebox_playable={song:"minecraft:cat"}]
knowledge_book[recipes=["minecraft:stick","minecraft:torch"]]
compass[lodestone_tracker={target:{dimension:"minecraft:the_nether",pos:[I;-5,70,12]},tracked:false}]
compass[lodestone_tracker={}]
firework_star[firework_explosion={shape:creeper,colors:[I;255,65280],fade_colors:[I;1],has_trail:true,has_twinkle:true}]
firework_star[firework_explosion={shape:small_ball}]
firework_rocket[fireworks={flight_duration:3,explosions:[{shape:star,colors:[I;3]},{shape:burst}]}]
player_head[profile={name:"Someone",id:[I;1,2,3,4]}]
player_head[profile={id:[I;1,-2,3,-4],properties:[{name:"textures",value:"dGVzdA==",signature:"sig"},{name:"other",value:"v"}]}]
player_head[note_block_sound="minecraft:ui.button.click"]
white_banner[banner_patterns=[{pattern:creeper,color:lime},{pattern:"minecraft:triangle_top",color:black}]]
shield[base_color=light_gray]
decorated_pot[pot_decorations=[brick,angler_pottery_sherd,brick,skull_pottery_sherd]]
shulker_box[container=[{slot:0,item:{id:stone,count:64}},{slot:5,item:{id:diamond_axe,components:{damage:9,enchantments:{levels:{sharpness:1}}}}},{slot:26,item:{id:shulker_box}}]]
oak_slab[block_state={type:"top",waterlogged:"true"}]
bee_nest[bees=[{entity_data:{id:"minecraft:bee"},ticks_in_hive:5,min_ticks_in_hive:600},{ticks_in_hive:0,min_ticks_in_hive:1}]]
chest[lock="key"]
chest[container_loot={loot_table:"minecraft:chests/igloo_chest",seed:42L}]
diamond_sword[!damage,!max_damage]
cooked_beef[!food,!tool]
stone[!lore,!rarity,custom_name='"x"',damage=3]
""".strip().split("\n")

port, rcon, world = int(sys.argv[1]), Rcon(int(sys.argv[2]), sys.argv[3]), sys.argv[4]
rows = []
for first in range(0, len(ITEMS), 30):
    some, name = ITEMS[first:first + 30], f"Parts{first}"
    c, sent = Client(port, name), {}
    take = c.take

    def listen(data):
        import io, zlib
        from compare import Fields
        if c.phase == "play":
            p = Fields(data)
            size = p.varint()
            p = Fields(zlib.decompress(data[p.at:]) if size else data[p.at:])
            if p.varint() == 0x15:
                p.recv(1)
                p.varint()
                slot = int.from_bytes(p.recv(2), "big")
                sent[slot] = p.data[p.at:]
        take(data)

    c.take = listen
    pump([c], time.monotonic() + 1.5)
    rcon(f"clear {name}")
    pump([c], time.monotonic() + 0.3)
    sent.clear()
    order = []
    for item in some:
        before = set(k for k, v in sent.items() if v[0])
        says = rcon(f"give {name} {item}")
        if not says.startswith("Gave"):
            print(item, says, file=sys.stderr)
            order.append(None)
            continue
        for _ in range(40):
            pump([c], time.monotonic() + 0.05)
            new = [k for k, v in sent.items() if v[0] and k not in before]
            if new:
                break
        order.append(new[0])
    rcon("save-all flush")
    data = gzip.open(os.path.join(world, "playerdata", str(uuid.UUID(bytes=offline_id(name))) + ".dat")).read()
    c.s.close()
    # Each item in the list of them, found by going through the file.
    saved, at = {}, data.index(b"\x09\x00\x09Inventory") + 12

    def skip(kind, at):
        if kind in (1, 2, 3, 4, 5, 6):
            return at + (1, 2, 4, 8, 4, 8)[kind - 1]
        if kind in (7, 11, 12):
            return at + 4 + int.from_bytes(data[at:at + 4], "big") * {7: 1, 11: 4, 12: 8}[kind]
        if kind == 8:
            return at + 2 + int.from_bytes(data[at:at + 2], "big")
        if kind == 9:
            of, n, at = data[at], int.from_bytes(data[at + 1:at + 5], "big"), at + 5
            for _ in range(n):
                at = skip(of, at)
            return at
        while data[at]:
            of, at = data[at], skip(8, at + 1)
            at = skip(of, at)
        return at + 1

    assert data[at] == 10
    n, at = int.from_bytes(data[at + 1:at + 5], "big"), at + 5
    for _ in range(n):
        end = skip(10, at)
        whole = data[at:end]
        slot = whole[whole.index(b"\x01\x00\x04Slot") + 7]
        saved[slot + 36 if slot < 9 else slot] = whole
        at = end
    for item, slot in zip(some, order):
        if slot is not None:
            rows.append((item, sent[slot].hex(), saved[slot].hex()))
print(f"priv const ITEMS: [(str, str, str); {len(rows)}] = [")
for item, a, b in rows:
    print('    ("%s", "%s", "%s"),' % (item.replace("\\", "\\\\").replace('"', '\\"'), a, b))
print("]")
