"""A closet drawn on its own, then dragged into a bedroom corner."""
import sys
from playwright.sync_api import sync_playwright
from common import PAGE, SHOTS, launch
def check(c, m):
    print(("PASS " if c else "FAIL ") + m); check.f = check.f or not c
check.f = False
with sync_playwright() as p:
    b = launch(p)
    pg = b.new_page(viewport={"width": 1180, "height": 820}, device_scale_factor=2)
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(PAGE); pg.evaluate("localStorage.clear()"); pg.reload()
    pg.evaluate("(()=>{for(const v of [144,144]) __fm.reading(v,'typed');})()"); pg.click("#barClose")   # bedroom 12x12
    pg.click("#barClose")                                                                              # new room
    pg.evaluate("(()=>{for(const v of [60,24]) __fm.reading(v,'typed');})()"); pg.click("#barClose")     # closet 5' x 2'
    check(pg.evaluate("__fm.thkOf(__fm.P.rooms[1],2)") == 5.5, "closet on its own has exterior walls")
    pg.evaluate("(()=>{const r=__fm.P.rooms[1];r.x=81;r.y=-2})()")  # inside the bedroom, 3\" and 2\" off the NE corner
    pg.click("#fit"); pg.wait_for_timeout(50)
    rc = pg.evaluate("(()=>{const r=document.getElementById('cv').getBoundingClientRect();return [r.left,r.top]})()")
    c = pg.evaluate("__fm.sc(__fm.toW(__fm.P.rooms[1],[30,-12]))"); x, y = rc[0] + c[0], rc[1] + c[1]
    pg.mouse.move(x, y); pg.mouse.down()
    for k in range(1, 6): pg.mouse.move(x + k, y)
    pg.mouse.up(); pg.wait_for_timeout(50)
    pos = pg.evaluate("[__fm.P.rooms[1].x,__fm.P.rooms[1].y,__fm.P.active===__fm.P.rooms[1].id]")
    check(abs(pos[0] - 84) < .01 and abs(pos[1]) < .01 and pos[2], f"closet picked inside the bedroom and snapped into the corner at (84, 0): {pos}")
    check("inside" in pg.inner_text("#toast"), "toast: " + pg.inner_text("#toast"))
    info = pg.evaluate("""(()=>{const RW=__fm.allWalls(),C=RW[1];return {cov:C.S.map(w=>w.cover.length),t:C.S.map(w=>w.t),
      bands:__fm.prims().filter(q=>q.t==='poly'&&q.r===__fm.P.rooms[1]).map(q=>q.sg.i)}})()""")
    check(info["cov"] == [1, 1, 0, 0], f"closet's top and right walls are the bedroom's walls {info['cov']}")
    check(info["t"][2] == 4.5 and info["t"][3] == 4.5, f"closet's free walls are interior partitions {info['t']}")
    check(sorted(set(info["bands"])) == [2, 3], f"closet draws bands only for its partitions {info['bands']}")
    # tap the closet's name: the room card opens; rename it
    c = pg.evaluate("__fm.sc(__fm.toW(__fm.P.rooms[1],[30,-12]))"); pg.mouse.click(rc[0] + c[0], rc[1] + c[1]); pg.wait_for_timeout(60)
    check(pg.is_visible("#roomEdit"), "tapping a room's name opens its card")
    pg.fill("#rname", "Closet"); pg.press("#rname", "Enter"); pg.wait_for_timeout(60)
    check(pg.evaluate("__fm.P.rooms[1].name") == "Closet", "renamed from the card")
    # Turn cycles right -> left -> straight
    pg.click("#inspClose"); pg.click("#barClose")  # new room
    pg.evaluate("__fm.reading(100,'typed')")
    seq = []
    for k in range(3): pg.click("#turnBtn"); seq.append(pg.inner_text("#turnBtn").split("\n")[-1])
    check(seq == ["Left", "Straight", "Right"], f"Turn cycles {seq}")
    check(pg.evaluate("document.getElementById('drawer').getBoundingClientRect().left>=innerWidth-1"), "menu stays off screen until ☰ is tapped")
    label = pg.evaluate("__fm.prims().filter(q=>q.t==='text'&&q.r===__fm.P.rooms[0])[0].txt")
    check("131 sf net" in label, "bedroom shows net area: " + label)
    pg.click("#fit"); pg.wait_for_timeout(80)
    drawn = pg.evaluate("""(()=>{const T=[],f=CanvasRenderingContext2D.prototype.fillText;CanvasRenderingContext2D.prototype.fillText=function(t,...a){T.push(t);return f.call(this,t,...a)};document.getElementById('fit').click();CanvasRenderingContext2D.prototype.fillText=f;return T})()""")
    check(any("131 sf net" in t for t in drawn), "room name is actually drawn on screen")
    pg.screenshot(path="/home/claude/tests/closet.png")
    # an unfinished room exists (1 wall). Open the bedroom card, close it: measuring goes back to the unfinished room
    pg.evaluate("document.getElementById('fit').click()"); pg.wait_for_timeout(60)
    h = pg.evaluate("__fm.labelHits.find(h=>h.r.id===__fm.P.rooms[0].id)")
    pg.mouse.click(rc[0] + (h["x0"] + h["x1"]) / 2, rc[1] + (h["y0"] + h["y1"]) / 2); pg.wait_for_timeout(60)
    check(pg.evaluate("__fm.P.active===__fm.P.rooms[0].id") and "Close the card" in pg.inner_text("#target"), "card open on a closed room: " + pg.inner_text("#target"))
    pg.evaluate("__fm.reading(50,'typed')"); pg.wait_for_timeout(60)
    r3 = pg.evaluate("[__fm.P.active===__fm.P.rooms[2].id,__fm.P.rooms[2].walls.length,__fm.P.rooms[0].walls.length]")
    check(r3 == [True, 2, 4], f"a shot goes to the unfinished room, not the closed one {r3}")
    check(pg.is_hidden("#insp"), "the card closes when measuring resumes")
    check(not errs, "no script errors " + str(errs))
    b.close()
sys.exit(1 if check.f else 0)
