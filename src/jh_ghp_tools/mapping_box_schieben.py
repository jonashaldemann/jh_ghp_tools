"""
Verschiebt das vorhandene Box Mapping referenzierter Rhino-Objekte zufaellig
entlang eines Vektors.

Verwendung in einem Python-3-Script-Component (Rhino 8):

    import jh_ghp_tools as jh

    versatz, info = jh.mapping_box_schieben(
        ids, vektor, bereich, anwenden,
        key=ghenv.Component.InstanceGuid,
    )

Inputs (GH-Component):
    ids       Guid, List Access   referenzierte Rhino-Objekte
    vektor    Vector3d, Item      Richtung (Laenge egal)
    bereich   float, Item         +/- in Metern, z. B. 1.0; 0 = Ausgangslage
    anwenden  bool, Item          Button oder Toggle
    kanal     int, Item           Mapping-Kanal, optional (leer = 1)

Die Zufallswerte werden bei jedem Anwenden neu gezogen. Gefaellt das
Ergebnis nicht, «anwenden» aus- und wieder einschalten (bzw. den Button
erneut druecken) - das wuerfelt neu.
"""

import math
import random

import Rhino
import scriptcontext as sc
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
    """
    Liest (Ebene, dx, dy, dz, capped) oder None, wenn es kein Box Mapping ist.

    In Rhino 8 (CPython) werden out-Parameter nicht uebergeben, sondern
    kommen als Teil des Rueckgabe-Tupels zurueck. Je nach RhinoCommon-
    Version ist "capped" dabei oder nicht.
    """
    if tm is None:
        return None

    result = tm.TryGetMappingBox()
    if not result[0]:
        return None

    plane, dx, dy, dz = result[1:5]
    capped = result[5] if len(result) > 5 else True

    return plane, dx, dy, dz, capped


def _get_mapping(obj, channel):
    """
    Liefert (mapping, xform) eines Kanals.

    RhinoCommon hat zwei Ueberladungen, GetTextureMapping(channel) und
    GetTextureMapping(channel, out Transform). Welche davon gewaehlt wird,
    haengt von der Rhino-Version ab, darum beide Rueckgabeformen abfangen.
    """
    result = obj.GetTextureMapping(channel)

    if isinstance(result, tuple):
        return result[0], result[1]

    return result, Transform.Identity


def _set_mapping(obj, channel, tm, xform):
    """Setzt das Mapping, mit Objekt-Transform sofern die Ueberladung existiert."""
    try:
        return obj.SetTextureMapping(channel, tm, xform)
    except TypeError:
        return obj.SetTextureMapping(channel, tm)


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
    old, xform = _get_mapping(obj, channel)
    box = _read_box(old)
    if box is None:
        return False
    plane, dx, dy, dz, capped = box

    # Wurde das Objekt seit dem Mapping bewegt oder gedreht, liegt das Mapping in
    # einem eigenen Koordinatensystem. Weltvektor dorthin umrechnen.
    ok, inverse = xform.TryGetInverse()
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
    if current is None:
        return False
    return _set_mapping(current, channel, tm, xform) != 0


def mapping_box_schieben(
    ids, vektor, bereich=1.0, anwenden=False, kanal=1, key=None
):
    """
    Verschiebt das Box Mapping der referenzierten Objekte zufaellig entlang
    eines Vektors.

    ids       : Liste der Guids referenzierter Rhino-Objekte
    vektor    : Rhino.Geometry.Vector3d, Richtung (Laenge egal)
    bereich   : +/- Versatz in Metern, z. B. 1.0; 0 = Ausgangslage
    anwenden  : Erst bei True wird das Dokument tatsaechlich geaendert.
                Jedes Anwenden zieht neue Zufallswerte; solange die
                uebrigen Eingaben gleich bleiben, passiert nichts mehr.
    kanal     : Mapping-Kanal, Standard 1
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
    channel = int(_unwrap(kanal) or 1)

    # Merkt sich Eingaben und Werte des letzten Anwendens. Verhindert, dass
    # jede Neuberechnung der Komponente neu wuerfelt und das Mapping erneut
    # verschiebt.
    memo = "{}_{}".format(USER_KEY, key if key is not None else "default")
    letzte = sc.sticky.get(memo)

    if not _unwrap(anwenden):
        # Merker loeschen, damit das naechste Anwenden wieder neu wuerfelt.
        # Die zuletzt angewandten Werte bleiben als Ausgabe stehen.
        sc.sticky.pop(memo, None)
        return (letzte[1] if letzte else []), "Bereit. «anwenden» auf True setzen."

    state = (tuple(str(i) for i in objects), d, rng, channel)
    if letzte is not None and letzte[0] == state:
        return letzte[1], "Aktuell, keine Aenderung noetig."

    offsets = [random.uniform(-rng, rng) for _ in objects]
    sc.sticky[memo] = (state, offsets)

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
