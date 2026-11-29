"""Floors and stairs."""
import sys, json
from playwright.sync_api import sync_playwright
from common import PAGE, SHOTS, launch
def check(c, m):
    print(("PASS " if c else "FAIL ") + m); check.f = check.f or not c
check.f = False
with sync_playwright() as p:
    b = launch(p)
    pg = b.new_page(viewport={"width": 1180, "height": 820}, device_scale_factor=2)
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))

    # a project saved by an older version (no floors) still opens
    old = {"name": "Old job", "denom": 16, "auto": 90, "extT": 5.5, "intT": 4.5, "active": "r1",
           "rooms": [{"id": "r1", "name": "Den", "x": 0, "y": 0, "rot": 0, "closed": None, "ceil": None, "thk": None, "ops": [],
                      "walls": [{"len": 100, "turn": 0}]}]}
    pg.goto(PAGE); pg.evaluate("v=>{localStorage.clear();localStorage.setItem('fieldMeasure.v1',v)}", json.dumps(old)); pg.reload(); pg.wait_for_timeout(100)
    st = pg.evaluate("[__fm.P.floors.length,__fm.P.rooms[0].floor===__fm.P.floor,__fm.P.stairs.length,__fm.rooms().length]")
    check(st == [1, True, 0, 1], f"old project opens on Floor 1 {st}")

    pg.evaluate("localStorage.clear()"); pg.reload(); pg.wait_for_timeout(100)
    pg.evaluate("(()=>{for(const v of [168,144]) __fm.reading(v,'typed');})()"); pg.click("#barClose")   # 14' x 12' on Floor 1
    pg.click("#fit"); pg.wait_for_timeout(60)
    rc = pg.evaluate("(()=>{const r=document.getElementById('cv').getBoundingClientRect();return [r.left,r.top]})()")
    def scr(x, y):
        q = pg.evaluate(f"__fm.sc([{x},{y}])"); return rc[0] + q[0], rc[1] + q[1]

    # drag Stairs from the bar to 3" off the left wall and 4" off the top wall
    pg.keyboard.press("Escape"); pg.click("#moreBtn"); pg.wait_for_timeout(60)
    bb = pg.locator("#palStair").bounding_box()
    tx, ty = scr(3 + 65, -4 - 18)      # stair centre: run 130 along x, width 36
    pg.mouse.move(bb["x"] + 20, bb["y"] + 20); pg.mouse.down()
    for k in range(1, 13): pg.mouse.move(bb["x"] + 20 + (tx - bb["x"] - 20) * k / 12, bb["y"] + 20 + (ty - bb["y"] - 20) * k / 12)
    pg.mouse.up(); pg.wait_for_timeout(60)
    s = pg.evaluate("__fm.P.stairs")
    check(len(s) == 1 and abs(s[0]["x"] - 65) < .01 and abs(s[0]["y"] + 18) < .01, f"stair dropped and snapped into the corner (65, -18): {s and [s[0]['x'], s[0]['y']]}")
    check(pg.is_visible("#stairEdit") and "Floor 1 up" in pg.inner_text("#opTitle"), "stair card opens: " + pg.inner_text("#opTitle"))

    # width from a reading, risers typed
    pg.click("#f-sw"); pg.evaluate("__fm.reading(42,'typed')"); pg.wait_for_timeout(40)
    pg.fill("#sRis", "15"); pg.dispatch_event("#sRis", "change"); pg.wait_for_timeout(40)
    s = pg.evaluate("__fm.P.stairs[0]")
    check(s["w"] == 42 and s["risers"] == 15 and len(pg.evaluate("__fm.P.rooms[0].walls")) == 4, "width set by a shot (no wall added), 15 risers")
    check("14 treads of 9 5/16\"" in pg.inner_text("#sInfo"), "tread size shown: " + pg.inner_text("#sInfo"))
    check(abs(s["x"] - 65) < .01 and abs(s["y"] + 21) < .01, f"a wider stair stays against both walls (65, -21): {[s['x'], s['y']]}")
    pg.click("#sRot"); pg.wait_for_timeout(40); s2 = pg.evaluate("__fm.P.stairs[0]")
    check(abs(s2["x"] - 21) < .01 and abs(s2["y"] + 65) < .01, f"turned 90, it still sits in the corner (21, -65): {[s2['x'], s2['y']]}")
    pg.click("#undo"); pg.wait_for_timeout(40)
    h0 = pg.evaluate("(()=>{const s=__fm.P.stairs[0];return __fm.sc([s.x,s.y])})()"); pg.mouse.click(rc[0] + h0[0], rc[1] + h0[1] + 20); pg.wait_for_timeout(60)
    check(pg.is_visible("#stairEdit"), "tapping the stair on the plan opens its card")
    up = [q["txt"] for q in pg.evaluate("__fm.prims().filter(q=>q.t==='note').map(q=>({txt:q.txt}))")]
    check(up == ["UP"], f"Floor 1 shows the stair as UP {up}")

    # go upstairs from the stair card: Floor 2 is created
    check(pg.inner_text("#sGo") == "Add the floor above", "card offers: " + pg.inner_text("#sGo"))
    pg.click("#sGo"); pg.wait_for_timeout(120)
    f = pg.evaluate("[__fm.P.floors.map(f=>f.name),__fm.floorName(),__fm.rooms().length,__fm.rooms()[0].walls.length]")
    check(f == [["Floor 1", "Floor 2"], "Floor 2", 1, 0], f"Floor 2 added and opened with an empty room {f}")
    check(pg.eval_on_selector("#floorSel", "e=>e.options[e.selectedIndex].text") == "Floor 2", "top bar shows Floor 2")
    notes = pg.evaluate("__fm.prims().filter(q=>q.t==='note').map(q=>q.txt)")
    walls2 = pg.evaluate("__fm.prims().filter(q=>q.L==='WALLS').length")
    check(notes == ["DN"] and walls2 == 0, f"Floor 2 shows the same stair as DN and none of Floor 1's walls {notes} {walls2}")
    ghost = pg.evaluate("__fm.prims(__fm.P.floors[0].id).filter(q=>q.t==='line'&&q.L==='WALLS').length")
    check(ghost >= 8, f"Floor 1 is available as the gray outline ({ghost} lines)")

    # measure a room upstairs, nudge it off, drag by its tag: it lines up over the room below
    pg.evaluate("(()=>{for(const v of [168,144]) __fm.reading(v,'typed');})()"); pg.click("#barClose")
    pg.evaluate("(()=>{const r=__fm.rooms()[0];r.x=4;r.y=-3})()"); pg.click("#fit"); pg.wait_for_timeout(60)
    h = pg.evaluate("__fm.labelHits[0]"); x, y = rc[0] + (h["x0"] + h["x1"]) / 2, rc[1] + (h["y0"] + h["y1"]) / 2
    pg.mouse.move(x, y); pg.mouse.down()
    for k in range(1, 6): pg.mouse.move(x + k, y)
    pg.mouse.up(); pg.wait_for_timeout(60)
    r2 = pg.evaluate("[__fm.rooms()[0].x,__fm.rooms()[0].y]")
    check(abs(r2[0]) < .01 and abs(r2[1]) < .01 and "Lined up over" in pg.inner_text("#toast"), f"upper room snaps over the lower one {r2}: " + pg.inner_text("#toast"))
    check(not pg.evaluate("__fm.rooms()[0].walls.some(w=>w.int)"), "stacking does not turn walls interior")

    # per-floor export
    d2 = pg.evaluate("__fm.dxf()"); c = pg.evaluate("__fm.csv()")
    check("STAIRS" in d2 and "\r\nDN\r\n" in d2 and "\r\nUP\r\n" not in d2, "Floor 2 DXF has the stair on a STAIRS layer, marked DN")
    check("Floor 2,Room 2,W1" in c and "Floor 1,Room 1,W1" in c and "Floor 1,Stair 1,42.000,130.000,15" in c, "CSV lists both floors and the stair")
    pg.click("#fit"); pg.wait_for_timeout(80); pg.screenshot(path="/home/claude/tests/floor2.png")

    # back to Floor 1 from the top bar
    pg.select_option("#floorSel", label="Floor 1"); pg.wait_for_timeout(120)
    st = pg.evaluate("[__fm.floorName(),__fm.rooms().map(r=>r.name),__fm.prims().filter(q=>q.t==='note').map(q=>q.txt)]")
    check(st == ["Floor 1", ["Room 1"], ["UP"]], f"back on Floor 1 {st}")
    pg.screenshot(path="/home/claude/tests/floor1.png")
    # basement from the list; then delete it
    pg.select_option("#floorSel", "+down"); pg.wait_for_timeout(120)
    check(pg.evaluate("__fm.P.floors.map(f=>f.name)") == ["Basement", "Floor 1", "Floor 2"], "a floor below is added as Basement")
    check(pg.evaluate("__fm.prims().filter(q=>q.t==='note').length") == 0, "the basement does not show the Floor 1 stair")
    pg.click("#undo"); pg.wait_for_timeout(60)
    check(pg.evaluate("[__fm.P.floors.length,__fm.floorName()]") == [2, "Floor 1"], "Undo removes the new floor and returns to Floor 1")
    # reload keeps floors and stairs
    pg.reload(); pg.wait_for_timeout(120)
    check(pg.evaluate("[__fm.P.floors.length,__fm.P.stairs.length,__fm.P.rooms.length]") == [2, 1, 2], "floors and stairs survive a reload")
    check(not errs, "no script errors " + str(errs))
    b.close()
sys.exit(1 if check.f else 0)
