"""Guided server creation, the egg part: fields from the validation rules, what comes first, checks with clear
messages, sizes, ports from the free ports of the node, the Java image for Minecraft and game tiles."""
from hatchtower import eggsetup as e


def var(env, rules, default="", name=None):
    return {"env": env, "name": name or env, "rules": rules, "value": default, "default": default, "description": "",
            "editable": True}


def test_regeln_ergeben_feldtyp():
    assert e.split_rules("required|regex:/^(true|false)$/|max:5") == ["required", "regex:/^(true|false)$/", "max:5"]
    assert e.make_field(var("EULA", "required|in:TRUE,FALSE", "FALSE")).kind == "bool"
    f = e.make_field(var("AUTO_UPDATE", "required|boolean", "1"))
    assert (f.kind, f.on_value, f.off_value, f.important) == ("bool", "1", "0", False)
    f = e.make_field(var("DIFFICULTY", "required|string|in:peaceful,easy,normal,hard", "easy"))
    assert f.kind == "select" and f.options == ["peaceful", "easy", "normal", "hard"]
    f = e.make_field(var("MAX_PLAYERS", "required|integer|between:1,16", "8"))
    assert (f.kind, f.min, f.max, f.role, f.important) == ("number", 1, 16, "players", True)
    assert e.make_field(var("Rules", ["required", "string", "max:20"])).maxlength == 20      # Pelican: list


def test_wichtiges_nach_vorne_technik_nach_hinten():
    roles = {v: e.make_field(var(v, "nullable|string")).role for v in
             ("SRV_PW", "SERVER_PASSWORD", "RCON_PASS", "SRV_NAME", "SERVER_NAME", "MINECRAFT_VERSION", "QUERY_PORT",
              "STEAM_USER", "WORLD_SEED")}
    assert roles == {"SRV_PW": "password", "SERVER_PASSWORD": "password", "RCON_PASS": "secret", "SRV_NAME": "name",
                     "SERVER_NAME": "name", "MINECRAFT_VERSION": "version", "QUERY_PORT": "port",
                     "STEAM_USER": "other", "WORLD_SEED": "world"}
    assert e.make_field(var("SERVER_JARFILE", "required|string", "server.jar")).important is False
    assert e.make_field(var("TOKEN_NEEDED", "required|string", "")).important is True     # must be filled in


def test_pruefung_mit_verstaendlichen_meldungen():
    jar = e.make_field(var("SERVER_JARFILE", r"required|regex:/^([\w\d._-]+)(\.jar)$/", "server.jar"))
    assert "jar" in e.check_value(jar, "server") and e.check_value(jar, "server.jar") is None
    version = e.make_field(var("MINECRAFT_VERSION", "nullable|string|max:20", "latest"))
    assert e.check_value(version, "x" * 21) == "Höchstens 20 Zeichen." and e.check_value(version, "") is None
    slots = e.make_field(var("MAX_PLAYERS", "required|integer|between:1,16", "8"))
    assert e.check_value(slots, "20") == "Höchstens 16." and e.check_value(slots, "acht")
    assert e.check_value(slots, "") == "Bitte ausfüllen."


def test_automatische_werte():
    fields = e.fields_for([var("SRV_NAME", "required|string|max:10", "My Server"), var("QUERY_PORT", "required|integer", "27015"),
                           var("EULA", "required|in:true,false", "false"), var("RCON_PASS", "required|string", ""),
                           var("AUTO_UPDATE", "required|boolean", "1")])
    form = {"has__AUTO_UPDATE": "1"}                       # checkbox left unticked
    env, errors = e.environment(fields, form, "Freunde-Server", {"QUERY_PORT": 27016}, eula=True)
    assert errors == {}
    assert env["SRV_NAME"] == "Freunde-Se" and env["QUERY_PORT"] == "27016" and env["EULA"] == "true"
    assert len(env["RCON_PASS"]) == 16 and env["AUTO_UPDATE"] == "0"


def test_groessen_mit_und_ohne_spielerzahl():
    mc = e.find_game("Paper", "Minecraft")
    small, medium, large = e.sizes({"startup": "java -jar", "images": {}, "variables": []}, mc)
    assert (small["memory"], medium["memory"], large["memory"]) == (2048, 4096, 8192) and medium["players"] == 15
    other = e.sizes({"startup": "./steamcmd.sh +app_update 1", "images": {}, "variables": []}, None)
    assert other[0]["players"] is None and other[0]["disk"] == 30 * 1024        # Steam games get more disk


def test_ports_standardport_und_zusatzports():
    free = [{"id": str(p), "ip": "10.0.0.1", "alias": "", "port": p} for p in (2456, 2457, 2458, 25565, 25566)]
    valheim = e.find_game("Valheim", "")
    plan = e.plan_ports(free, valheim, [])
    assert plan["primary"]["port"] == 2456 and [a["port"] for a in plan["additional"]] == [2457]
    mc = e.find_game("Paper", "Minecraft")
    fields = e.fields_for([var("QUERY_PORT", "required|integer", "25565"), var("RCON_PORT", "required|integer", "25575")])
    plan = e.plan_ports(free, mc, fields)
    assert plan["primary"]["port"] == 25565 and plan["env"]["QUERY_PORT"] == 25565     # query on the game port
    assert plan["env"]["RCON_PORT"] == 25566 and plan["missing"] == []
    plan = e.plan_ports([], mc, [])
    assert plan["primary"] is None and plan["missing"] == [25565]


def test_java_passend_zur_minecraft_version():
    images = {"Java 8": "yolks:java_8", "Java 17": "yolks:java_17", "Java 21": "yolks:java_21", "Java 25": "yolks:java_25"}
    mc = e.find_game("Paper", "Minecraft")
    assert e.pick_image(images, mc, "latest") == "yolks:java_25"
    assert e.pick_image(images, mc, "1.20.4") == "yolks:java_17"
    assert e.pick_image(images, mc, "1.21.4") == "yolks:java_21"
    assert e.pick_image(images, mc, "1.12.2") == "yolks:java_8"
    assert e.pick_image({"a": "img:1", "b": "img:2"}, None, "") == "img:1"


def test_kacheln_gruppieren_spiele():
    eggs = [{"id": "1", "name": "Paper", "group": "Minecraft"}, {"id": "2", "name": "Vanilla Minecraft", "group": "Minecraft"},
            {"id": "3", "name": "Bungeecord", "group": "Minecraft"}, {"id": "4", "name": "Enshrouded", "group": "",
                                                                      "description": "Survival. Second sentence."},
            {"id": "5", "name": "Custom Source Engine Game", "group": "Source Engine"}]
    tiles = e.game_tiles(eggs)
    assert [t["title"] for t in tiles] == ["Enshrouded", "Minecraft", "Minecraft-Proxy", "Custom Source Engine Game"]
    minecraft = tiles[1]
    assert minecraft["variants"][0]["name"] == "Paper" and minecraft["variants"][0]["recommended"]
    assert tiles[0]["description"] == "Survival." and tiles[1]["description"] == "" and tiles[-1]["expert"]


def test_eula_aus_feature_oder_minecraft():
    assert e.needs_eula({"name": "Paper", "features": []}, e.find_game("Paper", "Minecraft"), [])
    assert e.needs_eula({"name": "Something", "features": ["eula"]}, None, [])
    assert not e.needs_eula({"name": "Terraria", "features": []}, e.find_game("Terraria"), [])


def test_query_variable_nutzt_den_eingeplanten_port():
    """Enshrouded: query = game port + 1 and a query variable with the same default – one port, not two."""
    free = [{"id": str(p), "ip": "10.0.0.1", "alias": "", "port": p} for p in (15636, 15637)]
    fields = e.fields_for([var("QUERY_PORT", "required|integer", "15637")])
    plan = e.plan_ports(free, e.find_game("Enshrouded"), fields)
    assert plan["missing"] == [] and plan["env"] == {"QUERY_PORT": 15637}
    assert [a["port"] for a in plan["additional"]] == [15637]
    plan = e.plan_ports([], e.find_game("Enshrouded"), fields)
    assert plan["missing"] == [15636, 15637]


def test_query_variable_ohne_standard_nutzt_port_plus_eins():
    """The real Enshrouded egg: QUERY_PORT is required but has no default."""
    free = [{"id": str(p), "ip": "10.0.0.1", "alias": "", "port": p} for p in (15636, 15637)]
    fields = e.fields_for([var("QUERY_PORT", "required|numeric", "")])
    plan = e.plan_ports(free, e.find_game("Enshrouded"), fields)
    assert plan["missing"] == [] and plan["env"] == {"QUERY_PORT": 15637}
    assert e.plan_ports([], e.find_game("Enshrouded"), fields)["missing"] == [15636, 15637]
