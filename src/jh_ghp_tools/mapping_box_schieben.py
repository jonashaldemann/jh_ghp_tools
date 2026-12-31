"""
Verschiebt das vorhandene Box Mapping referenzierter Rhino-Objekte zufaellig
entlang eines Vektors.

Verwendung in einem Python-3-Script-Component (Rhino 8):

    import jh_ghp_tools as jh

    versatz, info = jh.mapping_box_schieben(
        ids, vektor, bereich, seed, kanal, anwenden,
        key=ghenv.Component.InstanceGuid,
    )

Inputs (GH-Component):
    ids       Guid, List Access   referenzierte Rhino-Objekte
    vektor    Vector3d            Richtung (Laenge egal)
    bereich   float               +/- in Metern, z. B. 1.0; 0 = Ausgangslage
    seed      int                 Zufalls-Startwert
    kanal     int                 Mapping-Kanal (leer = 1)
    anwenden  bool                Button oder Toggle
"""

import math
import random

import Rhino
import scriptcontext as sc
from Rhino.Geometry import Interval
from Rhino.Geometry import Plane
from Rhino.Geometry import Point3d
from Rhino.Geometry import Transform
from Rhino.Geometry import Vector3d
from Rhino.Render import TextureMapping


USER_KEY = "BoxMappingVersatz"


def _unwrap(obj):
    """Entpackt GH-Wrapper (GH_Number, GH_Boolean, ...), falls vorhanden."""
    if hasattr(obj, "Value"):
        return obj.Value
    return obj


def _read_box(tm):
    """Liest (Ebene, dx, dy, dz, capped) oder None, wenn es kein Box Mapping ist."""
    if tm is None:
        return None
    # Platzhalter fuer die out-Parameter; ihre Anzahl bestimmt die Ueberladung
    ok, plane, dx, dy, dz, capped = tm.TryGetMappingBox(
        Plane.WorldXY, Interval(0, 1), Interval(0, 1), Interval(0, 1), False
    )
    return (plane, dx, dy, dz, capped) if ok else None


def _moved_plane(plane, x, y, z):
    o = plane.Origin
    return Plane(Point3d(o.X + x, o.Y + y, o.Z + z), plane.XAxis, plane.YAxis)


def _previous_offset(obj, key, origin):
    """Frueherer Versatz, sofern das Mapping seither nicht von Hand geaendert wurde."""
    text = obj.Attributes.GetUserString(key)
    try:
        v = [float(t) for t in text.split(";")]
    except (AttributeError, ValueError):
        return 0.0, 0.0, 0.0
    if len(v) != 6:
        return 0.0, 0.0, 0.0
    now = (origin.X, origin.Y, origin.Z)
    tol = 1e-5 * (1.0 + math.hypot(*now))
    if math.dist(now, v[3:]) < tol:
        return v[0], v[1], v[2]
    return 0.0, 0.0, 0.0


def _shift_mapping(doc, obj, channel, world_shift):
    old, xform = obj.GetTextureMapping(channel, Transform.Identity)
    box = _read_box(old)
    if box is None:
        return False
    plane, dx, dy, dz, capped = box

    # Wurde das Objekt seit dem Mapping bewegt oder gedreht, liegt das Mapping in
    # einem eigenen Koordinatensystem. Weltvektor dorthin umrechnen.
    ok, inverse = xform.TryGetInverse(Transform.Identity)
    if not ok:
        return False
    s = inverse * world_shift

    key = USER_KEY + str(channel)
    px, py, pz = _previous_offset(obj, key, plane.Origin)
    new_plane = _moved_plane(plane, s.X - px, s.Y - py, s.Z - pz)

    tm = TextureMapping.CreateBoxMapping(new_plane, dx, dy, dz, capped)
    if tm is None:
        return False
    tm.UvwTransform = old.UvwTransform

    # Zuerst die Attribute, danach das Mapping auf dem aktualisierten Objekt setzen
    o = _read_box(tm)[0].Origin
    attr = obj.Attributes.Duplicate()
    attr.SetUserString(
        key, ";".join(repr(float(n)) for n in (s.X, s.Y, s.Z, o.X, o.Y, o.Z))
    )
    doc.Objects.ModifyAttributes(obj.Id, attr, True)
    current = doc.Objects.FindId(obj.Id)
    return current is not None and current.SetTextureMapping(channel, tm, xform) != 0


def mapping_box_schieben(
    ids, vektor, bereich=1.0, seed=0, kanal=1, anwenden=False, key=None
):
    """
    Verschiebt das Box Mapping der referenzierten Objekte zufaellig entlang
    eines Vektors.

    ids       : Liste der Guids referenzierter Rhino-Objekte
    vektor    : Rhino.Geometry.Vector3d, Richtung (Laenge egal)
    bereich   : +/- Versatz in Metern, z. B. 1.0; 0 = Ausgangslage
    seed      : Zufalls-Startwert
    kanal     : Mapping-Kanal, Standard 1
    anwenden  : Erst bei True wird das Dokument tatsaechlich geaendert
    key       : Eindeutiger Schluessel pro Komponente, am besten
                ghenv.Component.InstanceGuid. Verhindert, dass sich
                mehrere Komponenten denselben Merker teilen.

    Rueckgabe: (versatz, info) - Versatz je Objekt in Metern und eine
    Statusmeldung.
    """
    objects = [i for i in (ids or []) if i is not None]
    if not objects:
        return [], "Keine Objekte."

    vektor = _unwrap(vektor)
    length = math.hypot(vektor.X, vektor.Y, vektor.Z) if vektor is not None else 0.0
    if length < 1e-12:
        raise ValueError("Der Vektor ist leer oder hat die Laenge 0.")
    d = (vektor.X / length, vektor.Y / length, vektor.Z / length)

    bereich = _unwrap(bereich)
    rng = 1.0 if bereich is None else abs(float(bereich))
    start = int(_unwrap(seed) or 0)
    channel = int(_unwrap(kanal) or 1)

    # Der Zufallswert haengt an der Objekt-ID, nicht an der Listenreihenfolge.
    offsets = [
        random.Random("{}|{}".format(i, start)).uniform(-rng, rng) for i in objects
    ]

    # Merkt sich die zuletzt angewandten Eingaben (verhindert Neuberechnungs-Schleifen)
    memo = "{}_{}".format(USER_KEY, key if key is not None else "default")
    if not _unwrap(anwenden):
        sc.sticky.pop(memo, None)
        return offsets, "Bereit. «anwenden» auf True setzen."
    state = (tuple(str(i) for i in objects), d, rng, start, channel)
    if sc.sticky.get(memo) == state:
        return offsets, "Aktuell, keine Aenderung noetig."
    sc.sticky[memo] = state

    doc = Rhino.RhinoDoc.ActiveDoc
    to_model = Rhino.RhinoMath.UnitScale(Rhino.UnitSystem.Meters, doc.ModelUnitSystem)
    moved = skipped = 0
    done = set()
    undo = doc.BeginUndoRecord("Box Mapping Zufallsversatz")
    try:
        for i, t in zip(objects, offsets):
            if str(i) in done:
                continue
            done.add(str(i))
            obj = doc.Objects.FindId(i)
            f = t * to_model
            shift = Vector3d(d[0] * f, d[1] * f, d[2] * f)
            if obj is not None and _shift_mapping(doc, obj, channel, shift):
                moved += 1
            else:
                skipped += 1
    finally:
        doc.EndUndoRecord(undo)
    doc.Views.Redraw()

    return offsets, "{} verschoben, {} uebersprungen.".format(moved, skipped)
