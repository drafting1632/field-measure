"""Argentina: metric units, m2, Argentine wall types and opening sizes. Lengths are still stored in inches."""
import sys, json
from playwright.sync_api import sync_playwright

from common import PAGE, SHOTS, launch

IN = 1 / 0.0254   # inches per metre
def check(c, m):
    print(("PASS " if c else "FAIL ") + m); check.f = check.f or not c
check.f = False

with sync_playwright() as p:
    b = launch(p)
    pg = b.new_page(viewport={"width": 1180, "height": 820}, device_scale_factor=2)
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(PAGE); pg.evaluate("localStorage.clear()")
    pg.goto(PAGE + "?v=19&ar"); pg.wait_for_timeout(150)
    check(pg.evaluate("__fm.REGION") == "ar", "opening the page with ?ar switches to Argentina")
    pg.goto(PAGE); pg.wait_for_timeout(150)
    check(pg.evaluate("__fm.REGION") == "ar", "and the device remembers it without ?ar")
    P = pg.evaluate("__fm.P")
    check(abs(P["extT"] * 2.54 - 20) < 1e-6 and P["extK"] == "h18" and abs(P["intT"] * 2.54 - 10) < 1e-6 and P["intK"] == "h8",
          "a new project starts with ladrillo hueco 18 outside (20 cm) and hueco 8 inside (10 cm)")
    rcf = lambda: pg.evaluate("(()=>{const r=document.getElementById('cv').getBoundingClientRect();return [r.left,r.top]})()")
    def scr(x, y):
        rc = rcf(); q = pg.evaluate(f"__fm.sc([{x},{y}])"); return rc[0] + q[0], rc[1] + q[1]

    # ---- reading and typing ----
    pg.evaluate(f"__fm.reading({3.2 * IN},'typed')"); pg.wait_for_timeout(60)
    check(pg.inner_text("#last") == "3,20 m", "a 3.2 m shot reads 3,20 m: " + pg.inner_text("#last"))
    got = [pg.evaluate(f"__fm.parseLen({json.dumps(t)})") for t in ("4", "4,00", "400", "4.0m", "400 cm", "4000mm")]
    check(all(abs(g - 4 * IN) < 1e-6 for g in got), f"4 / 4,00 / 400 / 4.0m / 400 cm / 4000mm are all four metres {[round(g, 2) for g in got]}")
    check(abs(pg.evaluate("__fm.parseLen('15',true,true)") - 15 / 2.54) < 1e-6, "a typed wall thickness of 15 means 15 cm")
    check(pg.get_attribute("#mval", "placeholder") == "3,25 or 325 cm", "the typing box shows a metric example")
    pg.click("#typeBtn"); pg.fill("#mval", "4,00"); pg.press("#mval", "Enter"); pg.wait_for_timeout(60)
    pg.click("#barClose"); pg.wait_for_timeout(120)
    walls = [round(w["len"] * 0.0254, 3) for w in pg.evaluate("__fm.P.rooms[0].walls")]
    check(walls[:2] == [3.2, 4.0], f"walls are 3.2 m and 4.0 m {walls}")
    txt = pg.evaluate("__fm.prims().filter(q=>q.t==='text'||q.t==='dim').map(q=>q.txt)")
    check(any("12,80 m²" in t for t in txt) and "3,20 m" in txt and any(t.endswith("4,00 m") for t in txt), f"the plan shows metres and m²: {txt}")
    check("12,80 m²" in pg.inner_text("#opTitle"), "room card shows the area in m²: " + pg.inner_text("#opTitle"))
    pg.screenshot(path=SHOTS + "/v19-metric-room.png")
    pg.click("#inspClose"); pg.wait_for_timeout(40)

    # ---- wall types ----
    pg.click("#fit"); pg.wait_for_timeout(60)
    x, y = scr(1.6 * IN, 0); pg.mouse.click(x, y + 2); pg.wait_for_timeout(80)
    opts = pg.eval_on_selector_all("#thk option", "e=>e.map(o=>o.textContent)")
    check(len(opts) == 12 and opts[0].startswith("Sin espesor") and opts[-1].startswith("Custom"), f"wall list: no thickness, 10 Argentine types, custom ({len(opts)})")
    check(pg.eval_on_selector("#thk", "e=>e.options[e.selectedIndex].textContent") == "20 cm · Ladrillo hueco 18", "this wall shows the project's exterior type")
    pg.select_option("#thk", "c30"); pg.wait_for_timeout(60)
    w0 = pg.evaluate("__fm.P.rooms[0].walls[0]")
    check(abs(w0["thk"] * 2.54 - 30) < 1e-6 and w0["thkK"] == "c30" and pg.evaluate("__fm.kindOf(__fm.P.rooms[0],0)") == "c30", "choosing ladrillo común de 30 makes this wall 30 cm")
    check("Ladrillo común de 30" in pg.inner_text("#thkNote"), "the card names the wall type: " + pg.inner_text("#thkNote"))
    pg.select_option("#thk", "r15"); pg.wait_for_timeout(60)
    check(pg.eval_on_selector("#thk", "e=>e.options[e.selectedIndex].textContent") == "15 cm · HCCA (Retak) 15", "types that share 15 cm stay apart (HCCA, not hueco 12)")
    pg.select_option("#thk", "custom"); pg.wait_for_timeout(60)
    pg.fill("#mval", "22"); pg.press("#mval", "Enter"); pg.wait_for_timeout(80)
    check(abs(pg.evaluate("__fm.P.rooms[0].walls[0].thk") * 2.54 - 22) < 1e-6 and len(pg.evaluate("__fm.P.rooms[0].walls")) == 4, "custom thickness typed as 22 is 22 cm, and no wall is added")
    check(pg.eval_on_selector("#thk", "e=>e.options[e.selectedIndex].textContent") == "22 cm custom", "it shows as 22 cm custom")
    pg.select_option("#thk", "h18"); pg.wait_for_timeout(60)

    # ---- openings ----
    pg.click("#addDoor"); pg.wait_for_timeout(80)
    o = pg.evaluate("__fm.P.rooms[0].ops[0]")
    check(abs(o["w"] * 2.54 - 80) < 1e-6 and abs(o["h"] * 2.54 - 205) < 1e-6 and "80x205" in pg.inner_text("#opTitle"), "a new door is 80 x 205 cm: " + pg.inner_text("#opTitle"))
    chips = pg.eval_on_selector_all("#opPre button", "e=>e.map(b=>b.textContent)")
    check(chips == ["60 cm", "70 cm", "80 cm", "90 cm", "1,20 m", "1,60 m"], f"door width chips are metric {chips}")
    pg.click("#opPre button:nth-child(4)"); pg.wait_for_timeout(60)
    check(abs(pg.evaluate("__fm.P.rooms[0].ops[0].w") * 2.54 - 90) < 1e-6, "the 90 cm chip sets the width")
    pg.click("#tyWin"); pg.wait_for_timeout(60); o = pg.evaluate("__fm.P.rooms[0].ops[0]")
    check(abs(o["h"] * 2.54 - 110) < 1e-6 and abs(o["sill"] * 2.54 - 90) < 1e-6, "as a window it becomes 110 cm high with a 90 cm sill")
    pg.screenshot(path=SHOTS + "/v19-metric-window.png")
    pg.click("#tyDoor"); pg.wait_for_timeout(40); pg.click("#inspClose"); pg.wait_for_timeout(40)

    # ---- exports ----
    dx = pg.evaluate("__fm.dxf()").split("\r\n")
    check(dx[dx.index("$INSUNITS") + 2] == "6", "DXF is marked as metres")
    nums = [float(v) for k, v in zip(dx[::2], dx[1::2]) if k.strip() in ("10", "11", "20", "21")]
    check(max(nums) - min(nums) < 12 and any(abs(v - 3.2) < 1e-4 for v in nums), f"DXF coordinates are metres (span {max(nums) - min(nums):.2f})")
    cs = pg.evaluate("__fm.csv()").split("\n")
    check("length_m" in cs[0] and "wall_type" in cs[0] and ",3.200," in cs[1] and "Ladrillo hueco 18" in cs[1], "CSV is in metres and names the wall type: " + cs[1][:70])
    info = pg.evaluate("(()=>{const c=__fm.planSheet();return [c.width,c.height]})()")
    check(info == [2200, 1700], "plan sheet still renders")

    # ---- rounding and switching back ----
    pg.click("#menuBtn"); pg.wait_for_timeout(260); pg.click("[data-tab='proj']"); pg.wait_for_timeout(60)
    check("12,80 m²" in pg.inner_text("#summary"), "project summary is in m²: " + pg.inner_text("#summary").replace("\n", " | "))
    check(pg.eval_on_selector_all("#denom option", "e=>e.map(o=>o.textContent)") == ["1 cm", "5 mm", "1 mm"], "rounding choices are 1 cm, 5 mm, 1 mm")
    pg.select_option("#denom", "1"); pg.wait_for_timeout(60)
    check(pg.evaluate("__fm.fmt(126)") == "3,200 m" and pg.evaluate("__fm.fmt(5)") == "12,7 cm", "at 1 mm it shows 3,200 m and 12,7 cm")
    pg.screenshot(path=SHOTS + "/v19-metric-menu.png")
    pg.select_option("#region", "us"); pg.wait_for_timeout(100)
    check(pg.evaluate("__fm.fmt(126)") == "10' 6\"" and "sf" in pg.inner_text("#summary"), "switching to USA shows the same walls in feet and inches")
    check(abs(pg.evaluate("__fm.P.rooms[0].walls[0].len") - 3.2 * IN) < 1e-9, "the stored measurement did not change")
    pg.click("[data-tab='walls']"); pg.wait_for_timeout(60)
    check(pg.eval_on_selector("#extT", "e=>e.options[e.selectedIndex].textContent").endswith("custom"), "an Argentine wall shows as a custom thickness in the US list")
    pg.click("[data-tab='proj']"); pg.select_option("#region", "ar"); pg.wait_for_timeout(100)
    pg.click("[data-tab='walls']"); pg.wait_for_timeout(60)
    check(pg.eval_on_selector("#extT", "e=>e.options[e.selectedIndex].textContent") == "20 cm · Ladrillo hueco 18", "and comes back by name in Argentina")
    pg.select_option("#intT", "dw"); pg.wait_for_timeout(60)
    check(abs(pg.evaluate("__fm.P.intT") * 2.54 - 9.5) < 1e-6 and pg.evaluate("__fm.P.intK") == "dw", "interior walls can be set to Durlock 9,5 cm")
    pg.screenshot(path=SHOTS + "/v19-metric-walls.png")
    # a new project keeps the region and the chosen walls
    pg.click("[data-tab='proj']"); pg.click("#newProj"); pg.wait_for_timeout(150)
    P = pg.evaluate("__fm.P")
    check(P["extK"] == "h18" and P["intK"] == "dw" and P["reg"] == "ar", "a new project keeps the Argentine walls")
    # a house measured in feet first: switching to Argentina and starting a new project gives Argentine walls, not 5 1/2"
    pg.evaluate("localStorage.clear()"); pg.goto(PAGE + "?us"); pg.wait_for_timeout(150)
    pg.evaluate("(()=>{for(const v of [168,144]) __fm.reading(v,'typed');})()"); pg.click("#barClose"); pg.wait_for_timeout(100)
    pg.goto(PAGE + "?ar"); pg.wait_for_timeout(150)
    check(pg.evaluate("__fm.P.extT") == 5.5 and not pg.evaluate("__fm.P.extK"), "an existing project keeps its own wall thickness")
    check(pg.evaluate("__fm.fmt(__fm.P.rooms[0].walls[0].len)") == "4,27 m", "its 14 ft wall now reads 4,27 m")
    pg.click("#menuBtn"); pg.wait_for_timeout(260); pg.click("[data-tab='proj']"); pg.click("#newProj"); pg.wait_for_timeout(150)
    P = pg.evaluate("__fm.P")
    check(P["extK"] == "h18" and P["intK"] == "h8", "the next new project starts with Argentine walls")
    check(not errs, f"no page errors {errs}")
    b.close()
sys.exit(1 if check.f else 0)
