"""v20: Send to Revit tidy-up. A house that does not close perfectly still gives one clean wall per real wall."""
import sys, json, os
from playwright.sync_api import sync_playwright
from common import PAGE, SHOTS, launch

def check(c, m):
    print(("PASS " if c else "FAIL ") + m); check.f = check.f or not c
check.f = False

def rect(w, h):
    return [dict(len=w, turn=0), dict(len=h, turn=90), dict(len=w, turn=90), dict(len=h, turn=90)]

def room(id, name, floor, x, y, rot, w, h, ints=(), ops=()):
    r = dict(id=id, name=name, floor=floor, x=x, y=y, rot=rot, closed="adjust", ceil=96, thk=None, note="", walls=rect(w, h), ops=list(ops))
    for i in ints: r["walls"][i]["int"] = True
    return r

# What a real survey looks like. Each room was shot on its own, so they do not land exactly:
#   Living   14' x 12' at the origin.
#   Bedroom  east of it, 5" away at one end and 5 3/4" at the other (turned 0.3 degrees) instead of 4 1/2". The app
#            no longer sees one shared wall, so both rooms export their own. The door was shot from the bedroom.
#   Kitchen  south of the Living, 5.4" away. Its east wall carries on from the Living/Bedroom partition as an
#            outside wall (an L-shaped house).
#   Floor 2  one room over the Living, 0.6" off the walls below.
ROOMS = [
    room("A", "Living", "f1", 0, 0, 0, 168, 144, ints=(1, 2), ops=[dict(id="win1", type="window", wall=0, off=40, w=36, h=54, sill=30, flip=False, out=False)]),
    room("B", "Bedroom", "f1", 173.0, 0.4, 0.3, 120, 144, ints=(3,), ops=[dict(id="door1", type="door", wall=3, off=50, w=30, h=80, sill=0, flip=False, out=True)]),
    room("D", "Kitchen", "f1", 0, -149.4, 0, 168, 120, ints=(0,)),
    room("U", "Bedroom 2", "f2", 0.6, 0.3, 0, 168, 144),
]
PROJ = dict(name="Drift Test House", denom=16, auto=90, extT=5.5, intT=4.5, floor="f1", active="A",
            floors=[dict(id="f1", name="Floor 1"), dict(id="f2", name="Floor 2")], rooms=ROOMS, stairs=[], items=[])

def line(w):   # the inside face line: axis, where it is, and how far it runs
    (x1, y1), (x2, y2) = w["face"]
    return ("V", x1, min(y1, y2), max(y1, y2)) if x1 == x2 else ("H", y1, min(x1, x2), max(x1, x2)) if y1 == y2 else None

def body(w):   # the wall as a rectangle: across (lo, hi) and along (s0, s1)
    o, c, s0, s1 = line(w); n = w["out"][0] + w["out"][1]
    return (c, c + w["thk"], s0, s1) if n > 0 else (c - w["thk"], c, s0, s1)

def doubles(walls):   # pairs of parallel walls on one floor whose bodies overlap: Revit refuses these
    bad = []
    for i, a in enumerate(walls):
        for b in walls[i + 1:]:
            if a["level"] != b["level"] or line(a) is None or line(b) is None or line(a)[0] != line(b)[0]: continue
            A, B = body(a), body(b)
            if min(A[1], B[1]) - max(A[0], B[0]) > .1 and min(A[3], B[3]) - max(A[2], B[2]) > 1: bad.append((a["id"], b["id"]))
    return bad

with sync_playwright() as p:
    b = launch(p)
    pg = b.new_page(viewport={"width": 1180, "height": 820}, device_scale_factor=2)
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(PAGE); pg.evaluate("localStorage.clear()"); pg.reload()
    src = os.path.join(SHOTS, "drift-test-project.json"); open(src, "w").write(json.dumps(PROJ))
    pg.evaluate("document.getElementById('drawer').classList.contains('open')||document.getElementById('menuBtn').click()"); pg.click("[data-tab='proj']"); pg.wait_for_timeout(60); pg.click("#exportBtn")
    pg.set_input_files("#xLoad", src); pg.wait_for_timeout(150)
    check(pg.evaluate("__fm.P.rooms.length") == 4, "drift house opens from a project file")
    pg.screenshot(path=SHOTS + "/v20-drift-house.png")

    raw = pg.evaluate("__fm.revitJob(true)")
    j = pg.evaluate("__fm.revitJob()")
    cu = j["cleanup"]
    skew = [w for w in raw["walls"] if w["face"][0][0] != w["face"][1][0] and w["face"][0][1] != w["face"][1][1]]
    check(len(raw["walls"]) == 15 and len(skew) == 4, f"as shot: 15 walls, the bedroom's 4 off square ({len(raw['walls'])}, {len(skew)})")

    W = j["walls"]; L1 = [w for w in W if w["level"] == "L1"]; L2 = [w for w in W if w["level"] == "L2"]
    check(all(line(w) for w in W), "tidied: every wall is square to the house")
    check(not doubles(W), f"tidied: no wall is in the job twice {doubles(W)}")
    check(len(L1) == 8 and len(L2) == 4, f"8 walls on floor 1, 4 on floor 2 ({len(L1)}, {len(L2)})")
    check(cu["walls"] == [15, 12] and cu["squared"] == 4 and cu["merged"] == 3 and not cu["warnings"], f"the job says what was done ({ {k: v for k, v in cu.items() if k != 'moved'} })")
    moved = {(m["room"], m["wall"]): m["by"] for m in cu["moved"]}

    # Living / Bedroom partition: the gap is within 1" of 4 1/2", so the wall sits in the middle and both rooms give the same
    lb = [w for w in L1 if w["role"] == "interior" and set(w["rooms"]) == {"Living", "Bedroom"}]
    check(len(lb) == 1 and abs(lb[0]["thk"] - 4.5) < 1e-6 and len(lb[0]["merged"]) == 2, f"Living and Bedroom share one 4 1/2\" partition ({[(w['face'], w['thk'], w['merged']) for w in lb]})")
    lo, hi = body(lb[0])[:2]; bw = next(w for w in raw["walls"] if w["rooms"] == ["Bedroom"] and w["role"] == "interior")
    mid = (168 + (bw["face"][0][0] + bw["face"][1][0]) / 2) / 2
    check(lb[0]["how"].startswith("centred") and abs((lo + hi) / 2 - mid) < 1e-3, f"it sits in the middle of the gap ({lo}, {hi}, {lb[0]['how']})")
    g1, g2 = moved.get(("Living", lb[0]["id"])), moved.get(("Bedroom", lb[0]["id"]))
    check(g1 and g2 and abs(g1 - g2) < 1e-3 and .4 < g1 < .5, f"Living and Bedroom each grow the same there, and the job lists it ({g1}, {g2})")
    # Living / Kitchen partition: a gap more than 1" off 4 1/2" is not split. The side with more wall holds, the other room grows.
    lk = [w for w in L1 if w["role"] == "interior" and set(w["rooms"]) == {"Living", "Kitchen"}]
    check(len(lk) == 1 and abs(lk[0]["thk"] - 4.5) < 1e-6, f"Living and Kitchen share one partition ({len(lk)})")
    lo, hi = body(lk[0])[:2]
    check(abs(hi + 143.7) < 1e-6 and abs(lo + 148.2) < 1e-6 and "held the Bedroom/Living side" in lk[0]["how"], f"it holds the Living side ({lo}, {hi}, {lk[0]['how']})")
    check('Kitchen face out 1.20"' in lk[0]["cleanup"], f"its note says the Kitchen face moved ({lk[0]['cleanup']})")
    # L-shaped house: the partition does not run on as the Kitchen's outside wall
    ke = [w for w in L1 if w["role"] == "exterior" and w["rooms"] == ["Kitchen"] and w["out"] == [1, 0]]
    check(len(ke) == 1 and abs(ke[0]["thk"] - 5.5) < 1e-6 and line(ke[0])[1] == 168 and line(lb[0])[2] > -150 and line(ke[0])[3] < -140,
          f"the Kitchen's east wall is its own 5 1/2\" outside wall ({[w['face'] for w in ke]}, partition {lb[0]['face']})")

    # outside walls: the two north walls line up into one, and the floor above stacks on the floor below
    north = [w for w in L1 if w["role"] == "exterior" and w["out"] == [0, 1]]
    check(len(north) == 1 and line(north[0])[2] < 0 and line(north[0])[3] > 290 and set(north[0]["rooms"]) == {"Living", "Bedroom"}, f"one north outside wall for Living and Bedroom ({[w['face'] for w in north]})")
    west1 = next(w for w in L1 if w["role"] == "exterior" and w["out"] == [-1, 0] and "Living" in w["rooms"])
    west2 = next(w for w in L2 if w["out"] == [-1, 0])
    check(line(west1)[1] == line(west2)[1], f"the west wall upstairs sits on the one below ({line(west1)[1]}, {line(west2)[1]})")
    check(all(w["role"] == "exterior" and abs(w["thk"] - 5.5) < 1e-6 for w in L2), "upstairs walls stay outside walls, 5 1/2\"")

    # openings, corners, rooms
    ids = {w["id"] for w in W}; ops = {o["id"]: o for o in j["openings"]}
    check(ops["door1"]["wall"] == lb[0]["id"], "the door shot from the bedroom is on the one partition")
    check(ops["win1"]["wall"] == north[0]["id"], "the window is on the merged north wall")
    check(all(x["a"] in ids and x["b"] in ids for x in j["joins"]) and len(j["joins"]) >= 10, f"every corner names walls that exist ({len(j['joins'])})")
    check(j["rooms"] == raw["rooms"] and j["stairs"] == raw["stairs"] and j["fixtures"] == raw["fixtures"], "rooms, stairs and fixtures are not touched")

    # a tidy job is never tidied twice (a second pass would start nudging faces again)
    again = pg.evaluate("j => __fm.cleanJob(j)", j)
    check(again == j, "a job that is already tidy comes back as it is")

    # an angled wall is left alone and keeps its corner
    ang = json.loads(json.dumps(raw))
    ang["walls"].append(dict(id="W99", level="L1", face=[[400, 0], [460, -60]], out=[0.7071, 0.7071], thk=5.5, role="exterior", shared=False, assumed=False, calc=False, rooms=["Bay"], height=96))
    ang["joins"].append(dict(a="W99", b=raw["walls"][0]["id"], at=[400, 0]))
    ca = pg.evaluate("j => __fm.cleanJob(j)", ang)
    w99 = [w for w in ca["walls"] if w["id"] == "W99"]
    check(len(w99) == 1 and w99[0]["face"] == [[400, 0], [460, -60]] and any("W99" in (x["a"], x["b"]) for x in ca["joins"]), "an angled wall passes through with its corner")
    check(not errs, "no script errors " + str(errs))
    b.close()
sys.exit(1 if check.f else 0)
