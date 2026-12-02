"""Lasers other than the owner's GLM 50-27 CG: other reference edges, other modes, the older Bosch Bluetooth service, unknown lasers."""
import sys, struct, json
from playwright.sync_api import sync_playwright

from common import PAGE, SHOTS, launch

SVC, SVC2 = "02a6c0d0-0451-4000-b000-fb3210111989", "00005301-0000-0041-5253-534f46540000"
TX2, RX2 = "00004301-0000-0041-5253-534f46540000", "00004302-0000-0041-5253-534f46540000"

def crc8(data):
    c = 0xAA
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ 0xA6) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c

def frame(mode, flags, metres, counter=1):
    f = bytes([0xC0, 0x55, 0x10, mode, flags, counter, 0]) + struct.pack("<f", metres) + bytes(8)
    return list(f + bytes([crc8(f)]))

# kind: 'new' = the usual service, 'old' = older service with separate write and listen channels,
# 'old1' = older service with one channel for both (what a real GLM 50 C reported), 'none' = neither
MOCK = """
(() => {
  const KIND = %KIND%, NAME = %NAME%;
  const nf = () => { const e = new Error('No Services matching UUID found in Device.'); e.name = 'NotFoundError'; return e; };
  window.__writes = []; window.__disc = 0; window.__asked = 0;
  const mk = (uuid, props) => { const L = []; const c = { uuid, properties: props, addEventListener: (t, f) => L.push(f), startNotifications: async () => c,
      writeValueWithResponse: async v => { window.__writes.push(Array.from(new Uint8Array(v.buffer || v))); },
      emit: arr => { const value = new DataView(new Uint8Array(arr).buffer); L.forEach(f => f({ target: { value, uuid } })); } }; return c; };
  const ch = mk('02a6c0d1-0451-4000-b000-fb3210111989', { indicate: true, write: true });
  const tx = mk('%TX2%', { write: true }), rx = mk('%RX2%', { notify: true });
  const one = mk('%TX2%', { write: true, indicate: true });
  window.__emit = arr => (KIND === 'old' ? rx : KIND === 'old1' ? one : ch).emit(arr);
  const svcNew = { getCharacteristic: async () => ch, getCharacteristics: async () => [ch] };
  const svcOld = { getCharacteristic: async u => u === '%TX2%' ? tx : rx, getCharacteristics: async () => [tx, rx] };
  const svcOld1 = { getCharacteristic: async u => { if (u === '%TX2%') return one; throw nf(); }, getCharacteristics: async () => [one] };
  const gatt = { connected: false, disconnect() { gatt.connected = false; window.__disc++; },
    connect: async () => { gatt.connected = true; return { getPrimaryService: async u => {
      if (u === '%SVC%' && KIND === 'new') return svcNew;
      if (u === '%SVC2%' && KIND === 'old') return svcOld;
      if (u === '%SVC2%' && KIND === 'old1') return svcOld1;
      throw nf(); } }; } };
  const dev = { name: NAME, addEventListener() {}, gatt };
  Object.defineProperty(navigator, "bluetooth", { configurable: true, value: { requestDevice: async opts => { window.__opts = opts; window.__asked++; return dev; } } });
})();
""".replace("%SVC%", SVC).replace("%SVC2%", SVC2).replace("%TX2%", TX2).replace("%RX2%", RX2)

def check(c, m):
    print(("PASS " if c else "FAIL ") + m); check.f = check.f or not c
check.f = False

def page(b, kind, name):
    pg = b.new_page(viewport={"width": 1180, "height": 820})
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.add_init_script(MOCK.replace("%KIND%", json.dumps(kind)).replace("%NAME%", json.dumps(name)))
    pg.goto(PAGE); pg.evaluate("localStorage.clear()"); pg.reload(); pg.wait_for_timeout(100)
    return pg, errs

with sync_playwright() as p:
    b = launch(p)

    # ---------- reading the mode byte ----------
    pg, errs = page(b, "new", "GLM 50-27 CG")
    def val(mode, flags=0x08, m=3.048):
        return pg.evaluate(f"__fm.parsePacket(new Uint8Array({frame(mode, flags, m)}))")
    got = [val(x) for x in (0x04, 0x05, 0x06, 0x07)]
    check(all(g is not None and abs(g - 120) < .01 for g in got), f"a plain length reads from any reference edge (front, tripod, back, pin): {got}")
    check([val(0x02, m=0.0), val(0x0A), val(0xFE, m=0.0), val(0x0E)] == [None] * 4, "status, continuous, failed and area messages are not walls")
    f = pg.evaluate(f"__fm.frame(new Uint8Array({frame(0x06, 0x09, 1.0)}))")
    check(f["laser"] is True and f["edge"] == 2 and f["fn"] == 1, f"laser-on is read from one bit, so unit settings do not hide it {f}")
    check(pg.evaluate("__fm.crc8(new Uint8Array([0xC0,0x55,0x02,0x01,0x00]))") == 0x1A, "checksum matches the known sync command")

    pg.click("#connect"); pg.wait_for_timeout(900)
    check("connected" in pg.inner_text("#btText"), "usual laser still connects: " + pg.inner_text("#btText"))
    o = pg.evaluate("window.__opts")
    check(SVC in o["optionalServices"] and SVC2 in o["optionalServices"], "asks the browser for both Bosch services")
    # front-edge reading: wall is drawn, and the app says so once
    pg.evaluate(f"__emit({frame(0x04, 0x08, 3.048)})"); pg.wait_for_timeout(1100)
    check(len(pg.evaluate("__fm.P.rooms[0].walls")) == 1, "a laser set to its front edge still draws the wall")
    check("back edge" in pg.inner_text("#toast"), "and the app points out the reference setting: " + pg.inner_text("#toast"))
    # continuous mode: nothing drawn, plain-language hint
    pg.wait_for_timeout(2400)
    pg.evaluate(f"__emit({frame(0x0A, 0x08, 2.0)})"); pg.wait_for_timeout(80)
    check(len(pg.evaluate("__fm.P.rooms[0].walls")) == 1 and "plain length" in pg.inner_text("#toast"), "continuous mode adds no walls and says why: " + pg.inner_text("#toast"))
    check(not errs, f"no page errors {errs}")
    pg.close()

    # ---------- older Bosch service (GLM 50 C) ----------
    pg, errs = page(b, "old", "Bosch GLM50C x2180")
    pg.click("#connect"); pg.wait_for_timeout(1900)
    check("GLM50C" in pg.inner_text("#btText") and "connected" in pg.inner_text("#btText"), "GLM 50 C on the older service connects: " + pg.inner_text("#btText"))
    w = pg.evaluate("window.__writes")
    check(w[0] == [0x00, 0xC0, 0x55, 0x02, 0x01, 0x00, 0x1A], f"sync is sent as a numbered piece {w[0]}")
    check(w[1] == [0xC0, 0x55, 0x02, 0x01, 0x00, 0x1A], "the laser was silent, so sync is repeated the plain way")
    # a result arrives in two numbered pieces: 19 bytes, then the last byte
    fr = frame(0x06, 0x08, 2.54, counter=7)
    pg.evaluate(f"__emit({[0x31] + fr[:19]})"); pg.wait_for_timeout(40)
    check(len(pg.evaluate("__fm.P.rooms[0].walls")) == 0, "half a message draws nothing yet")
    pg.evaluate(f"__emit({[0x30] + fr[19:]})"); pg.wait_for_timeout(80)
    walls = pg.evaluate("__fm.P.rooms[0].walls")
    check(len(walls) == 1 and abs(walls[0]["len"] - 100) < .01, f"the rebuilt message draws a 100 inch wall {[x['len'] for x in walls]}")
    acks = [x for x in pg.evaluate("window.__writes") if x[0] == 0xFF]
    check(acks == [[0xFF, 0x31, 0], [0xFF, 0x30, 0]], f"each piece is acknowledged {acks}")
    # Shoot goes out numbered, with the next message number
    n = len(pg.evaluate("window.__writes")); pg.wait_for_timeout(1100)
    pg.click("#shootBtn"); pg.wait_for_timeout(1900)
    sent = pg.evaluate("window.__writes")[n:]
    check(len(sent) == 2 and all(x[1:] == [0xC0, 0x56, 0x01, 0x00, 0x1E] for x in sent) and sent[0][0] == 0x10, f"Shoot sends the trigger in numbered pieces {sent}")
    pg.screenshot(path=SHOTS + "/v17-old-laser.png")
    check(not errs, f"no page errors {errs}")
    pg.close()

    # ---------- older service with a single channel, whole messages (Julieta's GLM 50 C) ----------
    pg, errs = page(b, "old1", "Bosch GLM50C x2180")
    pg.click("#connect"); pg.wait_for_timeout(700)
    w = pg.evaluate("window.__writes")
    check(w == [[0xC0, 0x55, 0x02, 0x01, 0x00, 0x1A]], f"one-channel GLM 50 C: sync goes out as a whole message first {w}")
    reply = [0x00, 0x10] + frame(0x02, 0x08, 0.0)[3:19]; reply.append(crc8(bytes(reply)))
    pg.evaluate(f"__emit({reply})"); pg.wait_for_timeout(900)
    check("GLM50C" in pg.inner_text("#btText") and "connected" in pg.inner_text("#btText"), "it connects: " + pg.inner_text("#btText"))
    check(pg.evaluate("window.__writes") == w, "the laser's reply is not answered with stray bytes, and no second sync is needed")
    pg.evaluate(f"__emit({frame(0x06, 0x08, 2.54)})"); pg.wait_for_timeout(1100)
    fr = frame(0x06, 0x08, 5.08, counter=2)
    pg.evaluate(f"__emit({fr[:12]})"); pg.wait_for_timeout(30); pg.evaluate(f"__emit({fr[12:]})"); pg.wait_for_timeout(80)
    walls = [round(x["len"]) for x in pg.evaluate("__fm.P.rooms[0].walls")]
    check(walls == [100, 200], f"shots draw walls, also when Bluetooth splits a message in two {walls}")
    pg.wait_for_timeout(1100); n = len(pg.evaluate("window.__writes"))
    pg.click("#shootBtn"); pg.wait_for_timeout(1900)
    sent = pg.evaluate("window.__writes")[n:]
    check(sent == [[0xC0, 0x56, 0x01, 0x00, 0x1E]] * 2, f"Shoot sends the trigger as whole messages {sent}")
    pg.click("#menuBtn"); pg.wait_for_timeout(260); pg.click("[data-tab='proj']"); pg.wait_for_timeout(60)
    lg = pg.inner_text("#diagLog")
    check("char 4301 indicate write" in lg and "listening on 4301" in lg, "the log shows the channel it found")
    check(not errs, f"no page errors {errs}")
    pg.close()

    # a one-channel laser that stays silent gets the numbered way as a second try
    pg, errs = page(b, "old1", "Bosch GLM50C x2180")
    pg.click("#connect"); pg.wait_for_timeout(2300)
    w = pg.evaluate("window.__writes")
    check(w == [[0xC0, 0x55, 0x02, 0x01, 0x00, 0x1A], [0x00, 0xC0, 0x55, 0x02, 0x01, 0x00, 0x1A]] and "connected" in pg.inner_text("#btText"), f"silent laser: both ways are tried, then it waits for shots {w}")
    pg.evaluate(f"__emit({frame(0x06, 0x08, 2.54)})"); pg.wait_for_timeout(80)
    check(len(pg.evaluate("__fm.P.rooms[0].walls")) == 1, "and a shot still draws")
    check(not errs, f"no page errors {errs}")
    pg.close()

    # ---------- a laser the app does not know ----------
    pg, errs = page(b, "none", "Bosch GLM50C x2180")
    pg.click("#connect"); pg.wait_for_timeout(500)
    check(pg.inner_text("#btText") == "Connect laser", "unknown laser: the button goes back to Connect laser")
    note = pg.inner_text("#btNote")
    check("GLM50C" in note and "Copy log" in note, "and the app says what happened: " + note)
    check(pg.evaluate("window.__disc") == 1, "it lets go of the laser instead of staying half connected")
    pg.click("#connect"); pg.wait_for_timeout(300)
    check(pg.evaluate("window.__asked") == 2 and not pg.evaluate("document.getElementById('ask').classList.contains('open')"), "tapping Connect again tries again (no Disconnect question)")
    pg.click("#menuBtn"); pg.wait_for_timeout(260); pg.click("[data-tab='proj']"); pg.wait_for_timeout(60)
    lg = pg.inner_text("#diagLog")
    check("picked Bosch GLM50C x2180" in lg and "connect failed" in lg, "the log records which laser and why")
    pg.screenshot(path=SHOTS + "/v17-unknown-laser.png")
    check(not errs, f"no page errors {errs}")
    b.close()
sys.exit(1 if check.f else 0)
