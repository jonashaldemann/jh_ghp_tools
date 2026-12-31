import json
import os


HERE = os.path.dirname(__file__)
PRESET_DATEI = os.path.join(HERE, "data", "cnc_presets.json")

# Einmal geladene Daten merken, damit nicht jede Komponente neu einliest
_DATEN = None


def _unwrap(obj):
    """Entpackt GH-Wrapper (GH_String, ...), falls vorhanden."""
    if hasattr(obj, "Value"):
        return obj.Value
    return obj


def _norm(text):
    """
    Normalisiert einen Preset-Namen fuer den Vergleich:
    Gross-/Kleinschreibung, Leerzeichen, Bindestriche und Umlaute
    spielen keine Rolle. "3mm Hartholz" == "3 mm hart-holz".
    """
    text = str(_unwrap(text)).lower()

    for alt, neu in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(alt, neu)

    return "".join(z for z in text if z.isalnum())


def _laden():
    """Liest die JSON-Datei (einmalig) und gibt den gesamten Inhalt zurueck."""
    global _DATEN

    if _DATEN is None:
        with open(PRESET_DATEI, encoding="utf-8") as f:
            _DATEN = json.load(f)

    return _DATEN


def cnc_presets_neu_laden():
    """
    Verwirft den Cache, damit Aenderungen an der JSON-Datei ohne
    Rhino-Neustart wirksam werden.
    """
    global _DATEN
    _DATEN = None


def cnc_standardwerte():
    """Gibt die Standardwerte zurueck, die ohne Preset gelten."""
    return dict(_laden().get("standard", {}))


def cnc_preset_namen():
    """Gibt alle verfuegbaren Preset-Namen zurueck (fuer Value List / Panel)."""
    return sorted(_laden().get("presets", {}).keys())


def cnc_preset(name):
    """
    Sucht die CNC-Werte zu einem Text wie "3mm Hartholz" oder "6mm Eiche".

    Material-Synonyme aus der JSON werden beruecksichtigt (Eiche -> Hartholz).
    Rueckgabe: dict mit f_xy, f_z, drehzahl, zustellung.
    Unbekannter Name -> ValueError mit der Liste der vorhandenen Presets.
    """
    daten = _laden()
    presets = daten.get("presets", {})

    name = _unwrap(name)
    if name is None or not str(name).strip():
        return {}

    gesucht = _norm(name)

    # Direkter Treffer
    for key, werte in presets.items():
        if _norm(key) == gesucht:
            return dict(werte)

    # Zweiter Versuch: Materialsynonym ersetzen ("6mm Eiche" -> "6mm Hartholz")
    for alias, material in daten.get("aliases", {}).items():
        alias_n = _norm(alias)
        if alias_n and alias_n in gesucht:
            ersetzt = gesucht.replace(alias_n, _norm(material))
            for key, werte in presets.items():
                if _norm(key) == ersetzt:
                    return dict(werte)

    raise ValueError(
        "Unbekanntes Preset '{0}'. Verfuegbar: {1}".format(
            name, ", ".join(cnc_preset_namen())
        )
    )
