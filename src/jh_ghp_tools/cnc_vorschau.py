import Rhino
import Rhino.Geometry as rg
import scriptcontext as sc
import System
import System.Drawing


# Schluessel, unter dem die Vorschau-Objekte in sc.sticky liegen
STICKY = "jh_ghp_tools.cnc_vorschau"

BLAU = (0, 90, 255)
GRAU = (160, 160, 160)


def _unwrap(obj):
    """Entpackt GH-Wrapper (GH_String, GH_Boolean, ...), falls vorhanden."""
    if hasattr(obj, "Value"):
        return obj.Value
    return obj


def _as_text(obj):
    """Macht aus dem gcode-Input einen String."""
    obj = _unwrap(obj)

    if obj is None:
        return ""
    if isinstance(obj, (list, tuple)):
        return "\n".join(_as_text(o) for o in obj if o is not None)

    return str(obj)


def _bewegungen(gcode):
    """
    Liest die Bewegungen aus dem G-Code.

    Rueckgabe: Liste von (modus, punkte), modus 0 = Eilgang (G0),
    modus 1 = Schnitt (G1). Aufeinanderfolgende Bewegungen gleicher
    Art werden zu einem Zug zusammengefasst.
    """
    x = y = z = 0.0
    modus = None
    aktuell = None
    punkte = []
    zuege = []

    for zeile in _as_text(gcode).splitlines():
        # Kommentare (beide ueblichen Schreibweisen) und Leerzeilen weg
        zeile = zeile.split("(")[0].split(";")[0].strip().upper()
        if not zeile:
            continue

        nx, ny, nz = x, y, z
        bewegt = False

        for wort in zeile.split():
            if wort in ("G0", "G00"):
                modus = 0
            elif wort in ("G1", "G01"):
                modus = 1
            elif wort[:1] in ("X", "Y", "Z"):
                try:
                    wert = float(wort[1:])
                except ValueError:
                    continue
                if wort[:1] == "X":
                    nx = wert
                elif wort[:1] == "Y":
                    ny = wert
                else:
                    nz = wert
                bewegt = True

        if not bewegt or modus is None:
            continue

        # Wechselt die Bewegungsart, beginnt ein neuer Zug am letzten Punkt
        if modus != aktuell or not punkte:
            if len(punkte) > 1:
                zuege.append((aktuell, punkte))
            punkte = [(x, y, z)]
            aktuell = modus

        punkte.append((nx, ny, nz))
        x, y, z = nx, ny, nz

    if len(punkte) > 1:
        zuege.append((aktuell, punkte))

    return zuege


def _kurven(zuege, modus):
    """Macht aus den Zuegen einer Bewegungsart Rhino-Kurven."""
    kurven = []

    for zug_modus, punkte in zuege:
        if zug_modus != modus:
            continue
        pl = rg.Polyline([rg.Point3d(px, py, pz) for px, py, pz in punkte])
        if pl.Count > 1:
            kurven.append(pl.ToPolylineCurve())

    return kurven


def _farbe(farbe, standard):
    """Akzeptiert eine System.Drawing.Color, ein (r, g, b)-Tupel oder None."""
    farbe = _unwrap(farbe)

    if farbe is None:
        farbe = standard
    if isinstance(farbe, (list, tuple)) and len(farbe) >= 3:
        return System.Drawing.Color.FromArgb(
            int(farbe[0]), int(farbe[1]), int(farbe[2])
        )

    return farbe


def cnc_bahnen(gcode, eilgaenge=False):
    """
    Gibt die Fraesbahnen aus einem G-Code als Kurven zurueck.

    gcode       : G-Code als String
    eilgaenge   : True -> die G0-Bewegungen statt der Schnittbahnen

    Rueckgabe: Liste von Kurven
    """
    return _kurven(_bewegungen(gcode), 1 if not _unwrap(eilgaenge) else 0)


def cnc_vorschau_aus(key=None):
    """
    Loescht die Vorschau. Ohne key werden alle Vorschauen geloescht -
    nuetzlich, wenn eine Komponente geloescht wurde und ihre Linien
    im Viewport stehen geblieben sind.
    """
    if STICKY not in sc.sticky:
        return

    displays = sc.sticky[STICKY]
    schluessel = [str(key)] if key is not None else list(displays.keys())

    for k in schluessel:
        display = displays.pop(k, None)
        if display is not None:
            display.Dispose()


def cnc_vorschau(gcode, key=None, an=True, farbe=None, staerke=2,
                 eilgaenge=False):
    """
    Zeichnet die Fraesbahnen eines G-Codes im Rhino-Viewport und gibt
    sie als Kurven zurueck.

    gcode       : G-Code als String (Output der Komponente)
    key         : Eindeutiger Schluessel pro Komponente, am besten
                  ghenv.Component.InstanceGuid. Ohne key teilen sich
                  alle Komponenten dieselbe Vorschau.
    an          : False -> Vorschau loeschen, Kurven trotzdem zurueckgeben
    farbe       : Farbe der Schnittbahnen, Standard Blau.
                  System.Drawing.Color oder (r, g, b)
    staerke     : Linienstaerke in Pixel
    eilgaenge   : True -> die G0-Bewegungen zusaetzlich duenn in Grau

    Rueckgabe: Liste der Schnittbahnen als Kurven
    """
    zuege = _bewegungen(gcode)
    schnitt = _kurven(zuege, 1)

    key = str(_unwrap(key)) if key is not None else "default"

    # Alte Vorschau dieser Komponente immer zuerst weg, sonst stapeln
    # sich die Linien bei jedem Neuberechnen
    cnc_vorschau_aus(key)

    if not _unwrap(an) or not schnitt:
        return schnitt

    display = Rhino.Display.CustomDisplay(True)
    blau = _farbe(farbe, BLAU)

    for kurve in schnitt:
        display.AddCurve(kurve, blau, int(staerke))

    if _unwrap(eilgaenge):
        grau = _farbe(None, GRAU)
        for kurve in _kurven(zuege, 0):
            display.AddCurve(kurve, grau, 1)

    if STICKY not in sc.sticky:
        sc.sticky[STICKY] = {}
    sc.sticky[STICKY][key] = display

    return schnitt
