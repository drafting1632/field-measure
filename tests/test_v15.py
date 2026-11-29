"""v15: projects, opening details, room card, fixtures, summary, plan sheet, dimension tap, redo, help."""
import sys, json, base64
from playwright.sync_api import sync_playwright
from common import PAGE, SHOTS, launch
def check(c, m):
    print(("PASS " if c else "FAIL ") + m); check.f = check.f or not c
check.f = False
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
with sync_playwright() as p:
    b = launch(p)
    pg = b.new_page(viewport={"width": 1180, "height": 820}, device_scale_factor=2)
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(PAGE); pg.evaluate("localStorage.clear()"); pg.reload(); pg.wait_for_timeout(100)
    rcf = lambda: pg.evaluate("(()=>{const r=document.getElementById('cv').getBoundingClientRect();return [r.left,r.top]})()")
    def scr(x, y):
        rc = rcf(); q = pg.evaluate(f"__fm.sc([{x},{y}])"); return rc[0] + q[0], rc[1] + q[1]

    # --- closing a room opens its card; name chips, ceiling, note
    pg.evaluate("(()=>{for(const v of [168,144]) __fm.reading(v,'typed');})()"); pg.click("#barClose"); pg.wait_for_timeout(80)
    check(pg.is_visible("#roomEdit"), "closing a room opens its card")
    pg.click("#rPre [data-rn='Kitchen']"); pg.wait_for_timeout(40)
    check(pg.evaluate("__fm.P.rooms[0].name") == "Kitchen", "name chip names the room")
    pg.click("#f-ceil"); pg.evaluate("__fm.reading(96,'typed')"); pg.wait_for_timeout(40)
    pg.fill("#rNote", "Soffit over the sink"); pg.dispatch_event("#rNote", "change"); pg.wait_for_timeout(40)
    r = pg.evaluate("__fm.P.rooms[0]")
    check(r["ceil"] == 96 and r["note"] == "Soffit over the sink", "ceiling and note saved on the room")

    # --- photo
    pg.set_input_files("#rPhotoIn", {"name": "a.png", "mimeType": "image/png", "buffer": PNG}); pg.wait_for_timeout(500)
    check(len(pg.evaluate("__fm.P.rooms[0].photos")) == 1 and pg.locator("#rPhotos img").count() == 1, "photo saved and thumbnail shown")
    pg.click("#rPhotos button"); pg.wait_for_timeout(150)
    check(pg.evaluate("document.getElementById('viewer').classList.contains('open')") and pg.get_attribute("#viewImg", "src").startswith("blob:"), "tapping the thumbnail opens the photo")
    pg.click("#viewClose"); pg.wait_for_timeout(40)
    pg.reload(); pg.wait_for_timeout(200)
    check(len(pg.evaluate("__fm.P.rooms[0].photos")) == 1, "photo is still attached after reopening the app")

    # --- second room: duplicate name is numbered, ceiling can be copied
    pg.evaluate("document.getElementById('insp').hidden||document.getElementById('inspClose').click()")
    pg.click("#menuBtn"); pg.click("#addRoom"); pg.wait_for_timeout(60)
    pg.evaluate("document.getElementById('drawer').classList.contains('open')&&document.getElementById('menuClose').click()")
    pg.evaluate("(()=>{for(const v of [120,96]) __fm.reading(v,'typed');})()"); pg.click("#barClose"); pg.wait_for_timeout(80)
    pg.click("#rPre [data-rn='Kitchen']"); pg.wait_for_timeout(40)
    check(pg.evaluate("__fm.P.rooms[1].name") == "Kitchen 2", "second Kitchen becomes Kitchen 2")
    check(pg.is_visible("#ceilSame") and "8'" in pg.inner_text("#ceilSame"), "offers the previous ceiling: " + pg.inner_text("#ceilSame"))
    pg.click("#ceilSame"); pg.wait_for_timeout(40)
    check(pg.evaluate("__fm.P.rooms[1].ceil") == 96, "one tap copies the ceiling height")
    pg.click("#rPre [data-rn='Bath']"); pg.wait_for_timeout(40)

    # --- summary
    sm = pg.evaluate("__fm.summary()")
    check(len(sm) == 1 and sm[0]["n"] == 2 and abs(sm[0]["area"] - (168*144 + 120*96)/144) < .5, f"summary adds up both rooms {sm}")
    pg.click("#menuBtn"); pg.click("[data-tab='proj']"); pg.wait_for_timeout(60)
    check("248 sf" in pg.inner_text("#summary"), "summary shows in the menu: " + pg.inner_text("#summary").replace("\n", " | "))
    pg.screenshot(path=SHOTS + "/v15-menu.png")
    pg.click("[data-tab='help']"); pg.wait_for_timeout(40)
    check(pg.is_visible("#tab-help") and len(pg.inner_text("#tab-help")) > 200, "help tab opens")
    pg.screenshot(path=SHOTS + "/v15-help.png")
    pg.click("#menuClose"); pg.wait_for_timeout(60)

    # --- openings: type, presets, height, sill, tag
    pg.evaluate("(()=>{const P=__fm.P;P.active=P.rooms[0].id})()")
    pg.click("#fit"); pg.wait_for_timeout(60)
    x, y = scr(84, 0); pg.mouse.click(x, y + 2); pg.wait_for_timeout(80)
    check(pg.is_visible("#wallEdit"), "tapping a wall opens the wall card")
    pg.click("#addDoor"); pg.wait_for_timeout(60)
    check(pg.is_visible("#opEdit") and "3068" in pg.inner_text("#opTitle"), "door card shows its size tag: " + pg.inner_text("#opTitle"))
    pg.click("#opPre [data-pw='32']"); pg.wait_for_timeout(40)
    o = pg.evaluate("__fm.P.rooms[0].ops[0]")
    check(o["w"] == 32 and o["h"] == 80, "width chip sets 2'-8\"")
    pg.click("#f-oh"); pg.evaluate("__fm.reading(84,'typed')"); pg.wait_for_timeout(40)
    check(pg.evaluate("__fm.P.rooms[0].ops[0].h") == 84 and len(pg.evaluate("__fm.P.rooms[0].walls")) == 4, "height set by a shot, no wall added")
    check(not pg.is_visible("#f-os"), "no sill field on a door")
    pg.click("#tyWin"); pg.wait_for_timeout(40); o = pg.evaluate("__fm.P.rooms[0].ops[0]")
    check(o["type"] == "window" and o["h"] == 48 and o["sill"] == 36 and pg.is_visible("#f-os"), f"switching to window gives window defaults {o['h']}/{o['sill']}")
    pg.click("#f-os"); pg.evaluate("__fm.reading(30,'typed')"); pg.wait_for_timeout(40)
    check(pg.evaluate("__fm.P.rooms[0].ops[0].sill") == 30, "sill set by a shot")
    pg.click("#tyOpen"); pg.wait_for_timeout(40)
    pr = pg.evaluate("__fm.prims().filter(q=>q.L==='OPENINGS').map(q=>q.t+(q.dash?'-dash':'')+(q.txt?':'+q.txt:''))")
    check(any(q.startswith("otag:CO 28") for q in pr) and "line-dash" in pr, f"cased opening draws dashed with a CO tag {pr}")
    dx = pg.evaluate("__fm.dxf()"); cs = pg.evaluate("__fm.csv()")
    check("OPENINGS" in dx and "CO 28" in dx, "DXF carries the opening and its tag")
    check("opening 28" in cs and "Soffit over the sink" in cs, "CSV carries opening size and the room note")
    pg.click("#tyDoor"); pg.wait_for_timeout(40)
    pg.click("#inspClose"); pg.wait_for_timeout(40)

    # --- fixtures: drag a toilet against the left wall
    pg.click("#moreBtn"); pg.wait_for_timeout(80)
    check(pg.is_visible("#tray") and pg.locator("#trayG button").count() >= 14, "More opens the tray of things to place")
    pg.screenshot(path=SHOTS + "/v15-tray.png")
    bb = pg.locator("#trayG [data-kind='toilet']").bounding_box()
    tx, ty = scr(16, -70)
    pg.mouse.move(bb["x"] + 10, bb["y"] + 10); pg.mouse.down()
    for k in range(1, 13): pg.mouse.move(bb["x"] + 10 + (tx - bb["x"] - 10) * k / 12, bb["y"] + 10 + (ty - bb["y"] - 10) * k / 12)
    pg.mouse.up(); pg.wait_for_timeout(80)
    it = pg.evaluate("__fm.P.items")
    check(len(it) == 1 and it[0]["kind"] == "toilet", "toilet dropped on the plan")
    back = pg.evaluate("(()=>{const i=__fm.P.items[0],a=i.rot*Math.PI/180;return [i.x-(-Math.sin(a))*0,i.x,i.y,i.rot]})()")
    # depth 28: with its back on the west wall (x=0) the centre is 14 off it
    check(abs(it[0]["x"] - 14) < .6, f"it turned its back to the nearest wall and sits against it: x={it[0]['x']} rot={it[0]['rot']}")
    check(pg.is_visible("#itemEdit") and "Toilet" in pg.inner_text("#opTitle") and not pg.is_visible("#tray"), "fixture card opens and the tray closes")
    pg.fill("#iLabel", "WC 1"); pg.dispatch_event("#iLabel", "change"); pg.wait_for_timeout(40)
    pg.click("#f-iw"); pg.evaluate("__fm.reading(22,'typed')"); pg.wait_for_timeout(40)
    it = pg.evaluate("__fm.P.items[0]")
    check(it["label"] == "WC 1" and it["run"] == 22, "label and width edited")
    dx = pg.evaluate("__fm.dxf()"); cs = pg.evaluate("__fm.csv()")
    check("FIXTURES" in dx and "WC 1" in dx and "Toilet" in cs, "fixture is in the DXF and CSV")
    pg.click("#inspClose"); pg.wait_for_timeout(40)
    # tap = add at centre
    pg.click("#moreBtn"); pg.click("#trayG [data-kind='note']"); pg.wait_for_timeout(80)
    check(len(pg.evaluate("__fm.P.items")) == 2 and pg.is_visible("#itemEdit") and not pg.is_visible("#f-iw"), "tapping Note adds one (no size fields)")
    pg.click("#iDel"); pg.wait_for_timeout(40)
    check(len(pg.evaluate("__fm.P.items")) == 1, "delete removes it")

    # --- undo / redo
    check(not pg.is_visible("#redo"), "no Redo until something is undone")
    pg.click("#undo"); pg.wait_for_timeout(40)
    check(len(pg.evaluate("__fm.P.items")) == 2 and pg.is_visible("#redo"), "Undo brings the note back and Redo appears")
    pg.click("#redo"); pg.wait_for_timeout(40)
    check(len(pg.evaluate("__fm.P.items")) == 1 and not pg.is_visible("#redo"), "Redo deletes it again")

    # --- tap a dimension to edit that wall
    pg.evaluate("document.getElementById('insp').hidden||document.getElementById('inspClose').click()"); pg.click("#fit"); pg.wait_for_timeout(80)
    dh = pg.evaluate("__fm.dimHits"); rid = pg.evaluate("__fm.P.rooms[0].id")
    d = [q for q in dh if q["room"] == rid and q["seg"] == 1][0]; rc = rcf()
    pg.mouse.click(rc[0] + (d["x0"] + d["x1"]) / 2, rc[1] + (d["y0"] + d["y1"]) / 2); pg.wait_for_timeout(80)
    check(pg.is_visible("#wallEdit") and pg.evaluate("document.activeElement.id") == "wLen", "tapping a dimension opens that wall with the length ready to type")
    pg.screenshot(path=SHOTS + "/v15-plan.png")
    pg.evaluate("document.activeElement.blur()"); pg.click("#inspClose"); pg.wait_for_timeout(40)

    # --- plan sheet
    info = pg.evaluate("(()=>{const before=[__fm.V.s,__fm.V.ox,__fm.V.oy];const c=__fm.planSheet();const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;let dark=0;for(let i=0;i<d.length;i+=4*97)if(d[i]<80)dark++;window.__sheet=c.toDataURL('image/png');return [c.width,c.height,dark,JSON.stringify(before)===JSON.stringify([__fm.V.s,__fm.V.ox,__fm.V.oy])]})()")
    check(info[0] == 2200 and info[1] == 1700 and info[2] > 300 and info[3], f"plan sheet renders and leaves the screen view alone {info}")
    open(SHOTS + "/v15-sheet.png", "wb").write(base64.b64decode(pg.evaluate("__sheet").split(",")[1]))

    # --- projects
    pg.click("#menuBtn"); pg.click("[data-tab='proj']"); pg.wait_for_timeout(60)
    pid1 = pg.evaluate("__fm.P.pid")
    pg.evaluate("(()=>{const e=document.getElementById('pname');e.value='Smith house';e.dispatchEvent(new Event('change',{bubbles:true}));e.dispatchEvent(new Event('input',{bubbles:true}))})()"); pg.wait_for_timeout(60)
    pg.click("#newProj"); pg.wait_for_timeout(120)
    st = pg.evaluate("[__fm.P.pid, __fm.P.rooms.filter(r=>r.walls.length).length, __fm.index().length]")
    check(st[0] != pid1 and st[1] == 0 and st[2] == 2, f"New project starts empty and the old one is kept {st[1:]}")
    pg.evaluate("__fm.reading(60,'typed')"); pg.wait_for_timeout(40)
    pg.evaluate("document.getElementById('drawer').classList.contains('open')||document.getElementById('menuBtn').click()"); pg.click("[data-tab='proj']"); pg.wait_for_timeout(60)
    names = pg.eval_on_selector_all("#projects li b", "e=>e.map(x=>x.textContent)")
    check("Smith house" in names and len(names) == 2, f"both projects are listed {names}")
    pg.click(f"#projects .pj[data-proj='{pid1}']"); pg.wait_for_timeout(150)
    st = pg.evaluate("[__fm.P.pid, __fm.P.name, __fm.P.rooms.length, __fm.P.items.length]")
    check(st == [pid1, "Smith house", 2, 1], f"opening the first project brings everything back {st}")
    pg.reload(); pg.wait_for_timeout(150)
    check(pg.evaluate("__fm.P.pid") == pid1, "the app reopens on the project you were in")
    pg.click("#menuBtn"); pg.click("[data-tab='proj']"); pg.wait_for_timeout(60)
    pg.click("#dupProj"); pg.wait_for_timeout(100)
    st = pg.evaluate("[__fm.P.name, __fm.index().length, __fm.P.rooms[0].photos.length]")
    check(st == ["Smith house copy", 3, 0], f"Duplicate makes a copy {st}")
    cp = pg.evaluate("__fm.P.pid")
    pg.click(f"#projects [data-pdel='{cp}']"); pg.wait_for_timeout(60)
    check(pg.evaluate("document.getElementById('ask').classList.contains('open')"), "deleting a project asks first")
    pg.click("#askYes"); pg.wait_for_timeout(150)
    st = pg.evaluate("[__fm.index().length, __fm.index().some(x=>x.id===__fm.P.pid)]")
    check(st == [2, True], f"deleted, and another project is open {st}")
    check(not errs, f"no page errors {errs}")
    b.close()
sys.exit(1 if check.f else 0)
