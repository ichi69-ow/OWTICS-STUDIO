"""Pack the offline edition using the project's own translated strings and portraits."""
import base64
import io
import json
from pathlib import Path
from PIL import Image

HERE = Path(__file__).resolve().parent
GAME = HERE.parents[1]
PORTRAITS = "apollo monkey herc mermaid snow guanyin fox fairy guan thor odin witch".split()


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def build():
    words = json.loads((GAME / "src/lang_ko.json").read_text(encoding="utf-8"))
    words = {k.removeprefix("rift."): v for k, v in words.items() if k.startswith("rift.")}
    art = {}
    for name in PORTRAITS:
        with Image.open(GAME / f"assets/chibi/{name}.webp") as original:
            image = original.convert("RGBA")
            image.thumbnail((144, 144), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            image.save(buf, format="WEBP", quality=88, method=6)
        art[name] = "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    shell = (HERE / "shell.tmpl").read_text(encoding="utf-8")
    for key, name in [("STYLE", "style.css"), ("ENGINE", "engine.js"), ("FIELD", "field.js"), ("UI", "ui.js")]:
        shell = shell.replace(f"/*@{key}@*/", (HERE / name).read_text(encoding="utf-8"))
    shell = shell.replace("/*@WORDS@*/", compact(words)).replace("/*@ART@*/", compact(art))
    (HERE / "Riftwatch.html").write_text(shell, encoding="utf-8")


if __name__ == "__main__":
    build()
