// 16-32 Drafting - Field Measure "Send to Revit" importer. Saved in rvt-mcp as module "field_measure_import".
// Reads the job file the app exports (format 1632-field-measure-revit, world inches) and builds real elements
// on the Existing phase. Never run it on the template itself: start a new project from the template.
//
//   using (var tg = new TransactionGroup(doc, "Field Measure import")) {   // one undo removes the whole import
//     tg.Start();
//     using (var t = new Transaction(doc, "Field Measure import")) { t.Start(); rep = FMImport.Build(doc, job, opt); t.Commit(); }
//     var st = FMImport.BuildStairs(doc, job, opt);   // NO transaction open: stairs need their own edit scope
//     tg.Assimilate();
//   }
//
// Build: walls by the measured inside face (location line Finish Face: Interior), corner joins, doors, windows,
// cased openings, room separation lines, fixtures, rooms and room tags. Walls the app copied instead of measured
// get a Comments note so they can be rechecked. It never saves the model.
using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.DB.Structure;
using Newtonsoft.Json.Linq;

public static class FMImport
{
    const double IN = 1.0 / 12.0;

    static string S(JToken o, string k, string d) { var t = o?[k]; return t == null || t.Type == JTokenType.Null ? d : (string)t; }
    static double? D(JToken o, string k) { var t = o?[k]; return t == null || t.Type == JTokenType.Null ? (double?)null : (double)t; }
    static bool B(JToken o, string k) { var t = o?[k]; return t != null && t.Type == JTokenType.Boolean && (bool)t; }
    static XYZ P2(JToken t, double z) { return new XYZ((double)t[0] * IN, (double)t[1] * IN, z); }
    static XYZ V2(JToken t) { return new XYZ((double)t[0], (double)t[1], 0).Normalize(); }
    static double Dist2(XYZ a, XYZ b) { return Math.Sqrt((a.X - b.X) * (a.X - b.X) + (a.Y - b.Y) * (a.Y - b.Y)); }
    public static string Fmt(double inch)
    {
        int st = (int)Math.Round(inch * 16), i = st / 16, f = st % 16, dd = 16;
        if (f == 0) return i + "\"";
        while (f % 2 == 0) { f /= 2; dd /= 2; }
        return (i > 0 ? i + " " : "") + f + "/" + dd + "\"";
    }
    static XYZ Inter(XYZ p1, XYZ p2, XYZ q1, XYZ q2)
    {
        XYZ u = p2 - p1, v = q2 - q1; double c = u.X * v.Y - u.Y * v.X;
        if (Math.Abs(c) < 1e-9) return null;
        double s = ((q1.X - p1.X) * v.Y - (q1.Y - p1.Y) * v.X) / c;
        return new XYZ(p1.X + u.X * s, p1.Y + u.Y * s, p1.Z);
    }
    static bool Inside(XYZ q, List<XYZ> v)
    {
        bool c = false;
        for (int i = 0, j = v.Count - 1; i < v.Count; j = i++)
            if ((v[i].Y > q.Y) != (v[j].Y > q.Y) && q.X < (v[j].X - v[i].X) * (q.Y - v[i].Y) / (v[j].Y - v[i].Y) + v[i].X) c = !c;
        return c;
    }
    static double TypeDim(ElementType t, string name, BuiltInParameter a, BuiltInParameter b)
    {
        var p = t.LookupParameter(name) ?? t.get_Parameter(a) ?? t.get_Parameter(b);
        return p != null && p.StorageType == StorageType.Double ? p.AsDouble() : double.NaN;
    }
    static bool SetDim(ElementType t, string name, BuiltInParameter a, BuiltInParameter b, double ft)
    {
        var p = t.LookupParameter(name) ?? t.get_Parameter(a) ?? t.get_Parameter(b);
        if (p == null || p.IsReadOnly || p.StorageType != StorageType.Double) return false;
        return p.Set(ft);
    }
    static Phase PhaseOf(Document d, JObject job, JObject opt)
    {
        var phase = d.Phases.Cast<Phase>().FirstOrDefault(p => p.Name == S(opt, "phase", S(job, "phase", "Existing")));
        if (phase == null) throw new Exception("Phase not found: Existing");
        return phase;
    }
    // Floor codes (B, L1, L2...) to the template's levels, by name. opt.levels can rename them per job.
    static Dictionary<string, Level> Levels(Document d, JObject job, JObject opt)
    {
        var byName = new FilteredElementCollector(d).OfClass(typeof(Level)).Cast<Level>().GroupBy(l => l.Name).ToDictionary(g => g.Key, g => g.First());
        var lv = new Dictionary<string, Level>();
        foreach (var kv in (JObject)job["levels"])
        {
            string n = S(opt["levels"], kv.Key, (string)kv.Value);
            if (byName.ContainsKey(n)) lv[kv.Key] = byName[n];
        }
        return lv;
    }

    static WallType PickWallType(Dictionary<string, WallType> wt, string role, double thk, JObject opt)
    {
        Func<string, WallType> get = n => wt.ContainsKey(n) ? wt[n] : null;
        if (role == "exterior")
        {
            string key = thk >= 8 - 1e-6 ? "exteriorBlock" : thk > 6.5 + 1e-6 ? "exterior2x6" : "exterior2x4";
            string def = key == "exteriorBlock" ? "Generic - 8\" Masonry" : key == "exterior2x6" ? "Exterior - Wood Shingle on Wood Stud" : "Exterior - Vinyl Siding on 3.5\" Wood Stud";
            string name = S(opt, key, def);
            var t = get(name);
            if (t == null) throw new Exception("Wall type not in this model: " + name);
            return t;
        }
        var list = (opt?["interiorTypes"] as JArray)?.Select(x => (string)x).ToList() ?? new List<string> {
            "Interior - 4\" Partition 1 Gypsum", "Interior - 4 1/2\" Partition", "Old Interior - 5\" Partition", "Interior - Plaster Partition",
            "Interior - 6\" 1 Gypsum", "Interior - 6 1/2\" Partition", "Old Interior - 8 1/2\" Partition", "Old Interior - 1' Partition" };
        var cands = list.Select(get).Where(x => x != null).ToList();
        if (cands.Count == 0) throw new Exception("None of the interior wall types are in this model");
        return cands.OrderBy(x => Math.Abs(x.Width * 12 - thk)).First();
    }

    static FamilySymbol PickSymbol(Document d, BuiltInCategory cat, string family, double wIn, double hIn, List<string> notes, List<string> newTypes)
    {
        var syms = new FilteredElementCollector(d).OfClass(typeof(FamilySymbol)).OfCategory(cat).Cast<FamilySymbol>()
            .Where(s => s.FamilyName == family).ToList();
        if (syms.Count == 0) { notes.Add("Family not in this model: " + family); return null; }
        bool isDoor = cat == BuiltInCategory.OST_Doors;
        var bw = isDoor ? BuiltInParameter.DOOR_WIDTH : BuiltInParameter.WINDOW_WIDTH;
        var bh = isDoor ? BuiltInParameter.DOOR_HEIGHT : BuiltInParameter.WINDOW_HEIGHT;
        double tol = 1.0 / 16 * IN;
        // match by the type's real Width/Height, not its name (several template type names do not match their sizes)
        var hit = syms.FirstOrDefault(s => Math.Abs(TypeDim(s, "Width", BuiltInParameter.FAMILY_WIDTH_PARAM, bw) - wIn * IN) < tol
                                        && Math.Abs(TypeDim(s, "Height", BuiltInParameter.FAMILY_HEIGHT_PARAM, bh) - hIn * IN) < tol);
        if (hit != null) return hit;
        string name = Fmt(wIn) + " x " + Fmt(hIn);
        if (syms.Any(s => s.Name == name)) name += " FM";
        var already = syms.FirstOrDefault(s => s.Name == name);
        if (already != null) return already;
        var ns = (FamilySymbol)syms[0].Duplicate(name);
        bool okW = SetDim(ns, "Width", BuiltInParameter.FAMILY_WIDTH_PARAM, bw, wIn * IN);
        bool okH = SetDim(ns, "Height", BuiltInParameter.FAMILY_HEIGHT_PARAM, bh, hIn * IN);
        newTypes.Add(family + " : " + name + (okW && okH ? "" : " (could not set " + (okW ? "" : "width ") + (okH ? "" : "height") + ")"));
        return ns;
    }

    static void Arcs(GeometryElement ge, List<Arc> acc)
    {
        if (ge == null) return;
        foreach (var g in ge)
        {
            if (g is Arc a) acc.Add(a);
            else if (g is GeometryInstance gi) Arcs(gi.GetInstanceGeometry(), acc);
        }
    }
    // The door's plan swing arc: centre = hinge, midpoint = the side it swings to.
    static Arc SwingArc(FamilyInstance fi, View v)
    {
        var acc = new List<Arc>();
        Arcs(fi.get_Geometry(new Options { View = v }), acc);
        return acc.OrderByDescending(a => a.Radius).FirstOrDefault();
    }
    static void Ends(GeometryElement ge, List<XYZ> acc)
    {
        if (ge == null) return;
        foreach (var g in ge)
        {
            if (g is Curve c && c.IsBound) { acc.Add(c.GetEndPoint(0)); acc.Add(c.GetEndPoint(1)); }
            else if (g is GeometryInstance gi) Ends(gi.GetInstanceGeometry(), acc);
        }
    }
    // Centre of a door's plan linework: tells which side of the wall its panels are drawn on.
    static XYZ PlanCentroid(FamilyInstance fi, View v)
    {
        var acc = new List<XYZ>(); Ends(fi.get_Geometry(new Options { View = v }), acc);
        if (acc.Count == 0) return null;
        return new XYZ(acc.Average(p => p.X), acc.Average(p => p.Y), acc.Average(p => p.Z));
    }

    static View PlanFor(Document d, Level lv, List<ElementId> temp)
    {
        var v = new FilteredElementCollector(d).OfClass(typeof(ViewPlan)).Cast<ViewPlan>()
            .Where(x => !x.IsTemplate && x.ViewType == ViewType.FloorPlan && x.GenLevel != null && x.GenLevel.Id == lv.Id && x.ViewTemplateId == ElementId.InvalidElementId)
            .OrderBy(x => x.Name.StartsWith("WORKING") ? 0 : 1).FirstOrDefault();
        if (v != null) return v;
        var vft = new FilteredElementCollector(d).OfClass(typeof(ViewFamilyType)).Cast<ViewFamilyType>().First(x => x.ViewFamily == ViewFamily.FloorPlan);
        var nv = ViewPlan.Create(d, vft.Id, lv.Id);
        temp.Add(nv.Id);
        return nv;
    }

    // App fixture kinds to template families. opt.fixtures can replace any of them: {"toilet": "Family : Type"}.
    static readonly Dictionary<string, string> FixtureDefaults = new Dictionary<string, string> {
        { "toilet", "Toilet-Domestic-3D : Toilet-Domestic-3D" }, { "sink", "Sink Vanity-Square : 20\" x 18\"" },
        { "tub", "BATH - Tub 1 : Tub-Rectangular-3D" }, { "shower", "BATH - Shower Base-3D : 36\" x 36\"" },
        { "range", "Range-30_Inch : Burners" }, { "fridge", "Refrigerator-French_Door : 36\"" }, { "dw", "Dishwasher1 : 24\"" },
        { "counter", "KITCHEN - Counter Top : 24\" Depth" }, { "washer", "Washer : 27\" x 25\" x 35\"" },
        { "dryer", "Dryer : 27\" x 25\" x 35\"" }, { "wh", "Water Heater : Water Heater" }, { "fp", "Fireplace - Recessed Electric : 45\"" } };

    public static Dictionary<string, object> Build(Document d, JObject job, JObject opt)
    {
        opt = opt ?? new JObject();
        if (S(job, "format", "") != "1632-field-measure-revit") throw new Exception("Not a Field Measure job file");
        var notes = new List<string>(); var newTypes = new List<string>(); var temp = new List<ElementId>();
        var phase = PhaseOf(d, job, opt);
        var levelsByName = new FilteredElementCollector(d).OfClass(typeof(Level)).Cast<Level>().GroupBy(l => l.Name).ToDictionary(g => g.Key, g => g.First());
        var lv = Levels(d, job, opt);
        Func<string, Level> L = code => { if (!lv.ContainsKey(code)) throw new Exception("No Revit level for floor " + code + " (add it to opt.levels)"); return lv[code]; };
        var ceilingLevel = new Dictionary<string, string> { { "B", "T.O F.F LEVEL 1" }, { "L1", "CEILING LEVEL 1" }, { "L2", "CEILING LEVEL 2" } };
        var floorOfCeiling = new Dictionary<string, string> { { "T.O F.F LEVEL 1", "BASEMENT FLOOR" }, { "CEILING LEVEL 1", "T.O F.F LEVEL 1" }, { "CEILING LEVEL 2", "T.O F.F LEVEL 2" } };
        var wt = new FilteredElementCollector(d).OfClass(typeof(WallType)).Cast<WallType>().Where(t => t.Kind == WallKind.Basic)
            .GroupBy(t => t.Name).ToDictionary(g => g.Key, g => g.First());

        // ---------- 1. wall centre lines from the measured faces ----------
        var jw = new Dictionary<string, JObject>(); var ends = new Dictionary<string, XYZ[]>(); var types = new Dictionary<string, WallType>();
        var sepLines = new List<JObject>();
        foreach (JObject w in job["walls"])
        {
            string id = (string)w["id"], role = S(w, "role", "interior"); double thk = D(w, "thk") ?? 4.5;
            var lev = L(S(w, "level", "L1"));
            if (role == "line" || thk < 0.25) { sepLines.Add(w); continue; }
            var t = PickWallType(wt, role, thk, opt);
            bool shared = B(w, "shared");
            double off = shared ? thk * IN / 2 : t.Width / 2;     // own walls: the inside face stays exactly where it was shot
            var o = V2(w["out"]); double z = lev.ProjectElevation;
            ends[id] = new[] { P2(w["face"][0], z) + o * off, P2(w["face"][1], z) + o * off };
            jw[id] = w; types[id] = t;
        }
        // ---------- 2. corners: run both centre lines to where they cross (a T is left alone) ----------
        double reach = 14 * IN;
        foreach (JObject j in job["joins"] ?? new JArray())
        {
            string a = (string)j["a"], b = (string)j["b"];
            if (!ends.ContainsKey(a) || !ends.ContainsKey(b)) continue;
            var x = Inter(ends[a][0], ends[a][1], ends[b][0], ends[b][1]);
            if (x == null) continue;
            var at = P2(j["at"], ends[a][0].Z);
            foreach (var k in new[] { a, b })
            {
                var e = ends[k]; int near = Dist2(e[0], at) <= Dist2(e[1], at) ? 0 : 1;
                if (Dist2(e[near], at) <= reach && Dist2(x, at) <= reach) e[near] = new XYZ(x.X, x.Y, e[near].Z);
            }
        }
        // ---------- 3. create the walls ----------
        var walls = new Dictionary<string, Wall>(); var wallRep = new List<object>(); var noCeil = new HashSet<string>();
        int assumed = 0;
        foreach (var id in ends.Keys)
        {
            var w = jw[id]; var e = ends[id]; string code = S(w, "level", "L1"); var lev = L(code);
            if (e[0].DistanceTo(e[1]) < 1.0 / 32 * IN) { notes.Add(id + " is too short to build"); continue; }
            // wall tops follow the template's ceiling levels; the shot ceiling height is used only when asked (opt.wallTopFromCeiling)
            double? h = B(opt, "wallTopFromCeiling") ? D(w, "height") : null;
            var wall = Wall.Create(d, Line.CreateBound(e[0], e[1]), types[id].Id, lev.Id, (h ?? 96) * IN, 0, false, false);
            wall.get_Parameter(BuiltInParameter.PHASE_CREATED).Set(phase.Id);
            string tn;
            if (h == null && ceilingLevel.TryGetValue(code, out tn) && levelsByName.ContainsKey(tn))
            { wall.get_Parameter(BuiltInParameter.WALL_HEIGHT_TYPE).Set(levelsByName[tn].Id); noCeil.Add(tn); }
            string cm = B(w, "assumed") ? "Field Measure: copied from the opposite wall, not shot. Recheck."
                      : B(w, "calc") ? "Field Measure: closing wall worked out by the app, not shot. Recheck." : null;
            if (cm != null) { wall.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)?.Set(cm); assumed++; }
            walls[id] = wall;
        }
        d.Regenerate();
        foreach (var id in walls.Keys)
        {
            var w = jw[id]; var wall = walls[id]; var o = V2(w["out"]); bool shared = B(w, "shared");
            bool flipped = false;
            if (wall.Orientation.DotProduct(o) < 0) { wall.Flip(); flipped = true; }
            string check = "";
            if (!shared)
            {
                // keep the measured inside face fixed if the type is changed later
                wall.get_Parameter(BuiltInParameter.WALL_KEY_REF_PARAM).Set((int)WallLocationLine.FinishFaceInterior);
                d.Regenerate();
                var refs = HostObjectUtils.GetSideFaces(wall, ShellLayerType.Interior);
                var pf = refs.Count > 0 ? wall.GetGeometryObjectFromReference(refs[0]) as PlanarFace : null;
                if (pf == null) check = "could not read the inside face";
                else
                {
                    var face0 = P2(w["face"][0], pf.Origin.Z);
                    double dist = Math.Abs((face0 - pf.Origin).DotProduct(pf.FaceNormal)) * 12;
                    check = dist < 1.0 / 64 ? "inside face on the shot line" : "inside face off by " + Fmt(dist);
                }
            }
            double app = D(w, "thk") ?? 0, rv = types[id].Width * 12; string cl;
            wallRep.Add(new { job = id, revit = wall.Id.Value, level = S(w, "level", "L1"), type = types[id].Name, revitThk = Fmt(rv), appThk = Fmt(app),
                rooms = string.Join(" + ", w["rooms"].Select(x => (string)x)), flipped, check, assumed = B(w, "assumed"),
                height = B(opt, "wallTopFromCeiling") && D(w, "height") != null ? Fmt(D(w, "height").Value) : ceilingLevel.TryGetValue(S(w, "level", "L1"), out cl) ? "to " + cl : "8'" });
        }
        foreach (var tn in noCeil)
            if (floorOfCeiling.ContainsKey(tn) && levelsByName.ContainsKey(floorOfCeiling[tn]))
                notes.Add("Walls go up to the template's " + tn + " (" + Fmt((levelsByName[tn].ProjectElevation - levelsByName[floorOfCeiling[tn]].ProjectElevation) * 12) + " above the floor). Shot ceiling heights set the room heights only.");
        if (assumed > 0) notes.Add(assumed + " wall(s) were copied or worked out by the app, not shot: their Comments say Recheck.");

        // ---------- 4. room separation lines for 'lines only' walls ----------
        foreach (var grp in sepLines.GroupBy(w => S(w, "level", "L1")))
        {
            var lev = L(grp.Key); var v = PlanFor(d, lev, temp); double z = lev.ProjectElevation;
            var ca = new CurveArray();
            foreach (var w in grp) ca.Append(Line.CreateBound(P2(w["face"][0], z), P2(w["face"][1], z)));
            var sp = SketchPlane.Create(d, Plane.CreateByNormalAndOrigin(XYZ.BasisZ, new XYZ(0, 0, z)));
            foreach (ModelCurve mc in d.Create.NewRoomBoundaryLines(sp, ca, v)) mc.get_Parameter(BuiltInParameter.PHASE_CREATED)?.Set(phase.Id);
            notes.Add(grp.Count() + " open side(s) on " + grp.Key + " became room separation lines");
        }

        // ---------- 5. doors, windows, cased openings ----------
        var opRep = new List<object>();
        double headDefault = D(opt, "windowHeadHeight") ?? 80, sillDefault = D(opt, "windowSill") ?? 36;
        foreach (JObject o in job["openings"] ?? new JArray())
        {
            string wid = (string)o["wall"]; if (!walls.ContainsKey(wid)) { notes.Add("Opening " + o["id"] + ": its wall was not built"); continue; }
            var wall = walls[wid]; var lev = L(S(jw[wid], "level", "L1"));
            var lc = (Line)((LocationCurve)wall.Location).Curve; var p0 = lc.GetEndPoint(0); var u = (lc.GetEndPoint(1) - p0).Normalize();
            var c = P2(o["center"], p0.Z); double s = (c - p0).DotProduct(u); var pt = p0 + u * s;
            string type = S(o, "type", "door"), kind = S(o, "kind", "swing"); string role = S(jw[wid], "role", "interior");
            double wIn = D(o, "width") ?? 36; double? hIn = D(o, "height"); double? sill = D(o, "sill");
            var assumedOp = new List<string>();
            if (type == "window")
            {
                if (sill == null) { sill = sillDefault; assumedOp.Add("sill " + Fmt(sillDefault)); }
                if (hIn == null) { hIn = Math.Max(12, headDefault - sill.Value); assumedOp.Add("height " + Fmt(hIn.Value) + " (head at " + Fmt(headDefault) + ")"); }
            }
            else if (hIn == null) { hIn = 80; assumedOp.Add("height 6'-8\""); }
            if (kind == "cased")
            {
                var op = d.Create.NewOpening(wall, pt - u * (wIn * IN / 2), pt + u * (wIn * IN / 2) + XYZ.BasisZ * (hIn.Value * IN));
                opRep.Add(new { job = (string)o["id"], revit = op.Id.Value, what = "cased opening " + Fmt(wIn) + " x " + Fmt(hIn.Value), room = (string)o["room"], assumed = string.Join(", ", assumedOp), swing = "" });
                continue;
            }
            string fam = type == "window" ? S(opt, "windowFamily", "Window-Double-Hung")
                : kind == "pocket" ? (wIn <= 40 ? "Door-Interior-Single-Pocket-2_Panel-Wood" : "Door-Interior-Double-Pocket-2_Panel-Wood")
                : kind == "bifold" ? (wIn <= 42 ? "Bifold-2 Panel" : "Bifold-4 Panel")
                : kind == "sliding" ? (role == "exterior" ? "Door-Double-Sliding" : "Door-Interior-Double-Sliding-2_Panel-Wood")
                : wIn > 42 ? "Door-Interior-Double-Full Glass-Wood"
                : role == "exterior" ? S(opt, "exteriorDoorFamily", "Door-Exterior-Single-Entry-Half Flat Glass-Wood_Clad")
                : S(opt, "interiorDoorFamily", "Door-Interior-Single-6_Panel-Wood");
            var cat = type == "window" ? BuiltInCategory.OST_Windows : BuiltInCategory.OST_Doors;
            var sym = PickSymbol(d, cat, fam, wIn, hIn.Value, notes, newTypes);
            if (sym == null) continue;
            if (!sym.IsActive) { sym.Activate(); d.Regenerate(); }
            var fi = d.Create.NewFamilyInstance(pt, sym, wall, lev, StructuralType.NonStructural);
            fi.get_Parameter(BuiltInParameter.PHASE_CREATED).Set(phase.Id);
            if (type == "window") fi.get_Parameter(BuiltInParameter.INSTANCE_SILL_HEIGHT_PARAM)?.Set(sill.Value * IN);
            string swing = "";
            if (type == "door" && kind == "swing" && o["hinge"] != null && o["hinge"].Type != JTokenType.Null)
            {
                var view = PlanFor(d, lev, temp); var hinge = P2(o["hinge"], pt.Z); var into = V2(o["swingInto"]);
                swing = "could not read the swing arc";
                for (int k = 0; k < 4; k++)
                {
                    d.Regenerate(); var arc = SwingArc(fi, view); if (arc == null) break;
                    var m = arc.Evaluate(0.5, true); bool sideOk = (m - arc.Center).DotProduct(into) > 0;
                    bool hingeOk = Dist2(arc.Center, hinge) < wIn * IN / 2;
                    if (!sideOk) { fi.flipFacing(); continue; }
                    if (!hingeOk) { fi.flipHand(); continue; }
                    swing = "hinge and swing as shot"; break;
                }
            }
            else if (type == "door" && kind == "bifold" && o["roomSide"] != null && o["roomSide"].Type != JTokenType.Null)
            {
                var view = PlanFor(d, lev, temp); var side = V2(o["roomSide"]);
                swing = "could not read the panels";
                for (int k = 0; k < 2; k++)
                {
                    d.Regenerate(); var cg = PlanCentroid(fi, view); if (cg == null) break;
                    if ((cg - pt).DotProduct(side) < 0) { fi.flipFacing(); continue; }
                    swing = "panels open into " + (string)o["room"]; break;
                }
            }
            opRep.Add(new { job = (string)o["id"], revit = fi.Id.Value, what = sym.FamilyName + " : " + sym.Name, room = (string)o["room"], assumed = string.Join(", ", assumedOp), swing });
        }

        // ---------- 6. fixtures: back to the wall, centred where the app drew them ----------
        var fxRep = new List<object>(); var fieldNotes = new List<string>();
        var syms = new FilteredElementCollector(d).OfClass(typeof(FamilySymbol)).Cast<FamilySymbol>().ToList();
        foreach (JObject f in job["fixtures"] ?? new JArray())
        {
            string kind = S(f, "kind", ""), code = S(f, "level", "L1");
            if (kind == "note") { fieldNotes.Add(code + ": " + S(f, "label", "")); continue; }
            string ft = S(opt["fixtures"], kind, FixtureDefaults.ContainsKey(kind) ? FixtureDefaults[kind] : null);
            if (ft == null) { notes.Add("No Revit family set for fixture kind '" + kind + "' (" + S(f, "name", kind) + "): not placed"); continue; }
            var parts = ft.Split(new[] { " : " }, 2, StringSplitOptions.None);
            var sym = syms.FirstOrDefault(s => s.FamilyName == parts[0] && (parts.Length < 2 || s.Name == parts[1]));
            if (sym == null) { notes.Add("Fixture family not in this model: " + ft); continue; }
            if (!sym.IsActive) { sym.Activate(); d.Regenerate(); }
            var lev = L(code); double z = lev.ProjectElevation;
            var c = P2(f["center"], z); double rot = D(f, "rot") ?? 0, wIn = D(f, "width") ?? 24, dIn = D(f, "depth") ?? 24;
            var front = new XYZ(-Math.Sin(rot * Math.PI / 180), Math.Cos(rot * Math.PI / 180), 0);   // the app's +v side faces the room
            FamilyInstance fi = null;
            if (sym.Family.FamilyPlacementType == FamilyPlacementType.OneLevelBasedHosted)
            {
                // hosted (tub, fireplace): on the wall behind it
                Wall host = null; double best = 1e9; XYZ hp = null;
                foreach (var w in walls.Values)
                {
                    if (w.LevelId != lev.Id) continue;
                    var ln = (Line)((LocationCurve)w.Location).Curve; var a = ln.GetEndPoint(0); var uu = (ln.GetEndPoint(1) - a).Normalize();
                    double t = (new XYZ(c.X, c.Y, a.Z) - a).DotProduct(uu); if (t < 0 || t > ln.Length) continue;
                    var q = a + uu * t; double dist = Dist2(q, c); var toC = new XYZ(c.X - q.X, c.Y - q.Y, 0);
                    if (toC.DotProduct(front) <= 0 || dist > (dIn * IN) / 2 + w.Width + 1.5) continue;
                    if (dist < best) { best = dist; host = w; hp = q; }
                }
                if (host == null) { notes.Add(S(f, "name", kind) + ": no wall behind it to host it, not placed"); continue; }
                fi = d.Create.NewFamilyInstance(new XYZ(hp.X, hp.Y, z), sym, host, lev, StructuralType.NonStructural);
                d.Regenerate();
                if (fi.FacingOrientation.DotProduct(front) < 0 && fi.CanFlipFacing) { fi.flipFacing(); d.Regenerate(); }
                var bb = fi.get_BoundingBox(null); var hl = (Line)((LocationCurve)host.Location).Curve; var hu = (hl.GetEndPoint(1) - hl.GetEndPoint(0)).Normalize();
                var mid = (bb.Min + bb.Max) / 2; double along = (new XYZ(c.X - mid.X, c.Y - mid.Y, 0)).DotProduct(hu);
                ElementTransformUtils.MoveElement(d, fi.Id, hu * along);
            }
            else
            {
                fi = d.Create.NewFamilyInstance(c, sym, lev, StructuralType.NonStructural);
                if (kind == "counter") { var lp = fi.LookupParameter("Length"); if (lp != null && !lp.IsReadOnly) lp.Set(wIn * IN); }
                // template families sit with their back toward +Y at 0 degrees (same rule as the ADU kit)
                double deg = rot + 180;
                if (Math.Abs(Math.IEEERemainder(deg, 360)) > 1e-6) ElementTransformUtils.RotateElement(d, fi.Id, Line.CreateBound(c, c + XYZ.BasisZ), deg * Math.PI / 180);
                d.Regenerate(); var bb = fi.get_BoundingBox(null);
                ElementTransformUtils.MoveElement(d, fi.Id, new XYZ(c.X - (bb.Min.X + bb.Max.X) / 2, c.Y - (bb.Min.Y + bb.Max.Y) / 2, 0));
            }
            fi.get_Parameter(BuiltInParameter.PHASE_CREATED)?.Set(phase.Id);
            d.Regenerate(); var b2 = fi.get_BoundingBox(null); double dx = (b2.Max.X - b2.Min.X) * 12, dy = (b2.Max.Y - b2.Min.Y) * 12;
            bool turned = Math.Abs(Math.Sin(rot * Math.PI / 180)) > 0.7; double rw = turned ? dy : dx, rd = turned ? dx : dy;
            fxRep.Add(new { kind = S(f, "name", kind), revit = fi.Id.Value, what = sym.FamilyName + " : " + sym.Name,
                shot = Fmt(wIn) + " x " + Fmt(dIn), revitSize = Fmt(rw) + " x " + Fmt(rd), label = S(f, "label", "") });
        }
        if (fieldNotes.Count > 0) notes.Add("Field notes (not placed in the model): " + string.Join("; ", fieldNotes));

        // ---------- 7. rooms in the closed areas, tagged in the EXISTING FLOOR PLAN views ----------
        d.Regenerate();
        var roomRep = new List<object>(); bool upper = S(opt, "roomNameCase", "upper") == "upper";
        var tagType = new FilteredElementCollector(d).OfCategory(BuiltInCategory.OST_RoomTags).WhereElementIsElementType().Cast<FamilySymbol>()
            .FirstOrDefault(t => t.FamilyName == S(opt, "roomTagFamily", "1632.ROOM TAG - Black - Existing") && t.Name == S(opt, "roomTagType", "Room Tag With Area"));
        foreach (var grp in (job["rooms"] ?? new JArray()).Cast<JObject>().GroupBy(r => S(r, "level", "L1")))
        {
            var lev = L(grp.Key); double z = lev.ProjectElevation;
            var circuits = d.get_PlanTopology(lev, phase).Circuits.Cast<PlanCircuit>().ToList();
            string vn = grp.Key == "L2" ? "EXISTING FLOOR PLAN - L.2" : grp.Key == "L1" ? "EXISTING FLOOR PLAN - L.1" : null;
            var tagView = vn == null ? null : new FilteredElementCollector(d).OfClass(typeof(ViewPlan)).Cast<ViewPlan>().FirstOrDefault(v => !v.IsTemplate && v.Name == vn);
            if (tagView == null) notes.Add("Rooms on " + grp.Key + " are not tagged: no EXISTING FLOOR PLAN view for that floor");
            foreach (var r in grp)
            {
                var poly = r["polygon"].Select(q => P2(q, z)).ToList(); var p = P2(r["point"], z);
                // the circuit that holds the room's own point (outside any closet in it)
                var circ = circuits.Where(cc => !cc.IsRoomLocated).OrderBy(cc => { var uv = cc.GetPointInside(); var q = new XYZ(uv.U, uv.V, z); return Inside(q, poly) ? Dist2(q, p) : 1e9; }).FirstOrDefault();
                if (circ != null) { var uv0 = circ.GetPointInside(); if (!Inside(new XYZ(uv0.U, uv0.V, z), poly)) circ = null; }
                if (circ == null) { notes.Add("Room " + r["name"] + " is not enclosed by walls, so no Revit room was placed"); continue; }
                var room = d.Create.NewRoom(d.Create.NewRoom(phase), circ);
                string nm = S(r, "name", "ROOM"); room.get_Parameter(BuiltInParameter.ROOM_NAME).Set(upper ? nm.ToUpperInvariant() : nm);
                room.UpperLimit = lev;
                room.LimitOffset = (D(r, "ceil") ?? 96) * IN;
                string note = S(r, "note", ""); if (note.Length > 0) room.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)?.Set(note);
                string tagged = "";
                if (tagView != null)
                {
                    var tag = d.Create.NewRoomTag(new LinkElementId(room.Id), new UV(p.X, p.Y), tagView.Id);
                    if (tag != null && tagType != null) tag.ChangeTypeId(tagType.Id);
                    tagged = tag != null ? vn : "";
                }
                d.Regenerate();
                roomRep.Add(new { name = room.get_Parameter(BuiltInParameter.ROOM_NAME).AsString(), number = room.Number, revit = room.Id.Value, level = grp.Key,
                    revitSf = Math.Round(room.Area, 1), appSf = D(r, "areaSf"), closureError = D(r, "closureError") != null ? Fmt(D(r, "closureError").Value) : "", tagged });
            }
        }
        foreach (var id in temp) d.Delete(id);
        return new Dictionary<string, object> { { "project", S(job, "project", "") }, { "walls", wallRep }, { "openings", opRep }, { "fixtures", fxRep },
            { "rooms", roomRep }, { "newTypes", newTypes }, { "notes", notes } };
    }

    // Stairs need their own edit scope: call with NO transaction open (inside the import's TransactionGroup).
    public static List<object> BuildStairs(Document d, JObject job, JObject opt, List<string> notes)
    {
        opt = opt ?? new JObject();
        var rep = new List<object>(); var phase = PhaseOf(d, job, opt); var lv = Levels(d, job, opt);
        var types = new FilteredElementCollector(d).OfClass(typeof(StairsType)).Cast<StairsType>().ToList();
        Func<StairsType, double> maxR = t => t.get_Parameter(BuiltInParameter.STAIRS_ATTR_MAX_RISER_HEIGHT)?.AsDouble() ?? 0;
        foreach (JObject s in job["stairs"] ?? new JArray())
        {
            string name = S(s, "name", "Stair"), lc = S(s, "level", "L1"), tc = S(s, "top", null);
            if (tc == null || !lv.ContainsKey(lc) || !lv.ContainsKey(tc)) { notes.Add(name + ": no floor above it in Revit, not built"); continue; }
            var bl = lv[lc]; var tl = lv[tc];
            int risers = (int)(D(s, "risers") ?? 14); double runIn = D(s, "run") ?? 130, wIn = D(s, "width") ?? 36, tread = runIn / Math.Max(1, risers - 1);
            double need = (tl.ProjectElevation - bl.ProjectElevation) / risers;
            var stype = types.FirstOrDefault(t => t.Name == S(opt, "stairType", ""))
                     ?? types.Where(t => maxR(t) >= need - 1e-6).OrderBy(maxR).FirstOrDefault()
                     ?? types.OrderByDescending(maxR).First();
            var dir = V2(s["dir"]); var c = P2(s["center"], bl.ProjectElevation); var p0 = c - dir * (runIn * IN / 2);
            ElementId sid; string treadNote = "";
            using (var ses = new StairsEditScope(d, "Field Measure stair"))
            {
                sid = ses.Start(bl.Id, tl.Id);
                using (var tr = new Transaction(d, "Field Measure stair run"))
                {
                    var fo = tr.GetFailureHandlingOptions(); fo.SetFailuresPreprocessor(new RvtMcp.Plugin.SafeFailuresPreprocessor()); tr.SetFailureHandlingOptions(fo);
                    tr.Start();
                    var st = (Stairs)d.GetElement(sid); st.ChangeTypeId(stype.Id); st.DesiredRisersNumber = risers;
                    try { st.ActualTreadDepth = tread * IN; } catch (Exception ex) { treadNote = "tread kept at the type's " + Fmt(st.ActualTreadDepth * 12) + " (" + ex.Message + ")"; }
                    d.Regenerate();
                    double len = (risers - 1) * st.ActualTreadDepth;
                    var sr = StairsRun.CreateStraightRun(d, sid, Line.CreateBound(p0, p0 + dir * len), StairsRunJustification.Center);
                    sr.ActualRunWidth = wIn * IN;
                    tr.Commit();
                }
                ses.Commit(new RvtMcp.Plugin.SafeFailuresPreprocessor());
            }
            using (var t = new Transaction(d, "Field Measure stair phase"))
            {
                var fo = t.GetFailureHandlingOptions(); fo.SetFailuresPreprocessor(new RvtMcp.Plugin.SafeFailuresPreprocessor()); t.SetFailureHandlingOptions(fo);
                t.Start();
                var st = (Stairs)d.GetElement(sid);
                st.get_Parameter(BuiltInParameter.PHASE_CREATED)?.Set(phase.Id);
                foreach (var rid in st.GetAssociatedRailings()) d.GetElement(rid).get_Parameter(BuiltInParameter.PHASE_CREATED)?.Set(phase.Id);
                t.Commit();
                rep.Add(new { name, revit = sid.Value, type = stype.Name, risers = st.ActualRisersNumber, riser = Fmt(st.ActualRiserHeight * 12),
                    tread = Fmt(st.ActualTreadDepth * 12), shotTread = Fmt(tread), width = Fmt(wIn), note = treadNote });
            }
        }
        return rep;
    }
}
