"""Build one offline file with a CSP allowing only the two bundled scripts."""
import base64
import hashlib
from pathlib import Path
import sys

source = Path(__file__).resolve().parent
if (source / "dist").is_dir():
    source /= "dist"
page = (source / "index.html").read_text(encoding="utf-8")
css = (source / "style.css").read_text(encoding="utf-8")
page = page.replace('<link rel="stylesheet" href="style.css">', "<style>"+css+"</style>")
scripts = []
hashes = []
for name in ("engine.js", "app.js"):
    code = (source / name).read_text(encoding="utf-8")
    if "</script" in code.lower():
        raise ValueError("inline script terminator")
    digest = hashlib.sha256(code.encode("utf-8")).digest()
    hashes.append("'sha256-" + base64.b64encode(digest).decode("ascii") + "'")
    scripts.append("<script>"+code+"</script>")
    page = page.replace(f'<script defer src="{name}"></script>', "")
page = page.replace("script-src 'self'", "script-src "+" ".join(hashes))
page = page.replace("</body>", "".join(scripts)+"</body>")
out = Path(sys.argv[1]) if len(sys.argv)>1 else source / "runspan.html"
with out.open("w", encoding="utf-8", newline="\n") as stream:
    stream.write(page)
