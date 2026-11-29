# Field Measure

iPad web app for 1632 Drafting (residential drafting, Richmond VA). The owner
walks a house with a Bosch GLM laser, each shot draws a wall, and the finished
plan goes to Revit. He chose to build this instead of buying magicplan so he
controls it.

- Live: https://drafting1632.github.io/field-measure/ (GitHub Pages, `main`, repo root)
- Opened in the **Bluefy** browser on the iPad. Safari has no Web Bluetooth.
- Current version: **v15**. The version is the text `Field Measure vN` in the menu footer.

## Working with the owner

- He is an engineering student and a Revit drafter, not a web developer. Explain
  in plain words, short answers, engineering analogies. No em dashes.
- He wants the work done, not instructions. Build, test, deploy, then report.
- Be honest about what was only tested on desktop. He tests on the real iPad and laser.
- Every label and message in the app is plain language for someone standing in
  a house holding a laser. No jargon, no long text.

## Files

| File | What it is |
| --- | --- |
| `index.html` | The whole app: CSS, markup and one `<script>` block. No build step. |
| `sw.js` | Service worker. Network first, falls back to the saved copy when there is no signal. |
| `manifest.json`, `icon*.png`, `icon.svg`, `1632-mark.svg` | Home screen icon and brand mark. |
| `tests/` | Playwright tests (Python). Desktop Chrome with a simulated laser. |

## Release steps

1. Change `index.html`. Bump `Field Measure vN` in the footer.
2. `python tests/run_all.py` (needs `pip install playwright` and Chrome; set `CHROME` to its path if it is not found). All checks must pass. Add checks for anything new.
3. Look at the screenshots the tests save (path printed by `tests/common.py`: the temp folder, `fm-shots`). Layout bugs do not show up in assertions.
4. Commit and push to `main`. Pages redeploys in about a minute.
5. Tell the owner to open `...?v=N` so Bluefy does not show the cached copy.

## How the app is built

State is one object `P`, saved to localStorage on every change. **All lengths are inches.**

- Storage: `fieldMeasure.index` (project list), `fieldMeasure.p.<pid>` (one project), `fieldMeasure.cur` (open project). `fieldMeasure.v1` is the old single-project key and is still migrated. Photos live in IndexedDB (`fieldMeasure` db, `photos` store), not in the project.
- `P = {pid, name, denom, auto, extT, intT, floors[], floor, rooms[], stairs[], items[], active}`
- Room: `{id, name, x, y, rot, floor, walls[{len, turn, assumed?}], ops[], closed, ceil, thk, note, photos[]}`
- Opening (`ops`): `{id, type: door|window|open, wall, off, w, h, sill, flip, out}`
- Fixture (`items`): `{id, floor, kind, x, y, rot, run, w, label}`; kinds are in `KINDS`.
- Stair: `{id, floor, x, y, rot, w, run, risers}`

Geometry rules that are easy to break:

- A room is a surveyor's traverse: start heading east, each wall has a length and a turn (+ is right). `geom(r)` closes it with a Bowditch adjustment.
- **Measurements are inside finished face to inside finished face.** Wall thickness grows outward from the room.
- Rooms that touch share one wall. The room measured first owns it, so thickness is never doubled. Closets inside a room are found with `parentOf(r)`.
- A room closed from two shots is assumed to be a rectangle. The copied walls are flagged `assumed` and drawn dashed with `≈`.
- `prims(fid)` turns a floor into drawing primitives (poly, line, arc, dim, text, note, otag). The canvas, the DXF and the plan sheet all draw from it, so a new element type goes there once.
- `act(fn)` is the only way to change `P`: it takes an undo snapshot, runs `fn`, saves and redraws.
- `window.__fm` exposes internals for the tests.

Laser (Bosch GLM, protocol is community reverse engineered):

- Service `02a6c0d0-0451-4000-b000-fb3210111989`, characteristic `02a6c0d1-...`.
- Enable sync by writing `C0 55 02 01 00 1A` **with response**. Written without response, the laser connects but never sends a measurement. This was the hardest bug so far.
- A measurement is `C0 55 10 06 ...` with a float32 LE in metres at byte 7. `C0 11 00 3A` is a heartbeat and must be ignored.
- Remote trigger `C0 56 01 00 1E`: first one turns the laser on, second one measures.
- Bluefy does not render `<details>` content. Do not hide anything inside one.

Brand (1632 Drafting design system): black ink on white, hairline rules, square
corners, no shadows, Arial. The 1632 mark is never recolored (white on dark is
allowed). Blue `#1d4fc3` means selected or active. Green `#3f6b3a` means
connected. Wall fill is `#d3d3d3`.

## Not yet verified on the real iPad

Photos (camera from "+ Photo"), offline reopen in airplane mode, the plan sheet
share sheet, the in-app Shoot button, stairs and floors, and how stacked floors
land in Revit from DXF.

## Next: Send to Revit

Goal in the owner's words: go to the house, measure, and everything falls into
place in Revit. The DXF export only gives lines to trace, so the template's
schedules, tags and area tables stay empty. The agreed plan is to send data
instead of a drawing.

1. **App:** a "Send to Revit" export, one job file per house (JSON), with walls,
   openings, rooms, levels, stairs and fixtures keyed to names that exist in the
   Revit template.
2. **Transfer:** iPad share sheet to a Google Drive folder that is on the desktop PC.
3. **Revit:** an importer that builds real elements on the **Existing** phase.
   First through the Revit MCP add-in (rvt-mcp, Revit 2026, on the desktop PC),
   later as a pyRevit button so it runs without Claude and the remote designer
   can use it too.

What is known about the template (read from the open file on 2026-11-29):

- Title `1632.TEMPLATE -- 11-22-26 BRAND`, Revit 2026.1. pyRevit is installed.
- Its own checklist says: set levels in view `00 - LEVEL MANAGEMENT` (from
  T.O Footing up to Ceiling Level 2); model the existing house in
  `EXISTING FLOOR PLAN - L.1 / L.2` so walls are phase Existing; new work goes
  in `WORKING - L.1 / L.2` and is phase New Construction; dimensions and tags go
  only in the `03 - FOR SHEETS` views.
- Sheets are `PP.00` cover through `PP.08`, including existing + proposed floor
  plans for L.1 and L.2.

Still to read from the template before writing the export: exact wall type
names and thicknesses, exact level names, door and window family and type
names, the room tag family, and whether plumbing fixtures and casework families
are loaded. With rvt-mcp connected this is a few read calls. Do not guess them.

Rules for the importer:

- Place walls with location line **Finish Face: Interior** on the measured
  line, so the field dimensions stay exact whatever the wall type.
- Shared walls are exported once (the app already knows the owner room).
- Level elevations come from the template. The app's ceiling height sets the
  wall top only if the owner wants it; ask before changing template levels.
- Walls flagged `assumed` were copied, not measured. Carry that into Revit
  (a comment parameter is enough) so he knows what to recheck.
- Never run the importer on the template file itself. Start a new project from it.
- Everything goes in one transaction group so one undo removes the import.
