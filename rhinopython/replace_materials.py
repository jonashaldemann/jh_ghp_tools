# -*- coding: utf-8 -*-
"""
Materialien ersetzen: "Holz" -> "_holz", "Holz_90" -> "_holz_90" usw.

Jedes Material, dessen Name NICHT mit "_" beginnt, wird an Objekten,
Layern und Blockdefinitionen durch das gleichnamige Material mit
vorangestelltem "_" ersetzt (Gross-/Kleinschreibung wird ignoriert).
Gibt es kein Ersatzmaterial, bleibt das Original erhalten.

Version 5: Ursprungsmaterialien werden geloescht, sobald sie nirgends mehr
verwendet werden (Rendermaterialien und Materialtabelle).

Version 4: Objekte werden auf mehreren Wegen gesammelt (direkte
Iteration, Enumerator inkl. Referenzobjekte, Blockdefinitionen).

Version 3:Normale Objekte und Blockgeometrie werden getrennt
durchlaufen (IdefObjects=True hatte die normalen Objekte ausgeschlossen).

Version 2:Das aktuelle Material wird ueber die Materialtabelle
(Material-Index) gelesen statt ueber RenderMaterial. Importierte
Materialien (z. B. aus OBJ) haben in Rhino 7 oft kein RenderMaterial
und wurden deshalb vorher nicht erkannt.

Laeuft in Rhino 7 (EditPythonScript) und Rhino 8.
"""

import Rhino
import scriptcontext as sc

DEBUG = True   # auf False setzen, wenn alles funktioniert


def key(name):
    return (name or "").strip().lower()


def material_name_by_index(doc, idx):
    """Name des Materials in der Materialtabelle, oder None."""
    if idx is None or idx < 0 or idx >= doc.Materials.Count:
        return None
    mat = doc.Materials[idx]
    if mat is None or mat.IsDeleted:
        return None
    return mat.Name


def build_lookup(doc):
    """'holz' -> RenderMaterial '_holz'."""
    lookup = {}
    for rm in doc.RenderMaterials:
        name = rm.Name or ""
        if name.startswith("_"):
            k = key(name[1:])
            if k not in lookup:
                lookup[k] = rm
            else:
                print("Warnung: mehrere Ersatzmaterialien fuer '{0}', verwende '{1}'".format(
                    k, lookup[k].Name))
    return lookup


def replacement(old_name, lookup):
    if not old_name or old_name.startswith("_"):
        return None
    return lookup.get(key(old_name))


def count(stats, old_name, new_name, slot):
    pair = old_name + " -> " + new_name
    if pair not in stats:
        stats[pair] = [0, 0]
    stats[pair][slot] += 1


def all_objects(doc):
    """Alle Modellobjekte (auch gesperrte/ausgeblendete/Referenz-) plus
    Blockgeometrie. Mehrere Wege kombiniert, Duplikate werden entfernt."""
    found = {}

    # 1) Direkte Iteration ueber die Objekttabelle
    for obj in doc.Objects:
        if obj is not None:
            found[obj.Id] = obj

    # 2) Enumerator inkl. gesperrter, ausgeblendeter und Referenzobjekte
    settings = Rhino.DocObjects.ObjectEnumeratorSettings()
    settings.NormalObjects = True
    settings.LockedObjects = True
    settings.HiddenObjects = True
    settings.ReferenceObjects = True     # z. B. Objekte aus Worksessions
    settings.IncludeLights = False
    settings.IncludeGrips = False
    settings.DeletedObjects = False
    for obj in doc.Objects.GetObjectList(settings):
        if obj is not None:
            found[obj.Id] = obj

    # 3) Geometrie in Blockdefinitionen
    for idef in doc.InstanceDefinitions:
        if idef is None or idef.IsDeleted:
            continue
        for obj in idef.GetObjects():
            if obj is not None:
                found[obj.Id] = obj

    return list(found.values())


def replace_on_objects(doc, lookup, stats, seen):
    src_obj = Rhino.DocObjects.ObjectMaterialSource.MaterialFromObject
    objs = all_objects(doc)
    print("Gepruefte Objekte: {0}".format(len(objs)))
    for obj in objs:
        attr = obj.Attributes
        old_name = material_name_by_index(doc, attr.MaterialIndex)
        seen.add("Objekt  [{0}] {1}".format(attr.MaterialSource, old_name))
        if attr.MaterialSource != src_obj:
            continue                     # "nach Layer"/"nach Parent" -> ueber Layer
        new_rm = replacement(old_name, lookup)
        if new_rm is None:
            continue
        obj.RenderMaterial = new_rm
        obj.CommitChanges()
        count(stats, old_name, new_rm.Name, 0)


def replace_on_layers(doc, lookup, stats, seen):
    for layer in doc.Layers:
        if layer.IsDeleted:
            continue
        old_name = material_name_by_index(doc, layer.RenderMaterialIndex)
        if old_name:
            seen.add("Layer   {0}".format(old_name))
        new_rm = replacement(old_name, lookup)
        if new_rm is None:
            continue
        layer.RenderMaterial = new_rm
        doc.Layers.Modify(layer, layer.Index, True)
        count(stats, old_name, new_rm.Name, 1)


def main():
    doc = sc.doc
    print("materialien_ersetzen.py - Version 5")
    lookup = build_lookup(doc)

    if DEBUG:
        print("Ersatzmaterialien gefunden: " + ", ".join(
            sorted(rm.Name for rm in lookup.values())) if lookup else "Ersatzmaterialien gefunden: keine")

    if not lookup:
        print("Keine Materialien mit '_' am Anfang gefunden - nichts zu tun.")
        return

    undo = doc.BeginUndoRecord("Materialien durch _-Varianten ersetzen")
    stats = {}
    seen = set()
    try:
        replace_on_objects(doc, lookup, stats, seen)
        replace_on_layers(doc, lookup, stats, seen)
        removed, kept = remove_unused_originals(doc, lookup)
    finally:
        doc.EndUndoRecord(undo)
    doc.Views.Redraw()

    if DEBUG:
        print("Verwendete Materialien (Quelle / Name):")
        for s in sorted(seen):
            print("  " + s)

    if stats:
        print("Ersetzt (Objekte / Layer):")
        for pair in sorted(stats):
            print("  {0}: {1} / {2}".format(pair, stats[pair][0], stats[pair][1]))
    else:
        print("Keine passenden Materialpaare gefunden - nichts ersetzt.")

    if removed:
        print("Aus der Bibliothek geloescht: " + ", ".join(sorted(removed)))
    if kept:
        print("Nicht geloescht (noch in Verwendung): " + ", ".join(sorted(kept)))


def used_material_keys(doc):
    """Namen (klein) und IDs aller Materialien, die noch an Objekten
    oder Layern haengen."""
    names = set()
    ids = set()
    src_obj = Rhino.DocObjects.ObjectMaterialSource.MaterialFromObject
    for obj in all_objects(doc):
        if obj.Attributes.MaterialSource != src_obj:
            continue
        n = material_name_by_index(doc, obj.Attributes.MaterialIndex)
        if n:
            names.add(key(n))
        rm = obj.RenderMaterial
        if rm is not None:
            ids.add(rm.Id)
            names.add(key(rm.Name))
    for layer in doc.Layers:
        if layer.IsDeleted:
            continue
        n = material_name_by_index(doc, layer.RenderMaterialIndex)
        if n:
            names.add(key(n))
        rm = layer.RenderMaterial
        if rm is not None:
            ids.add(rm.Id)
            names.add(key(rm.Name))
    return names, ids


def remove_unused_originals(doc, lookup):
    """Loescht Ursprungsmaterialien (mit vorhandenem _-Ersatz), sobald
    sie an keinem Objekt und keinem Layer mehr haengen."""
    used_names, used_ids = used_material_keys(doc)
    removed, kept = [], []

    # Rendermaterialien (Materialbibliothek / Materialeditor)
    candidates = [rm for rm in doc.RenderMaterials
                  if replacement(rm.Name, lookup) is not None]
    for rm in candidates:
        if rm.Id in used_ids or key(rm.Name) in used_names:
            kept.append(rm.Name)
            continue
        name = rm.Name
        if doc.RenderMaterials.Remove(rm):
            removed.append(name)
        else:
            kept.append(name + " (Loeschen fehlgeschlagen)")

    # Verwaiste Eintraege in der Materialtabelle (z. B. aus dem OBJ-Import)
    for i in range(doc.Materials.Count - 1, -1, -1):
        mat = doc.Materials[i]
        if mat is None or mat.IsDeleted:
            continue
        if replacement(mat.Name, lookup) is None or key(mat.Name) in used_names:
            continue
        doc.Materials.DeleteAt(i)   # schlaegt fehl, falls doch noch verwendet

    return removed, kept


main()