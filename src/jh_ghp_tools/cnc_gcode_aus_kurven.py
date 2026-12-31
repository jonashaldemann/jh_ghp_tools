import math
import os

from .cnc_presets import cnc_preset
from .cnc_presets import cnc_standardwerte


# Zeilen, die als Programmende gelten und beim Verketten entfernt werden
FOOTER_ZEILEN = {"%", "M2", "M02", "M5", "M05", "M9", "M09", "M30"}

FOOTER = ["M5", "M30", "%"]


def _unwrap(obj):
    """Entpackt GH-Wrapper (GH_Curve, GH_Number, ...), falls vorhanden."""
    if hasattr(obj, "Value"):
        return obj.Value
    return obj


def _as_list(obj):
    """Macht aus einem Einzelobjekt oder einer Sequenz immer eine Liste."""
    if obj is None:
        return []
    if isinstance(obj, (list, tuple)):
        return [_unwrap(o) for o in obj]
    return [_unwrap(obj)]


def _as_text(obj):
    """
    Macht aus dem gcode-Input einen String. Grasshopper liefert je nach
    Komponente einen String, eine Liste von Zeilen oder einen GH_String.
    """
    obj = _unwrap(obj)

    if obj is None:
        return ""
    if isinstance(obj, (list, tuple)):
        return "\n".join(_as_text(o) for o in obj if o is not None)

    return str(obj)


def _ohne_footer(gcode):
    """
    Entfernt ein allfaelliges Programmende (M5 / M30 / %) am Schluss,
    damit weitere Bahnen angehaengt werden koennen.
    """
    zeilen = gcode.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    while zeilen and zeilen[-1].strip().upper() in FOOTER_ZEILEN:
        zeilen.pop()

    while zeilen and not zeilen[-1].strip():
        zeilen.pop()

    return zeilen


def _letzte_drehzahl(zeilen):
    """Liest die zuletzt im Code gesetzte Spindeldrehzahl (S-Wort)."""
    for zeile in reversed(zeilen):
        teile = zeile.strip().upper().split()
        for teil in teile:
            if teil.startswith("S") and teil[1:].replace(".", "", 1).isdigit():
                return int(float(teil[1:]))
    return None


def _to_polyline(kurve, tol):
    """
    Wandelt eine beliebige Kurve in eine Polyline um.
    Gibt None zurueck, wenn das nicht moeglich ist.
    """
    if kurve is None:
        return None

    # Bereits eine Polyline? Dann ohne Verlust uebernehmen.
    rc, pl = kurve.TryGetPolyline()
    if rc and pl is not None and pl.Count > 1:
        return pl

    # Sonst mit Toleranz annaehern (0.1 rad Winkeltoleranz, keine Laengenlimits)
    pc = kurve.ToPolyline(float(tol), 0.1, 0.0, 0.0)
    if pc is None:
        return None

    pl = pc.ToPolyline()
    if pl is None or pl.Count < 2:
        return None

    return pl


def _speichern(gcode, path):
    """
    Schreibt den G-Code nach 'path' und gibt den effektiven Dateipfad zurueck.
    Ist 'path' ein Ordner (bzw. ohne Dateiendung), wird 'gcode.gcode' angehaengt.
    """
    path = _unwrap(path)

    if path is None or not str(path).strip():
        raise ValueError("save=True, aber kein path angegeben.")

    path = os.path.expanduser(str(path).strip())

    if os.path.isdir(path) or not os.path.splitext(path)[1]:
        path = os.path.join(path, "gcode.gcode")

    ordner = os.path.dirname(path)
    if ordner and not os.path.isdir(ordner):
        os.makedirs(ordner)

    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(gcode)
        if gcode and not gcode.endswith("\n"):
            f.write("\n")

    return path


def _werte(preset, **gesetzt):
    """
    Loest die Einstellungen auf. Reihenfolge: explizit am Component gesetzter
    Wert -> Wert aus dem Preset -> Standardwert aus cnc_presets.json.
    """
    werte = cnc_standardwerte()
    werte.update(cnc_preset(preset))

    for name, wert in gesetzt.items():
        wert = _unwrap(wert)
        if wert is not None:
            werte[name] = wert

    return werte


def cnc_gcode_header(preset=None, werkzeug=1, offset="G54", z_sicher=None):
    """
    Erzeugt den Programmkopf. Nur noetig, wenn er abweichend vom
    Standard definiert werden soll - sonst setzt ihn die erste
    cnc_gcode_aus_kurven-Komponente selbst.

    preset      : Fraeser und Material als Text, z.B. "6mm Hartholz".
                  Liefert die Drehzahl aus data/cnc_presets.json.
    werkzeug    : Werkzeugnummer fuer den Werkzeugwechsel (T.. M6)
    offset      : Arbeitsoffset, z.B. "G54"
    z_sicher    : Sicherheitshoehe, auf die zu Beginn gefahren wird

    Rueckgabe: G-Code als String
    """
    w = _werte(preset, z_sicher=z_sicher)

    return "\n".join([
        "%",
        "G21 G90 G17 G40 G49 G80",
        str(_unwrap(offset) or "G54").strip() or "G54",
        "T{0} M6".format(int(_unwrap(werkzeug) or 1)),
        "S{0} M3".format(int(w["drehzahl"])),
        "G0 Z{0:.3f}".format(float(w["z_sicher"])),
    ])


def cnc_gcode_speichern(gcode, path=None, save=False):
    """
    Schreibt einen fertigen G-Code nach 'path', wenn save=True ist,
    und gibt ihn unveraendert zurueck.
    """
    gcode = _as_text(gcode)

    if _unwrap(save):
        _speichern(gcode, path)

    return gcode


def cnc_gcode_aus_kurven(kurven, gcode=None, preset=None, tiefe=None,
                         path=None, save=False, z_sicher=None, tol=None):
    """
    Erzeugt G-Code (mm, absolut) aus Rhino-Kurven und haengt ihn an einen
    bestehenden G-Code an. Dadurch lassen sich mehrere Komponenten mit
    unterschiedlichen Einstellungen hintereinander schalten.

    kurven      : Kurve oder Liste von Kurven (werden in XY projiziert)
    gcode       : Bisheriger G-Code (Output der vorherigen Komponente).
                  Leer -> es wird automatisch ein Header gesetzt.
    preset      : Fraeser und Material als Text, z.B. "6mm Hartholz" oder
                  "6mm Eiche". Daraus kommen Vorschub, Eintauchvorschub,
                  Drehzahl und Zustellung aus data/cnc_presets.json.
                  Weicht die Drehzahl von der zuletzt im Code gesetzten ab,
                  wird fuer diesen Block ein neues S-Wort gesetzt.
    tiefe       : Gesamte Frastiefe (positiv, wird nach unten gefahren).
                  Haengt am Werkstueck, darum kein Teil des Presets.
    path        : Speicherpfad fuer die G-Code-Datei (Datei oder Ordner)
    save        : Wenn True, wird der G-Code nach 'path' geschrieben
    z_sicher    : Sicherheitshoehe fuer Eilgangbewegungen. Optional,
                  sonst der Standardwert aus cnc_presets.json.
    tol         : Toleranz fuer die Polylinien-Annaeherung. Optional,
                  sonst der Standardwert aus cnc_presets.json.

    Rueckgabe: G-Code als String (inkl. Programmende, also jederzeit lauffaehig)
    """
    kurven = _as_list(kurven)
    g = _ohne_footer(_as_text(gcode))

    if not kurven and not g:
        return ""

    w = _werte(preset, tiefe=tiefe, z_sicher=z_sicher, tol=tol)

    z_sicher = float(w["z_sicher"])
    f_xy = int(w["f_xy"])
    f_z = int(w["f_z"])
    drehzahl = int(w["drehzahl"])
    tol = float(w["tol"])

    if not g:
        g = cnc_gcode_header(preset, z_sicher=z_sicher).split("\n")

    tiefe = abs(float(w["tiefe"]))
    zustellung = abs(float(w["zustellung"]))

    if tiefe <= 0.0:
        ebenen = [0.0]
    elif zustellung <= 0.0:
        ebenen = [-tiefe]
    else:
        n = int(math.ceil(tiefe / zustellung))
        ebenen = [-min((i + 1) * zustellung, tiefe) for i in range(n)]

    bahnen = [pl for pl in (_to_polyline(k, tol) for k in kurven)
              if pl is not None]

    if bahnen:
        # Spindel nur anpassen, wenn dieser Block eine andere Drehzahl will
        if _letzte_drehzahl(g) != drehzahl:
            g.append("S{0} M3".format(drehzahl))

        # Block startet immer auf der eigenen Sicherheitshoehe
        hoch = "G0 Z{0:.3f}".format(z_sicher)
        if not g or g[-1].strip() != hoch:
            g.append(hoch)

    for pl in bahnen:
        punkte = list(pl)

        for z_tiefe in ebenen:
            p0 = punkte[0]
            g.append("G0 X{0:.3f} Y{1:.3f}".format(p0.X, p0.Y))
            g.append("G1 Z{0:.3f} F{1}".format(z_tiefe, f_z))

            for i, p in enumerate(punkte[1:]):
                if i == 0:
                    g.append("G1 X{0:.3f} Y{1:.3f} F{2}".format(
                        p.X, p.Y, f_xy))
                else:
                    g.append("G1 X{0:.3f} Y{1:.3f}".format(p.X, p.Y))

            g.append("G0 Z{0:.3f}".format(z_sicher))

    g += FOOTER

    gcode = "\n".join(g)

    if _unwrap(save):
        _speichern(gcode, path)

    return gcode
