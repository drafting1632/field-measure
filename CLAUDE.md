# Field Measure

iPad web app for 1632 Drafting (residential drafting, Richmond VA). The owner
walks a house with a Bosch GLM laser, each shot draws a wall, and the finished
plan goes to Revit. He chose to build this instead of buying magicplan so he
controls it.

- Live: https://drafting1632.github.io/field-measure/ (GitHub Pages, `main`, repo root)
- Opened in the **Bluefy** browser on the iPad. Safari has no Web Bluetooth.
- Current version: **v20**. The version is the text `Field Measure vN` in the menu footer.

## Working with the owner

- He is an engineering student and a Revit drafter, not a web developer. Explain
  in plain words, short answers, engineering analogies. No em dashes.
- He wants the work done, not instructions. Build, test, deploy, then report.
- Be honest about what was only tested on desktop. He tests on the real iPad and laser.
- Every label and message in the app is plain language for someone standing in
  a house holding a laser. No jargon, no long text.

## Two regions, one app

There is no separate metric build. `REGION` (`us` or `ar`) is a setting of the device, kept in localStorage `fieldMeasure.region`, set from Menu > Project > Units or by opening the page with `?ar` / `?us`. The remote designer in Argentina uses `https://drafting1632.github.io/field-measure/?ar`.

- Lengths are stored in inches in both regions. Only `fmt()`, `fa()` (area), `parseLen()`, `sizeTag()` and the exports look at the region. Never store metric values.
- `ar`: metres from 1 m up and centimetres below, decimal comma, m², rounding step `P.mm` (10, 5 or 1). A typed bare number is metres, from 20 up it is centimetres; for a wall thickness it is always centimetres.
- Wall types: `THK` for the US, `WALLS_AR` for Argentina (key, finished thickness in cm, trade name in Spanish). Five Argentine types are 15 cm, so a wall stores its key next to its thickness: `P.extK`, `P.intK`, `r.thkK`, `w.thkK`, `r.calcThkK`. `kindOf()` mirrors `thkOf()`.
- Openings start at `DEF()` sizes: 80 x 205 cm door, 120 x 110 cm window with a 90 cm sill in Argentina.
- DXF is written in metres in Argentina (`$INSUNITS` 6). The Send to Revit job file stays in inches in both regions, and the Revit importer has no mapping for Argentine wall types yet.
- The interface is English in both regions. Only wall type names are Spanish.

## Files

| File | What it is |
| --- | --- |
| `index.html` | The whole app: CSS, markup and one `<script>` block. No build step. |
| `sw.js` | Service worker. Network first, falls back to the saved copy when there is no signal. |
| `manifest.json`, `icon*.png`, `icon.svg`, `1632-mark.svg` | Home screen icon and brand mark. |
| `tests/` | Playwright tests (Python). Desktop Chrome with a simulated laser. Run on Windows and Linux: the laser mock replaces `navigator.bluetooth` with `Object.defineProperty`, and screenshots go to `SHOTS`. |
| `revit/FieldMeasureImport.cs` | The Revit importer for Send to Revit. Same code as the rvt-mcp module `field_measure_import` on the desktop PC; change both together. |

## Release steps

1. Change `index.html`. Bump `Field Measure vN` in the footer.
2. `python tests/run_all.py` (needs `pip install playwright` and Chrome; set `CHROME` to its path if it is not found). On Windows set `PYTHONUTF8=1` first, or two tests stop on a print the console cannot show. All checks must pass. Add checks for anything new.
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
- The 4th byte of a result is not a fixed `06`. Low 2 bits are the reference edge (2 = back, the factory setting), the upper 6 bits are the function (1 = plain length, 2 = continuous, 63 = failed). Only function 1 becomes a wall. Requiring exactly `06` silently dropped every shot from a laser set to its front edge. The 5th byte holds flags: bit 0 is laser on, other bits are unit settings.
- Older lasers (GLM 50 C, GLM 100 C, PLR) offer service `00005301-0000-0041-5253-534f46540000` instead. `oldLink()` handles two kinds. **Neither is confirmed end to end on real hardware yet.**
  - One characteristic `00004301-...` for both writing and reporting, whole messages. A real GLM 50 C ("Bosch GLM50C x2180", Android Chrome) reported that `00004302` does not exist, so this is tried first when there is no 4302.
  - Two characteristics (write `4301`, notify `4302`) with messages in numbered pieces of up to 19 bytes, first byte `(message number << 4) | pieces left`, each received piece answered with `FF <that byte> 00` (from the open-source pymtprotocol notes for the GLM 100 C).
  - Never hard-code which characteristics exist. List them, write to the writable one, listen to every one that can notify or indicate.
- A service the app does not know must end in a visible message and a disconnect. Web Bluetooth reports a missing service as `NotFoundError`, the same name as closing the device list, so the two must be caught separately.
- Bluefy does not render `<details>` content. Do not hide anything inside one.

Brand (1632 Drafting design system): black ink on white, hairline rules, square
corners, no shadows, Arial. The 1632 mark is never recolored (white on dark is
allowed). Blue `#1d4fc3` means selected or active. Green `#3f6b3a` means
connected. Wall fill is `#d3d3d3`.

## Not yet verified on the real iPad

Photos (camera from "+ Photo"), offline reopen in airplane mode, the plan sheet
share sheet, the in-app Shoot button, stairs and floors, how stacked floors
land in Revit from DXF, the Send to Revit share sheet (v16), and the v20
tidy-up running on the iPad itself (it was run in desktop Chrome on a job the
iPad exported).

## Send to Revit (built in v16, tidy-up added in v20)

Export, Send to Revit saves `<project> - Send to Revit.json` (`revitJob()`):
format `1632-field-measure-revit`, version 3, world inches. It holds `floors`
and `levels` (basements B, B2..; then L1, L2..; L1/L2 map to `T.O F.F LEVEL 1/2`,
B to `BASEMENT FLOOR`), `walls` (measured inside face of the owner room, `out`
= the side it grows to, `thk`, `role` exterior/interior/line, `assumed`, `calc`),
`joins` (corners), `openings` (on the wall piece that holds them: width, height,
sill, kind swing/window/cased, hinge, swingInto, roomSide), `rooms` (point
inside and outside any closet, polygon, net area, ceiling, note), `stairs` and
`fixtures`. Collinear outside walls of neighbouring rooms are merged into one
wall so partitions meet them as a T. `tests/test_revit.py` checks all of it
on the job as shot (`revitJob(true)`).

### The tidy-up (`cleanJob`, v20)

Rooms are shot one at a time, so on a real house they do not land exactly:
two rooms each bring their own copy of the wall between them, a fraction of
an inch apart or a hair off square. Revit refuses overlapping walls, so
`revitJob()` passes the job through `cleanJob(J)` before saving it:

1. Walls less than 1 degree off square are squared, and face lines within 1"
   of each other (also across floors) are put on one line.
2. Walls on one floor that are the same real wall become one wall: same body,
   faces up to 2" apart, or end to end within 14".
3. Two rooms facing each other get one partition of the job's `intThk`. When
   the gap is within 1" of `intThk` the wall sits in the middle and both rooms
   give the same. Otherwise the side with more wall holds and the other room's
   face moves.
4. A run that is a partition for 2' or more and an outside wall for 2' or more
   is split where the crossing wall meets it (L-shaped houses).
5. Walls stack on the floor below, ends run to the crossing walls, corners are
   rebuilt and openings move to the merged wall.

Each tidied wall carries `merged`, `how` and `cleanup` (what moved and by how
much), and the job gets `cleanup: {walls: [before, after], squared, merged,
rehosted, moved, warnings}`, or `{failed}` when the tidy-up could not run (the
job is then saved as shot). A job that is already tidy is never tidied again.
Angled walls and `line` walls pass through untouched, so a house drawn at an
angle is not tidied. A merged partition always takes `intThk`, even where the
real wall is thicker; its `how` note says which side held.
`tests/test_cleanup.py` checks it on a house with drift built in.

The importer (`revit/FieldMeasureImport.cs`, rvt-mcp module
`field_measure_import`): `FMImport.Build(doc, job, opt)` inside one transaction,
then `FMImport.BuildStairs(doc, job, opt, notes)` with no transaction open, all
inside one TransactionGroup. Tested 2026-11-29 on a 2-floor test house in a new
project made from a copy of the BRAND template (Revit cannot start a project
from the template while that file is open). Every wall face landed on the shot
line, doors hinged and swung as shot, room areas matched the app.

What the first real house taught (2-floor house, 14 rooms, imported
2026-12-02; the v20 importer was run on it again in a scratch project):

- **Placement.** The template's sheet views are cropped around one zone of the
  model, and a house built at the app's origin printed cut off. `FMImport.Place`
  now reads every cropped plan, elevation and section that is on a sheet and
  moves the whole house to the middle of the zone they all show (a whole foot
  when that fits). `opt.place`: `"sheets"` (default), `"origin"`, or `[x, y]`
  in inches. The report gives the move as `placedIn`. On the real house: 13'
  east, 24' north, no view cut off. It does not touch the 3D views on the
  cover or the layout of the bracing sheets; check those by eye.
- **Existing stairs.** Revit refuses a run narrower, shallower or steeper than
  its stair type allows. Such a stair now gets the type `Existing Stair - Field
  Measure` (`opt.existingStairType`), a copy of the closest type with those
  limits relaxed. A stair that still fails adds a note and the import goes on.
- **Fixtures** that are not hosted on a wall are set to offset 0 from their
  level. Revit had lifted them a full floor height.
- **Tidy-up notes.** The report says how many walls were merged and squared
  and which room faces moved 1/4" or more. Each tidied wall has the detail in
  its Comments. A job from before v20 (no `cleanup`) gets a note to export it
  again.
- 0 Revit warnings, 27 walls from 42 as shot, 14 rooms, 33 openings.

Defaults, each overridable in `opt`: outside 2x4 `Exterior - Vinyl Siding on
3.5" Wood Stud`, 2x6 `Exterior - Wood Shingle on Wood Stud`, block `Generic -
8" Masonry`; interior = closest partition type; window sill 36" and head 80"
when not shot; wall tops at the template ceiling levels (`wallTopFromCeiling`
uses the shot ceiling instead); room names upper case; fixtures per the
`FixtureDefaults` table; field notes are listed, not placed. Still to do: the
pyRevit button, and door kinds (pocket, bifold, sliding) in the app, which the
importer already handles.

### Background (the plan as agreed)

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

The wall types, levels, door and window families, room tag and fixture
families used above were read from the template on 2026-11-29. Read them again
before changing the defaults; do not guess them. Several door and window type
names do not match their real sizes, so the importer matches by Width and Height.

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
