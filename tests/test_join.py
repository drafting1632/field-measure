"""Shoot button + joining rooms with a shared wall."""
import sys, struct
from playwright.sync_api import sync_playwright
from common import PAGE, SHOTS, launch

def packet(kind, laser, m):
    return [0xC0, 0x55, 0x10, kind, laser, 5, 0] + list(struct.pack("<f", m)) + [0] * 9

MOCK = """
(() => {
  const L = []; window.__writes = []; let on = false;
  const emit = arr => { const v = new DataView(new Uint8Array(arr).buffer); L.forEach(f => f({ target: { value: v, uuid: '02a6c0d1' } })); };
  window.__emit = emit;
  const ch = { uuid: '02a6c0d1-0451-4000-b000-fb3210111989', properties: { indicate: true, write: true },
    addEventListener: (t, f) => L.push(f), startNotifications: async () => ch,
    writeValueWithResponse: async v => { const b = Array.from(new Uint8Array(v.buffer || v)); window.__writes.push(b);
      if (b[0] === 0xC0 && b[1] === 0x56) {
        if (!on) { on = true; setTimeout(() => emit(%STATUS%), 80); }
        else { on = false; setTimeout(() => emit(%RESULT%), 120); }
      } } };
  const dev = { name: 'GLM 50-27 CG', addEventListener(){}, gatt: { connected: true,
    connect: async () => ({ getPrimaryService: async () => ({ getCharacteristic: async () => ch, getCharacteristics: async () => [ch] }) }), disconnect(){} } };
  Object.defineProperty(navigator, "bluetooth", { configurable: true, value: { requestDevice: async () => dev } });
})();
""".replace("%STATUS%", str(packet(2, 1, 0.0))).replace("%RESULT%", str(packet(6, 0, 3.048)))

def check(c, m):
    print(("PASS " if c else "FAIL ") + m); check.f = check.f or not c
check.f = False

with sync_playwright() as p:
    b = launch(p)
    pg = b.new_page(viewport={"width": 1180, "height": 820}, device_scale_factor=2)
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.add_init_script(MOCK); pg.goto(PAGE); pg.evaluate("localStorage.clear()"); pg.reload()

    check(pg.inner_text("#shootBtn").strip() == "Connect", "bar button reads Connect before the laser is on")
    pg.click("#shootBtn"); pg.wait_for_timeout(800)   # first tap connects
    check(pg.inner_text("#shootBtn").strip() == "Shoot" and "connected" in pg.inner_text("#btText"), "tapping it connects; it then reads Shoot")
    check(len(pg.evaluate("__fm.P.rooms[0].walls")) == 0, "connecting does not take a shot")
    pg.click("#shootBtn"); pg.wait_for_timeout(900)
    w = pg.evaluate("__fm.P.rooms[0].walls")
    meas = [x for x in pg.evaluate("window.__writes") if x[:2] == [0xC0, 0x56]]
    check(len(meas) == 2, f"Shoot sends laser-on then measure ({len(meas)} commands)")
    check(len(w) == 1 and abs(w[0]["len"] - 120) < .01, f"Shoot draws a 10' wall ({w})")

    # Room A: 10' x 10' (4 1/2" walls). Room B: 8' x 10', placed just off A's east side
    pg.evaluate("""(()=>{for(const v of [120,120,120]) __fm.reading(v,'typed');})()""")
    pg.click("#barClose")
    pg.click("#barClose")  # New room
    pg.evaluate("""(()=>{for(const v of [96,120]) __fm.reading(v,'typed');})()""")
    pg.click("#barClose")  # 2 shots -> rectangle
    # Exterior walls default 5 1/2": A's east outer face is at x=125.5. Put B 2" off and 2" too high.
    pg.evaluate("(()=>{const r=__fm.P.rooms[1];r.x=127.5;r.y=2})()")
    pg.click("#fit"); pg.wait_for_timeout(50)
    rc = pg.evaluate("(()=>{const r=document.getElementById('cv').getBoundingClientRect();return [r.left,r.top]})()")
    c = pg.evaluate("__fm.sc(__fm.toW(__fm.P.rooms[1],[48,-60]))")
    x, y = rc[0] + c[0], rc[1] + c[1]
    pg.mouse.move(x, y); pg.mouse.down()
    for k in range(1, 6): pg.mouse.move(x - k, y)
    pg.mouse.up(); pg.wait_for_timeout(50)
    rb = pg.evaluate("[__fm.P.rooms[1].x,__fm.P.rooms[1].y]")
    check(abs(rb[0] - 124.5) < .01 and abs(rb[1]) < .01, f"B joins: shared wall turns interior 4 1/2\" and B lines up with A's outside (x=124.5, y=0) ({rb})")
    ints = pg.evaluate("[__fm.P.rooms[0].walls.map(w=>!!w.int),__fm.P.rooms[1].walls.map(w=>!!w.int)]")
    check(ints == [[False, True, False, False], [False, False, False, True]], f"only the shared walls are interior {ints}")
    tj = pg.evaluate("""(()=>{const RW=__fm.allWalls(),top=RW[0].S[0];return {iB:top.iB,B:top.B,bTopA:RW[1].S[0].A,east:[RW[0].S[1].A,RW[0].S[1].oa]}})()""")
    check(tj["iB"] and abs(tj["iB"][0]-124.5)<.01 and abs(tj["iB"][1])<.01 and abs(tj["B"][1]-5.5)<.01, f"A's exterior wall runs through to x=124.5 (T-joint) {tj['iB']} {tj['B']}")
    check(abs(tj["bTopA"][0]-124.5)<.01 and abs(tj["bTopA"][1]-5.5)<.01, f"B's exterior wall continues the same outside line at y=5.5 {tj['bTopA']}")
    check(tj["east"][0] == tj["east"][1], "interior wall stops square at the exterior wall")
    check("Joined" in pg.inner_text("#toast"), "toast confirms the join: " + pg.inner_text("#toast"))

    polys = pg.evaluate("""(()=>{const RW=__fm.allWalls();const B=RW[1].S;return {cover:B.map(w=>w.cover.length),aShared:RW[0].S.map(w=>w.shared)}})()""")
    check(sum(polys["cover"]) == 1 and polys["aShared"].count(True) == 1, f"exactly one wall shared {polys}")
    bands = pg.evaluate("""(()=>__fm.prims().filter(q=>q.t==='poly'&&q.r===__fm.P.rooms[1]&&q.sg.i===3).length)()""")
    check(bands == 0, f"B draws no band on the shared wall ({bands})")
    csvt = pg.evaluate("__fm.csv()")
    check(csvt.count(",interior,") == 2, "CSV marks the shared walls interior")
    # door in B's shared wall cuts A's wall too
    pg.evaluate("(()=>{const r=__fm.P.rooms[1];r.ops.push({id:'d1',type:'door',wall:3,off:42,w:36,flip:false,out:false})})()")
    gaps = pg.evaluate("""(()=>{const A=__fm.P.rooms[0];return __fm.prims().filter(q=>q.t==='poly'&&q.r===A&&q.sg.i===1).length})()""")
    check(gaps == 2, f"door in the shared wall splits A's wall band into 2 pieces ({gaps})")
    d = pg.evaluate("__fm.dxf()")
    check(d.count("\r\nARC\r\n") == 1, "door drawn once in DXF")
    pg.evaluate("document.getElementById('fit').click()"); pg.wait_for_timeout(80)
    pg.screenshot(path=SHOTS + "/join.png")
    # drag B far away: the walls go back to exterior
    c = pg.evaluate("__fm.sc(__fm.toW(__fm.P.rooms[1],[48,-60]))"); x, y = rc[0] + c[0], rc[1] + c[1]
    pg.mouse.move(x, y); pg.mouse.down()
    for k in range(1, 12): pg.mouse.move(x + k * 12, y + k * 8)
    pg.mouse.up(); pg.wait_for_timeout(50)
    ints = pg.evaluate("[__fm.P.rooms[0].walls.some(w=>w.int),__fm.P.rooms[1].walls.some(w=>w.int)]")
    check(ints == [False, False], f"moving B away turns the walls back to exterior {ints}")
    check(not errs, "no script errors " + str(errs))
    b.close()
sys.exit(1 if check.f else 0)
