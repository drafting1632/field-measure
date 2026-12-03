"""Send to Revit job file (walls by owner room, merged outside walls, openings, rooms, stairs, fixtures)."""
import sys, json, os
from playwright.sync_api import sync_playwright
from common import PAGE, SHOTS, launch

def check(c, m):
    print(("PASS " if c else "FAIL ") + m); check.f = check.f or not c
check.f = False

def rect(w, h, **kw):
    return [dict(len=w, turn=0), dict(len=h, turn=90), dict(len=w, turn=90), dict(len=h, turn=90)]

# Floor 1: Living 14'x12' with Bedroom 10'x12' joined on its east side (4 1/2" shared wall, Living owns it),
# a 2'-6" x 4' closet in the Bedroom's north-east corner, a stair and two fixtures. Floor 2: one room
# closed from two shots (two walls copied, not measured).
A = dict(id="A", name="Living", floor="f1", x=0, y=0, rot=0, closed="adjust", ceil=96, thk=None, note="",
         walls=rect(168, 144), ops=[
             dict(id="win1", type="window", wall=0, off=40, w=36, h=54, sill=30, flip=False, out=False),
             dict(id="door1", type="door", wall=2, off=60, w=36, h=80, sill=0, flip=False, out=False)])
A["walls"][1]["int"] = True
B = dict(id="B", name="Bedroom", floor="f1", x=172.5, y=0, rot=0, closed="adjust", ceil=None, thk=None, note="",
         walls=rect(120, 144), ops=[dict(id="door2", type="door", wall=3, off=50, w=30, h=80, sill=0, flip=False, out=True)])
B["walls"][3]["int"] = True
C = dict(id="C", name="Closet", floor="f1", x=262.5, y=0, rot=0, closed="adjust", ceil=None, thk=None, note="",
         walls=rect(30, 48), ops=[dict(id="co1", type="open", wall=2, off=3, w=24, h=80, sill=0, flip=False, out=False)])
U = dict(id="U", name="Bedroom 2", floor="f2", x=0, y=0, rot=0, closed="adjust", ceil=90, thk=None, note="",
         walls=rect(168, 144), ops=[])
U["walls"][2]["assumed"] = True; U["walls"][3]["assumed"] = True
PROJ = dict(name="Revit Test House", denom=16, auto=90, extT=5.5, intT=4.5, floor="f1", active="A",
            floors=[dict(id="f1", name="Floor 1"), dict(id="f2", name="Floor 2")], rooms=[A, B, C, U],
            stairs=[dict(id="s1", floor="f1", x=60, y=-100, rot=0, w=36, run=130, risers=14)],
            items=[dict(id="t1", floor="f1", kind="toilet", x=210, y=-120, rot=0, run=20, w=28, label=""),
                   dict(id="n1", floor="f1", kind="note", x=40, y=-40, rot=0, run=12, w=12, label="Crack in plaster")])

with sync_playwright() as p:
    b = launch(p)
    pg = b.new_page(viewport={"width": 1180, "height": 820}, device_scale_factor=2, accept_downloads=True)
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.add_init_script("navigator.canShare = () => false;")   # desktop Chrome: take the download path, not the share sheet
    pg.goto(PAGE); pg.evaluate("localStorage.clear()"); pg.reload()
    src = os.path.join(SHOTS, "revit-test-project.json"); open(src, "w").write(json.dumps(PROJ))
    pg.evaluate("document.getElementById('drawer').classList.contains('open')||document.getElementById('menuBtn').click()"); pg.click("[data-tab='proj']"); pg.wait_for_timeout(60); pg.click("#exportBtn")
    pg.set_input_files("#xLoad", src); pg.wait_for_timeout(150)
    check(pg.evaluate("__fm.P.rooms.length") == 4, "test house opens from a project file")

    j = pg.evaluate("__fm.revitJob(true)")   # the house as shot, before the tidy-up (test_cleanup.py covers the tidy-up)
    check(j["format"] == "1632-field-measure-revit" and j["version"] == 3 and j["units"] == "inches" and j["intThk"] == 4.5, "job file header")
    check(j["levels"] == {"L1": "T.O F.F LEVEL 1", "L2": "T.O F.F LEVEL 2"}, f"floors map to the template levels {j['levels']}")
    L1 = [w for w in j["walls"] if w["level"] == "L1"]; L2 = [w for w in j["walls"] if w["level"] == "L2"]
    check(len(L1) == 7 and len(L2) == 4, f"7 walls on floor 1, 4 on floor 2 (shared and closet-on-parent walls once) ({len(L1)}, {len(L2)})")
    ints = [w for w in L1 if w["role"] == "interior"]
    check(len(ints) == 3 and all(abs(w["thk"] - 4.5) < .01 for w in ints), f"shared wall and 2 closet walls are interior 4 1/2\" ({[(w['face'], w['thk']) for w in ints]})")
    shared = next(w for w in L1 if w["face"] == [[168, 0], [168, -144]])
    check(shared["role"] == "interior" and shared["out"] == [1, 0], "Living owns the shared wall: its inside face, growing east into the bedroom")
    front = [w for w in L1 if w["role"] == "exterior" and w["out"] == [0, 1]]
    check(len(front) == 1 and front[0]["face"] == [[0, 0], [292.5, 0]], f"north outside walls of both rooms are one wall {[w['face'] for w in front]}")
    back = [w for w in L1 if w["role"] == "exterior" and w["out"] == [0, -1]]
    check(len(back) == 1 and abs(back[0]["face"][0][0] - 292.5) < .01 and abs(back[0]["face"][1][0]) < .01, f"south outside walls are one wall {[w['face'] for w in back]}")
    check(sum(1 for w in L2 if w["assumed"]) == 2, "the two copied walls upstairs are flagged assumed")
    ids = {w["id"] for w in j["walls"]}
    check(all(x["a"] in ids and x["b"] in ids for x in j["joins"]), "every join names walls that exist")
    tj = [x for x in j["joins"] if shared["id"] in (x["a"], x["b"])]
    check(len(tj) >= 2, f"the shared wall joins the outside walls at both ends ({len(tj)})")

    ops = {o["id"]: o for o in j["openings"]}
    check(len(ops) == 4, f"4 openings ({list(ops)})")
    check(ops["door2"]["wall"] == shared["id"], "bedroom door shot from the bedroom side lands on the wall Living owns")
    # B's west wall runs north from B's south-west corner, so 50" along it is y=-94, on the bedroom face
    check(ops["door2"]["swingInto"] == [-1, 0] and ops["door2"]["hinge"] == [172.5, -94], f"bedroom door swings into Living, hinge where it was shot {ops['door2']['hinge']} {ops['door2']['swingInto']}")
    check(ops["win1"]["sill"] == 30 and ops["win1"]["height"] == 54 and ops["win1"]["type"] == "window", "window keeps its sill and height")
    check(ops["co1"]["kind"] == "cased" and ops["door1"]["kind"] == "swing", "cased opening and swing door kinds")

    rm = {r["name"]: r for r in j["rooms"]}
    check(set(rm) == {"Living", "Bedroom", "Closet", "Bedroom 2"}, "4 rooms")
    bp, cl = rm["Bedroom"]["point"], rm["Closet"]["polygon"]
    inside_closet = min(q[0] for q in cl) < bp[0] < max(q[0] for q in cl) and min(q[1] for q in cl) < bp[1] < max(q[1] for q in cl)
    check(not inside_closet, f"bedroom's room point is outside the closet {bp}")
    check(abs(rm["Bedroom"]["areaSf"] - (120 - 10 - (48 * 4.5 + 30 * 4.5) / 144)) < .01, f"bedroom area is net of the closet ({rm['Bedroom']['areaSf']} sf)")
    check(rm["Living"]["ceil"] == 96 and rm["Bedroom 2"]["level"] == "L2", "ceiling height and floor carried")
    st = j["stairs"]
    check(len(st) == 1 and st[0]["level"] == "L1" and st[0]["top"] == "L2" and st[0]["risers"] == 14 and st[0]["dir"] == [1, 0], f"stair goes from L1 up to L2 {st}")
    fx = {f["kind"]: f for f in j["fixtures"]}
    check(set(fx) == {"toilet", "note"} and fx["note"]["label"] == "Crack in plaster", "fixtures and notes carried")

    # this house closes perfectly, so the tidy-up must leave every wall where it was shot
    c = pg.evaluate("__fm.revitJob()")
    cu = c["cleanup"]
    check(len(c["walls"]) == 11 and cu["merged"] == 0 and cu["squared"] == 0 and not cu["moved"] and not cu["warnings"], f"a house that closes perfectly comes through the tidy-up unchanged ({cu})")
    def line(w):   # the inside face line: which axis, where, and how far it runs
        (x1, y1), (x2, y2) = w["face"]
        return ("V", x1, min(y1, y2), max(y1, y2)) if abs(x1 - x2) < 1e-6 else ("H", y1, min(x1, x2), max(x1, x2))
    same = 0
    for w in j["walls"]:
        o, at, s0, s1 = line(w)
        same += any(k["level"] == w["level"] and k["out"] == w["out"] and k["role"] == w["role"] and abs(k["thk"] - w["thk"]) < 1e-6
                    and line(k)[0] == o and abs(line(k)[1] - at) < 1e-6 and line(k)[2] <= s0 + 1e-6 and line(k)[3] >= s1 - 1e-6 for k in c["walls"])
    check(same == len(j["walls"]), f"every wall keeps its face, side, thickness and role ({same} of {len(j['walls'])})")
    check({o["id"]: o["wall"] for o in c["openings"]} == {o["id"]: o["wall"] for o in j["openings"]}, "openings stay on their walls")

    # basements go below: B, then L1, L2
    pg.evaluate("__fm.addFloor(-1)")
    codes = pg.evaluate("(()=>{const c=__fm.floorCodes();return __fm.P.floors.map(f=>c[f.id])})()")
    check(codes == ["B", "L1", "L2"], f"basement codes {codes}")
    pg.evaluate("__fm.goFloor(__fm.P.floors[1].id)")

    # the button saves the file
    pg.evaluate("document.getElementById('drawer').classList.contains('open')||document.getElementById('menuBtn').click()"); pg.click("[data-tab='proj']"); pg.wait_for_timeout(60); pg.click("#exportBtn")
    check(pg.is_visible("#xRevit") and pg.inner_text("#xRevit").strip() == "Send to Revit", "Export shows Send to Revit")
    pg.screenshot(path=SHOTS + "/revit-export.png")
    with pg.expect_download() as dl:
        pg.click("#xRevit")
    d = dl.value; path = os.path.join(SHOTS, d.suggested_filename); d.save_as(path)
    check(d.suggested_filename == "Revit Test House - Send to Revit.json", f"file name {d.suggested_filename}")
    saved = json.load(open(path))
    check(len(saved["walls"]) == 11 and saved["project"] == "Revit Test House", "saved file holds the whole house")
    check(not errs, "no script errors " + str(errs))
    b.close()
sys.exit(1 if check.f else 0)
