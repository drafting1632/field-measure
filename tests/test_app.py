"""End-to-end test of Field Measure with a fake Bosch laser."""
import sys, struct
from playwright.sync_api import sync_playwright

from common import PAGE, SHOTS, launch

MOCK = """
(() => {
  const listeners = [];
  window.__writes = [];
  const ch = { uuid: "02a6c0d1-0451-4000-b000-fb3210111989", properties: {indicate:true, write:true},
    addEventListener: (t, f) => listeners.push(f),
    startNotifications: async () => ch,
    writeValueWithResponse: async v => { window.__writes.push(Array.from(new Uint8Array(v.buffer || v))); },
    writeValue: async v => { window.__writes.push(Array.from(new Uint8Array(v.buffer || v))); },
  };
  const dev = { name: 'GLM 50-27 CG', addEventListener(){},
    gatt: { connected: true, connect: async () => ({ getPrimaryService: async () => ({ getCharacteristic: async () => ch, getCharacteristics: async () => [ch] }) }), disconnect(){} } };
  Object.defineProperty(navigator, "bluetooth", { configurable: true, value: { requestDevice: async opts => { window.__opts = opts; return dev; } } });
  window.__shoot = hex => {
    const b = new Uint8Array(hex.match(/../g).map(h => parseInt(h, 16)));
    const value = new DataView(b.buffer);
    listeners.forEach(f => f({ target: { value } }));
  };
})();
"""

def packet(m):
    return (bytes([0xC0, 0x55, 0x10, 0x06, 0x08, 0xCF, 0x06]) + struct.pack("<f", m) + bytes(9)).hex()

def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        check.failed = True
check.failed = False

with sync_playwright() as p:
    b = launch(p)
    pg = b.new_page(viewport={"width": 1180, "height": 820}, device_scale_factor=2)
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    pg.add_init_script(MOCK)
    pg.goto(PAGE)
    pg.evaluate("localStorage.clear()"); pg.reload()

    def tab(name):
        pg.click("#menuBtn"); pg.wait_for_timeout(260); pg.click(f"[data-tab='{name}']")
    def shut():
        if pg.is_visible("#scrim"): pg.click("#menuClose"); pg.wait_for_timeout(260)
    def typed(v):
        shut()
        if pg.is_visible("#typeBtn"): pg.click("#typeBtn")
        pg.fill("#mval", v); pg.press("#mval", "Enter")
    pg.click("#connect"); pg.wait_for_timeout(800)
    check("connected" in pg.inner_text("#btText"), "connects to the laser: " + pg.inner_text("#btText"))
    check(pg.evaluate("window.__writes[0]") == [0xC0, 0x55, 0x02, 0x01, 0x00, 0x1A], "sends the sync command")

    # Real captured packet -> 2' 4 15/16"
    pg.evaluate(f"__shoot('C055100608CF06211F3C3F0000000000000000000074')"); pg.wait_for_timeout(50)
    check(pg.inner_text("#last") == "2' 4 15/16\"", "real GLM packet reads 2' 4 15/16\": " + pg.inner_text("#last"))
    pg.click("#undo")

    # Rectangle 12' x 10' with a 1/4" error on the last wall; auto-turn right
    for m in [12 * 12, 10 * 12, 12 * 12, 10 * 12 - 0.25]:
        pg.evaluate(f"__shoot('{packet(m * 0.0254)}')"); pg.wait_for_timeout(1100 if m == 144 else 30)
    walls = pg.evaluate("__fm.P.rooms[0].walls")
    check(len(walls) == 4, f"4 walls recorded ({len(walls)})")
    check([w["turn"] for w in walls] == [0, 90, 90, 90], "turns: start, then right 90 each " + str([w["turn"] for w in walls]))
    # duplicate packet within 1 s is ignored
    pg.evaluate(f"__shoot('{packet((10*12-0.25)*0.0254)}')")
    check(len(pg.evaluate("__fm.P.rooms[0].walls")) == 4, "duplicate packet ignored")

    pg.click("#barClose")
    g = pg.evaluate("(()=>{const g=__fm.geom(__fm.P.rooms[0]);return {err:g.err,area:g.area,closed:g.closed}})()")
    check(abs(g["err"] - 0.25) < 0.01, f"closure error 1/4\" ({g['err']:.3f})")
    check(abs(g["area"] / 144 - 120) < 0.5, f"area about 120 sf ({g['area']/144:.2f})")
    check("Closure error 1/4\"" in pg.inner_text("#closure"), "closure shown: " + pg.inner_text("#closure"))

    # Door via button + laser: select wall 1, Add door, shoot offset then width
    tab("walls"); pg.click("[data-sel='0']"); pg.wait_for_timeout(260)
    check(pg.is_visible("#insp"), "tapping a wall opens the inspector on the plan")
    pg.click("#addDoor")
    ops = pg.evaluate("__fm.P.rooms[0].ops")
    check(len(ops) == 1 and abs(ops[0]["off"] - 54) < .01, f"Add door centres a 3' door on a 12' wall ({ops[0]['off']})")
    pg.click("#f-off")
    pg.evaluate(f"__shoot('{packet(24 * 0.0254)}')"); pg.wait_for_timeout(30)
    pg.evaluate(f"__shoot('{packet(32 * 0.0254)}')"); pg.wait_for_timeout(30)
    ops = pg.evaluate("__fm.P.rooms[0].ops")
    check(abs(ops[0]["off"] - 24) < .01 and abs(ops[0]["w"] - 32) < .01, "laser sets door offset 2' and width 2' 8\"")
    pg.click("#flipS"); pg.click("#flipH")
    ops = pg.evaluate("__fm.P.rooms[0].ops")
    check(ops[0]["out"] and ops[0]["flip"], "door swing and hinge flip")

    # Drag a window from the palette onto wall 3 (bottom wall)
    pg.click("#fit"); pg.wait_for_timeout(50)
    rc = pg.evaluate("(()=>{const r=document.getElementById('cv').getBoundingClientRect();return [r.left,r.top]})()")
    def wall_pt(i, frac, room=0):
        return pg.evaluate(f"(()=>{{const w=__fm.wallsW(__fm.P.rooms[{room}]).S[{i}];const p=__fm.add(__fm.add(w.a,w.u,w.L*{frac}),w.n,w.t/2);return __fm.sc(p)}})()")
    tx, ty = wall_pt(2, 0.52)
    bb = pg.locator("#palWin").bounding_box()
    pg.mouse.move(bb["x"] + 20, bb["y"] + 20); pg.mouse.down()
    for k in range(1, 16):
        pg.mouse.move(bb["x"] + 20 + (rc[0] + tx - bb["x"] - 20) * k / 15, bb["y"] + 20 + (rc[1] + ty - bb["y"] - 20) * k / 15)
    pg.mouse.up(); pg.wait_for_timeout(50)
    ops = pg.evaluate("__fm.P.rooms[0].ops")
    win = [o for o in ops if o["type"] == "window"]
    check(len(win) == 1 and win[0]["wall"] == 2 and abs(win[0]["off"] - 54) < .01, f"window dragged onto W3 and snapped to centre ({win[0]['off'] if win else None})")

    # Drag that window along the wall
    x0, y0 = wall_pt(2, 0.5); x1, y1 = wall_pt(2, 0.25)
    pg.mouse.move(rc[0] + x0, rc[1] + y0); pg.mouse.down()
    for k in range(1, 11): pg.mouse.move(rc[0] + x0 + (x1 - x0) * k / 10, rc[1] + y0 + (y1 - y0) * k / 10)
    pg.mouse.up(); pg.wait_for_timeout(50)
    win = [o for o in pg.evaluate("__fm.P.rooms[0].ops") if o["type"] == "window"][0]
    check(abs(win["off"] - 18) < 1.5 and (win["off"] * 2) % 1 == 0, f"window slid to about 1' 6\" on a 1/2\" snap ({win['off']})")

    # Wall thickness: selected wall only, then whole room
    pg.click("#inspClose"); tab("walls"); pg.click("[data-sel='1']"); pg.wait_for_timeout(260)
    pg.select_option("#thk", "6.5")
    walls = pg.evaluate("__fm.P.rooms[0].walls")
    check(walls[1].get("thk") == 6.5 and "thk" not in walls[0], "thickness on one wall only")
    pg.click("#thkAll")
    S = pg.evaluate("__fm.wallsW(__fm.P.rooms[0]).S.map(w=>({t:w.t,mit:Math.hypot(w.A[0]-w.a[0],w.A[1]-w.a[1])}))")
    check(all(abs(w["t"] - 6.5) < 1e-6 for w in S), "whole room set to 6 1/2\"")
    check(all(abs(w["mit"] - 6.5 * 2 ** .5) < .05 for w in S), "outer corners mitered at 90° (6 1/2\" x 1.414)")
    pg.select_option("#thk", "custom"); typed('5 1/4"')
    check(abs(pg.evaluate("__fm.P.rooms[0].walls[1].thk") - 5.25) < 1e-6, "custom typed thickness 5 1/4\"")

    # Ceiling via laser
    tab("room"); pg.click("[data-room]"); pg.wait_for_timeout(260); pg.click("#f-ceil"); pg.evaluate(f"__shoot('{packet(97 * 0.0254)}')"); pg.wait_for_timeout(30)
    check(pg.inner_text("#ceilV") == "8' 1\"", "ceiling 8' 1\": " + pg.inner_text("#ceilV"))

    # Typed entry and second room with an angled wall
    pg.click("#barClose")  # room is closed, so the bar button makes a new room
    typed("8' 6 1/2\"")
    tab("room"); pg.fill("#ang", "45"); pg.dispatch_event("#ang", "change"); shut()
    check(pg.inner_text("#turnBtn").replace("\n", " ").strip().endswith("Right 45°"), "Turn button shows the 45° corner: " + pg.inner_text("#turnBtn"))
    typed("4 3")
    r2 = pg.evaluate("__fm.P.rooms[1].walls")
    check(abs(r2[0]["len"] - 102.5) < .01 and abs(r2[1]["len"] - 51) < .01 and r2[1]["turn"] == 45, "typed lengths and 45° turn " + str(r2))

    # Two shots close a rectangle; shooting a copied wall replaces it
    pg.click("#barClose"); pg.wait_for_timeout(30)   # close room 2? it has 2 walls at 45° -> parallelogram
    pg.click("#barClose")  # now New room
    pg.evaluate(f"__shoot('{packet(14*12*0.0254)}')"); pg.wait_for_timeout(1100)
    pg.evaluate(f"__shoot('{packet(11*12*0.0254)}')"); pg.wait_for_timeout(30)
    pg.click("#barClose"); pg.wait_for_timeout(30)
    r3 = pg.evaluate("(()=>{const r=__fm.P.rooms[2];const g=__fm.geom(r);return {n:r.walls.length,asm:r.walls.map(w=>!!w.assumed),area:g.area/144,closed:g.closed}})()")
    check(r3["n"] == 4 and r3["asm"] == [False, False, True, True] and abs(r3["area"] - 154) < .1 and r3["closed"], f"2 shots close a 14x11 rectangle (154 sf): {r3}")
    p2 = pg.evaluate("(()=>{const g=__fm.geom(__fm.P.rooms[1]);return {n:__fm.P.rooms[1].walls.length,err:g.err}})()")
    check(p2["n"] == 4 and p2["err"] < 1e-6, f"2 shots at 45° close a parallelogram {p2}")
    tab("walls"); pg.click("[data-sel='2']"); pg.wait_for_timeout(260); pg.click("#f-wlen")
    pg.evaluate(f"__shoot('{packet((14*12+0.5)*0.0254)}')"); pg.wait_for_timeout(30)
    w3 = pg.evaluate("__fm.P.rooms[2].walls[2]")
    check(abs(w3["len"] - 168.5) < .01 and not w3.get("assumed"), "shooting a copied wall measures it")
    check("1/2\"" in pg.inner_text("#closure"), "closure now shows the 1/2\" out-of-square: " + pg.inner_text("#closure"))

    # Parser
    cases = {"12' 6 1/2\"": 150.5, "12'-6\"": 150, "3.81m": 150, "150in": 150, "12.5": 150, "381cm": 150, "12 6": 150}
    for s, want in cases.items():
        got = pg.evaluate(f"__fm.parseLen({s!r})")
        check(got is not None and abs(got - want) < .01, f"parse {s} -> {got}")

    d = pg.evaluate("__fm.dxf()")
    check(d.count("\r\nLINE\r\n") >= 14 and "\r\nARC\r\n" in d and "DOORS" in d and d.strip().endswith("EOF"), "DXF has walls, door arc, layers")
    open(SHOTS + "/out.dxf", "w", newline="").write(d)

    # persistence
    pg.reload(); pg.wait_for_timeout(200)
    check(len(pg.evaluate("__fm.P.rooms")) == 3, "project survives reload")

    pg.evaluate("document.querySelector(\"[data-room]\").click()"); pg.click("#fit"); pg.wait_for_timeout(100)
    pg.screenshot(path=SHOTS + "/ipad.png")
    tab("walls"); pg.click("[data-sel='0']"); pg.wait_for_timeout(260)
    pg.wait_for_timeout(100); pg.screenshot(path=SHOTS + "/ipad_insp.png")
    pg.set_viewport_size({"width": 390, "height": 844}); pg.wait_for_timeout(150)
    sw = pg.evaluate("document.documentElement.scrollWidth")
    check(sw <= 390, f"no sideways scroll on a phone ({sw})")
    pg.screenshot(path=SHOTS + "/phone.png")
    pg.emulate_media(color_scheme="dark"); pg.set_viewport_size({"width": 1180, "height": 820}); pg.wait_for_timeout(150)
    pg.screenshot(path=SHOTS + "/dark.png")

    check(not errors, "no script errors " + str(errors))
    b.close()
sys.exit(1 if check.failed else 0)
