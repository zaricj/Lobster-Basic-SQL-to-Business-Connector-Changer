#!/usr/bin/env python3
"""
Find and repair files that were re-saved as UTF-8 but should be ISO-8859-1.

  python fix_encoding.py scan   <dir>                  # classify files only
  python fix_encoding.py repair <dir>                  # DRY RUN (default): shows what would change
  python fix_encoding.py repair <dir> --apply          # really write (creates .bak_utf8 backups)

Options: --unmappable {skip,escape}   --ext .properties .props .conf ...   --no-recursive   --no-backup   --preview N

Handled cases
  OK-ASCII   only ASCII, nothing to do
  OK-LATIN1  not valid UTF-8 -> already ISO-8859-1, nothing to do
  UTF8       valid UTF-8 with umlauts etc.      -> re-encode as ISO-8859-1
  MOJIBAKE   double-encoded ("Ã¤" instead of "ä") -> undo, then encode as ISO-8859-1
  UTF8-BOM   UTF-8 BOM present                  -> BOM removed as well
  BROKEN     contains U+FFFD (data already lost) -> NOT touched, needs original/backup
  UNMAPPABLE chars not in ISO-8859-1 (€, Ř, – ...) -> NOT touched, listed
             with --unmappable escape: .properties/.props files get \\uXXXX escapes instead
  SKIP       binary / UTF-16
"""
import argparse
import codecs
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

DEFAULT_EXT = [".properties", ".props", ".conf", ".cfg", ".ini", ".txt"]
BACKUP_SUFFIX = ".bak_utf8"
TARGET = "iso-8859-1"
FIXABLE = {"UTF8", "MOJIBAKE", "UTF8-BOM"}
MOJI_RE = re.compile("[ÃÂâ][\u0080-\u00bf\u00a1-\u00bf\u0152-\u2122]")


def _u_escape(err):
    out = ""
    for ch in err.object[err.start:err.end]:
        cp = ord(ch)
        if cp > 0xFFFF:
            cp -= 0x10000
            out += f"\\u{0xD800 + (cp >> 10):04X}\\u{0xDC00 + (cp & 0x3FF):04X}"
        else:
            out += f"\\u{cp:04X}"
    return out, err.end


codecs.register_error("u_escape", _u_escape)
ESCAPE_EXT = {".properties", ".props"}
U_RE = re.compile(r"\\u([0-9a-fA-F]{4})")


def u_unescape(text: str) -> str:
    t = U_RE.sub(lambda m: chr(int(m.group(1), 16)), text)
    return t.encode("utf-16", "surrogatepass").decode("utf-16")


def undo_mojibake(text: str) -> str:
    """Reverse 'UTF-8 bytes were read as cp1252/latin-1 and saved as UTF-8'."""
    out = bytearray()
    for ch in text:
        try:
            out += ch.encode("cp1252")
        except UnicodeEncodeError:
            if ord(ch) < 256:
                out.append(ord(ch))
            else:
                raise
    return bytes(out).decode("utf-8")


def analyze(raw: bytes, unmappable: str = "skip", suffix: str = "") -> dict:
    res = {"status": "", "new": None, "before": None, "after": None, "note": ""}

    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        res["status"], res["note"] = "SKIP", "UTF-16"
        return res
    if b"\x00" in raw[:8192]:
        res["status"], res["note"] = "SKIP", "binary"
        return res

    bom = raw.startswith(codecs.BOM_UTF8)
    body = raw[3:] if bom else raw

    if body.isascii():
        if bom:
            res.update(status="UTF8-BOM", new=body, before=body.decode(), after=body.decode(),
                       note="only a BOM to remove")
        else:
            res["status"] = "OK-ASCII"
        return res

    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        res["status"] = "OK-LATIN1"
        return res

    if "\ufffd" in text:
        res["status"] = "BROKEN"
        res["note"] = f"{text.count(chr(0xfffd))}x U+FFFD - original bytes already lost"
        return res

    fixed, steps = text, 0
    while steps < 3:
        try:
            nxt = undo_mojibake(fixed)
        except (UnicodeError, ValueError):
            break
        if nxt == fixed:
            break
        fixed, steps = nxt, steps + 1

    escaped = []
    try:
        new = fixed.encode(TARGET)
    except UnicodeEncodeError:
        bad = sorted({c for c in fixed if ord(c) > 255})
        desc = " ".join(f"{c}(U+{ord(c):04X})" for c in bad[:10])
        if unmappable != "escape" or suffix not in ESCAPE_EXT:
            res["status"] = "UNMAPPABLE"
            res["note"] = "not in ISO-8859-1: " + desc
            return res
        if U_RE.search(fixed):
            res["status"] = "UNMAPPABLE"
            res["note"] = "has chars outside Latin-1 AND literal \\uXXXX already, not escaping: " + desc
            return res
        new = fixed.encode(TARGET, errors="u_escape")
        escaped = bad
        if u_unescape(new.decode(TARGET)) != fixed:
            res["status"] = "UNMAPPABLE"
            res["note"] = "escape round-trip failed: " + desc
            return res

    res.update(status="MOJIBAKE" if steps else ("UTF8-BOM" if bom else "UTF8"),
               new=new, before=text, after=new.decode(TARGET))
    notes = []
    if escaped:
        notes.append("escaped as \\uXXXX: " + " ".join(f"{c}->\\u{ord(c):04X}" for c in escaped[:10]))
    if steps:
        notes.append(f"undone {steps}x double-encoding")
    if bom:
        notes.append("BOM removed")
    if MOJI_RE.search(res["after"]):
        notes.append("WARNING: still looks like mojibake somewhere, check manually")
    res["note"] = ", ".join(notes)
    return res


def iter_files(root: Path, exts, recursive: bool):
    allow_all = "*" in exts
    exts = {e.lower() if e.startswith(".") else "." + e.lower() for e in exts}
    for p in sorted(root.rglob("*") if recursive else root.glob("*")):
        if not p.is_file() or p.name.endswith(BACKUP_SUFFIX):
            continue
        if allow_all or p.suffix.lower() in exts:
            yield p


def preview(res: dict, limit: int):
    before = res["before"].splitlines()
    after = res["after"].splitlines()
    shown = 0
    for i, (b, a) in enumerate(zip(before, after), 1):
        if b.isascii() and a.isascii():
            continue
        if shown >= limit:
            print("      ...")
            break
        if b == a:
            print(f"      L{i}: {a.strip()[:110]}   (text same, only bytes change)")
        else:
            print(f"      L{i}: - {b.strip()[:110]}")
            print(f"      {' ' * len(str(i))}   + {a.strip()[:110]}")
        shown += 1


def write_fixed(path: Path, res: dict, backup: bool):
    if backup:
        shutil.copy2(path, path.with_name(path.name + BACKUP_SUFFIX))
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(res["new"])
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    # verify what is really on disk
    check = path.read_bytes()
    if check != res["new"] or check.decode(TARGET) != res["after"]:
        raise RuntimeError(f"verification failed for {path}")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["scan", "repair"])
    ap.add_argument("directory", type=Path)
    ap.add_argument("--ext", nargs="+", default=DEFAULT_EXT, help="file extensions, '*' = all files")
    ap.add_argument("--unmappable", choices=["skip", "escape"], default="skip",
                    help="chars outside ISO-8859-1: skip file (default) or write \\uXXXX (.properties/.props only)")
    ap.add_argument("--no-recursive", action="store_true")
    ap.add_argument("--apply", action="store_true", help="repair: really write files (default is dry run)")
    ap.add_argument("--no-backup", action="store_true")
    ap.add_argument("--preview", type=int, default=5, help="max changed lines shown per file")
    ap.add_argument("-v", "--verbose", action="store_true", help="scan: also list OK files")
    args = ap.parse_args()

    if not args.directory.is_dir():
        sys.exit(f"Not a directory: {args.directory}")

    counts, errors = {}, 0
    dry = args.mode == "repair" and not args.apply
    if args.mode == "repair":
        print("== DRY RUN, nothing is written ==" if dry else "== APPLY: writing files ==")

    for path in iter_files(args.directory, args.ext, not args.no_recursive):
        try:
            res = analyze(path.read_bytes(), args.unmappable, path.suffix.lower())
        except OSError as e:
            print(f"[ERROR     ] {path}: {e}")
            errors += 1
            continue
        st = res["status"]
        counts[st] = counts.get(st, 0) + 1

        if st.startswith("OK") and not args.verbose:
            continue
        print(f"[{st:<10}] {path}" + (f"  ({res['note']})" if res["note"] else ""))

        if args.mode == "repair" and st in FIXABLE:
            preview(res, args.preview)
            if args.apply:
                try:
                    write_fixed(path, res, backup=not args.no_backup)
                    print("      -> fixed & verified")
                except Exception as e:
                    errors += 1
                    print(f"      -> FAILED: {e}")

    print("\nSummary:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "no files found")
    todo = sum(counts.get(s, 0) for s in FIXABLE)
    if args.mode == "scan" or dry:
        print(f"{todo} file(s) would be repaired." + (" Run again with --apply to write." if dry and todo else ""))
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()