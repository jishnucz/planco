"""Import of existing DXF drawings (no AutoCAD needed).

Imported files are treated as untrusted input: size-limited, parsed with
ezdxf's recover mode, never executed, and never modified. They are shown as a
true-scale reference underlay for tracing. Supported edits are applied to a
*copy* and the copy is re-opened and audited.

Not supported: automatic conversion of line drawings into editable rooms (door
gaps merge spaces when polygonising), DWG input (needs the ODA File Converter).
"""
from __future__ import annotations

import math
from pathlib import Path

import ezdxf
from ezdxf import recover


def clean_text(t: str) -> str:
    from app.cad_rooms import clean_text as _c
    return _c(t)

MAX_BYTES = 15 * 1024 * 1024
MAX_UNDERLAY = 25_000
UNIT_TO_MM = {0: 1.0, 1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0, 14: 100.0}  # $INSUNITS


class ImportErrorUser(ValueError):
    pass


def _open(path: Path):
    if path.stat().st_size > MAX_BYTES:
        raise ImportErrorUser(f"File is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    head = path.read_bytes()[:6]
    if head.startswith(b"AC10"):
        raise ImportErrorUser("This is a DWG file. Convert it to DXF (e.g. with the ODA File Converter or 'Save As DXF' in CAD) and import the DXF.")
    try:
        doc, auditor = recover.readfile(str(path))
    except (IOError, ezdxf.DXFStructureError) as exc:
        raise ImportErrorUser(f"Not a readable DXF file: {exc}")
    return doc, auditor


def inspect_dxf(path: Path, units_override: float | None = None) -> dict:
    doc, auditor = _open(path)
    msp = doc.modelspace()
    counts: dict[str, int] = {}
    for e in msp:
        counts[e.dxftype()] = counts.get(e.dxftype(), 0) + 1
    ins = doc.header.get("$INSUNITS", 0)
    from ezdxf import bbox
    ext = bbox.extents(msp, fast=True)
    to_mm = units_override or UNIT_TO_MM.get(ins, 1.0)
    inferred_note = ""
    if not units_override and ext.has_data:
        from app.cad_rooms import infer_units
        to_mm, inferred_note = infer_units(doc, max(ext.size.x, ext.size.y))
    extents = [[ext.extmin.x * to_mm, ext.extmin.y * to_mm], [ext.extmax.x * to_mm, ext.extmax.y * to_mm]] if ext.has_data else None
    # drawings with $INSUNITS = 0/1 are often really metres (small extents): flag it
    note = ""
    if inferred_note and not inferred_note.startswith("Units from the file header"):
        note = inferred_note
    elif ext.has_data and ins in (0, 1) and max(ext.size.x, ext.size.y) < 300 and not units_override:
        note = (f"The file declares {'no units' if ins == 0 else 'inches'} but its extents ({ext.size.x:.1f} x {ext.size.y:.1f} units) "
                "look like metres. Re-import with units = metres if the drawing is in metres.")
    editable = {
        "TEXT/MTEXT content": counts.get("TEXT", 0) + counts.get("MTEXT", 0),
        "entities by layer (delete / recolour / move)": sum(counts.values()),
    }
    return {"dxfversion": doc.dxfversion, "insunits": ins, "units_to_mm": to_mm, "entity_counts": counts,
            "layers": [layer.dxf.name for layer in doc.layers], "extents_mm": extents, "audit_errors": len(auditor.errors),
            "units_note": note, "editable": editable,
            "not_editable_as_model": "Lines, arcs and polylines are not converted into rooms, walls or openings; use the underlay to trace them."}


def underlay_geometry(path: Path, to_mm: float) -> dict:
    """Flattened, true-scale geometry for drawing the underlay."""
    doc, _ = _open(path)
    lines, texts = [], []

    def add_entity(e, depth=0):
        if len(lines) + len(texts) > MAX_UNDERLAY:
            return
        t = e.dxftype()
        try:
            if t == "LINE":
                lines.append([e.dxf.start.x * to_mm, e.dxf.start.y * to_mm, e.dxf.end.x * to_mm, e.dxf.end.y * to_mm])
            elif t in ("LWPOLYLINE", "POLYLINE"):
                pts = [(p[0] * to_mm, p[1] * to_mm) for p in (e.get_points("xy") if t == "LWPOLYLINE" else [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices])]
                if getattr(e, "closed", False) or (t == "POLYLINE" and e.is_closed):
                    pts.append(pts[0])
                for a, b in zip(pts, pts[1:]):
                    lines.append([a[0], a[1], b[0], b[1]])
            elif t in ("ARC", "CIRCLE"):
                c, r = e.dxf.center, e.dxf.radius
                a0, a1 = (math.radians(e.dxf.start_angle), math.radians(e.dxf.end_angle)) if t == "ARC" else (0.0, 2 * math.pi)
                if a1 <= a0:
                    a1 += 2 * math.pi
                n = max(4, int((a1 - a0) / (math.pi / 16)))
                pts = [((c.x + r * math.cos(a0 + (a1 - a0) * i / n)) * to_mm, (c.y + r * math.sin(a0 + (a1 - a0) * i / n)) * to_mm) for i in range(n + 1)]
                for a, b in zip(pts, pts[1:]):
                    lines.append([a[0], a[1], b[0], b[1]])
            elif t in ("TEXT", "MTEXT"):
                txt = e.dxf.text if t == "TEXT" else e.plain_text()
                h = e.dxf.char_height if t == "MTEXT" else e.dxf.height
                texts.append({"x": e.dxf.insert.x * to_mm, "y": e.dxf.insert.y * to_mm, "h": h * to_mm, "text": clean_text(txt)[:80],
                              "rot": e.dxf.get("rotation", 0.0)})
            elif t in ("DIMENSION", "INSERT") and depth < 2:
                for v in e.virtual_entities():
                    add_entity(v, depth + 1)
        except (AttributeError, ValueError, ezdxf.DXFError):
            pass  # unsupported or malformed entity: skipped, reported via counts

    for e in doc.modelspace():
        add_entity(e)
    return {"lines": lines, "texts": texts, "truncated": len(lines) + len(texts) > MAX_UNDERLAY}


def edit_copy(src: Path, dst: Path, edits: list[dict]) -> dict:
    """Apply supported edits to a copy of an imported DXF. The source is never written."""
    doc, _ = _open(src)
    msp = doc.modelspace()
    report = []
    for ed in edits:
        kind = ed.get("type")
        n = 0
        if kind == "replace_text":
            find, repl = str(ed.get("find", "")), str(ed.get("replace", ""))
            if not find:
                raise ImportErrorUser("replace_text needs 'find'.")
            for e in msp.query("TEXT MTEXT"):
                if e.dxftype() == "TEXT" and find in e.dxf.text:
                    e.dxf.text = e.dxf.text.replace(find, repl)
                    n += 1
                elif e.dxftype() == "MTEXT" and find in e.text:
                    e.text = e.text.replace(find, repl)
                    n += 1
            for layout in doc.layouts:  # title blocks often live in paper space
                if layout.name == "Model":
                    continue
                for e in layout.query("TEXT MTEXT"):
                    if e.dxftype() == "TEXT" and find in e.dxf.text:
                        e.dxf.text = e.dxf.text.replace(find, repl)
                        n += 1
        elif kind == "delete_layer_entities":
            layer = ed.get("layer")
            for e in list(msp.query(f'*[layer=="{layer}"]')):
                msp.delete_entity(e)
                n += 1
        elif kind == "set_layer_color":
            layer = doc.layers.get(ed.get("layer"))
            layer.color = int(ed.get("color", 7))
            n = 1
        elif kind == "translate":
            from ezdxf.math import Matrix44
            m = Matrix44.translate(float(ed.get("dx", 0)), float(ed.get("dy", 0)), 0)
            for e in msp:
                try:
                    e.transform(m)
                    n += 1
                except (NotImplementedError, ezdxf.DXFError):
                    pass
        else:
            raise ImportErrorUser(f"Unsupported edit '{kind}'. Supported: replace_text, delete_layer_entities, set_layer_color, translate.")
        report.append({"edit": ed, "entities_changed": n})
    dst.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(dst)
    check, auditor = recover.readfile(str(dst))
    return {"edits": report, "reopened": True, "audit_errors": len(auditor.errors),
            "entities": sum(1 for _ in check.modelspace())}
