#!/usr/bin/env python3
"""Quiz-Helper: findet zu einer Frage die passende Stelle im Skript."""
import sys
import re
import unicodedata
from pathlib import Path

STOP = set(
    "der die das und oder ein eine ist im am zum zur zu den dem des nicht mit auf "
    "fuer von wird werden sind hat haben ich du wir sie es auch als wie wenn dann "
    "sich nach vor bei aus über unter zwischen".split()
)


def load_pdf(path):
    try:
        from pypdf import PdfReader
        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    except ImportError:
        import subprocess
        try:
            out = subprocess.run(["pdftotext", "-layout", str(path), "-"],
                                 capture_output=True, text=True, check=True)
            return out.stdout
        except (FileNotFoundError, subprocess.CalledProcessError):
            sys.exit("PDF-Support fehlt: bitte 'pip install pypdf' ausfuehren "
                     "(oder 'pdftotext' installieren).")


def load_text(path):
    p = Path(path)
    if p.suffix.lower() == ".pdf":
        return load_pdf(p)
    return p.read_text(encoding="utf-8", errors="ignore")


def split_chunks(text):
    parts = re.split(r"\n\s*\n", text)
    return [c.strip() for c in parts if len(c.strip()) > 40]


def normalize(s):
    s = unicodedata.normalize("NFKD", s).replace("ß", "ss")
    return re.sub(r"[^a-z0-9]+", " ", s.lower())


def terms(s):
    return [t for t in normalize(s).split() if len(t) >= 3 and t not in STOP]


def is_toc(chunk):
    return "..." in chunk or re.search(
        r"(inhalts|abbildungs|abkuerzungs|literatur)verzeichnis", chunk, re.I) is not None


def score(question, chunk_terms, chunk):
    q = terms(question)
    if not q:
        return 0.0
    matched = [t for t in q if t in chunk_terms]
    base = len(matched) / len(q)
    weight = (sum(2 if len(t) >= 7 else 1 for t in matched)
              / sum(2 if len(t) >= 7 else 1 for t in q))
    s = 0.5 * base + 0.5 * weight
    if is_toc(chunk):
        s *= 0.3
    return s


def ocr_screen():
    try:
        import mss
        import pytesseract
        from PIL import Image
    except ImportError:
        sys.exit("Fehlt: 'pip install mss pillow pytesseract' und Tesseract-OCR installiert sein.")
    import shutil
    if not shutil.which("tesseract"):
        for p in (r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                  r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"):
            if Path(p).exists():
                pytesseract.pytesseract.tesseract_cmd = p
                break
        else:
            sys.exit("Tesseract-OCR nicht gefunden. Installiere es von "
                     "https://github.com/UB-Mannheim/tesseract/wiki (PATH + German).")
    with mss.MSS() as sct:
        shot = sct.grab(sct.monitors[1])
        img = Image.frombytes("RGB", shot.size, shot.rgb)
    return pytesseract.image_to_string(img, lang="deu+eng")


def extract_questions(ocr_text):
    lines = [l.strip() for l in ocr_text.splitlines() if l.strip()]
    blocks, cur = [], []
    for l in lines:
        if "?" in l and cur:
            blocks.append(cur); cur = []
        cur.append(l)
    if cur:
        blocks.append(cur)
    merged = []
    for b in blocks:
        if merged and "?" not in " ".join(merged[-1]):
            merged[-1].extend(b)
        else:
            merged.append(b)
    out = []
    for b in merged:
        q = " ".join(l for l in b if "?" in l) or " ".join(b[:2])
        opts = [l for l in b if re.match(r"^([A-E][).:]?\s+\S+|\d[).:]\s+\S+)", l)]
        out.append((q, opts))
    return out


def run_hotkey(script_path, data):
    try:
        from pynput import keyboard
    except ImportError:
        sys.exit("Fehlt: 'pip install pynput' fuer den Hotkey-Modus.")
    print("Hotkey-Modus aktiv: F9 = Bildschirm scannen, ESC = Ende.")

    def on_press(key):
        if key == keyboard.Key.f9:
            for i, (q, opts) in enumerate(extract_questions(ocr_screen()), 1):
                raw = q + (" | " + " | ".join(opts) if opts else "")
                print(f"\n=== Frage {i}: {q}")
                search(data, raw)
        elif key == keyboard.Key.esc:
            return False

    with keyboard.Listener(on_press=on_press) as listener:
        listener.join()


def search(data, raw):
    options = {}
    if "|" in raw:
        parts = [p.strip() for p in raw.split("|")]
        raw = parts[0]
        for p in parts[1:]:
            m = re.match(r"([A-E])\s*[).:]?\s*(.+)", p)
            if m:
                options[m.group(1)] = m.group(2)
    ranked = sorted(((score(raw, ct, c), c) for c, ct in data), reverse=True)[:3]
    for s, c in ranked:
        print(f"\n--- Treffer ({s:.0%}) ---\n{c[:600]}")
    if options:
        print("\nOptionen im Skript gefunden:")
        for k, v in options.items():
            hits = [c for c, ct in data if normalize(v) in normalize(c)]
            print(f"  {k}: {len(hits)} Abschnitte -> {v[:80]}")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    screen_mode = "--screen" in sys.argv
    hotkey_mode = "--hotkey" in sys.argv
    script_path = args[0] if args else "skript.txt"
    data = [(c, set(terms(c))) for c in split_chunks(load_text(script_path))]
    print(f"{len(data)} Abschnitte aus '{script_path}' geladen.")
    if hotkey_mode:
        run_hotkey(script_path, data)
        return
    if screen_mode:
        print("Screen-Modus: Enter = Bildschirm capture + OCR, dann Frage bestätigen, 'q' = Ende.")
    else:
        print("Frage eingeben (optional mit Optionen: 'Frage? | A text | B text ...'), leer = Ende.")
    while True:
        if screen_mode:
            cmd = input("\n[Enter]=capture, [q]=quit: ").strip().lower()
            if cmd == "q":
                break
            qs = extract_questions(ocr_screen())
            raws = []
            for i, (q, opts) in enumerate(qs, 1):
                r = q + (" | " + " | ".join(opts) if opts else "")
                print(f"\nErkannte Frage {i}: {r}")
                raws.append(input("So uebernehmen? [Enter]=ja, oder korrigieren: ").strip() or r)
        else:
            raw = input("\nFrage> ").strip()
        if screen_mode:
            for raw in raws:
                if not raw or raw.lower() == "q":
                    return
                search(data, raw)
            continue
        if not raw or raw.lower() == "q":
            break
        search(data, raw)


if __name__ == "__main__":
    main()
