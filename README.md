# Field Measure

iPad app by 1632 Drafting. Shoot walls with a Bosch GLM laser over Bluetooth, the floor plan draws as you go, export DXF for Revit.

Open https://drafting1632.github.io/field-measure/ in the Bluefy browser (Safari has no Bluetooth).

- `index.html` is the whole app. `sw.js` keeps a copy for working without signal.
- `tests/` checks it in desktop Chrome: `python tests/run_all.py`.
- **Send to Revit** (Export) saves one job file for the whole house. `revit/FieldMeasureImport.cs` builds it in Revit as real walls, doors, windows, rooms, stairs and fixtures on the Existing phase.
- `CLAUDE.md` explains how it is built, the job file, and the importer.
- Projects save on the iPad. Export a project file to back one up.
