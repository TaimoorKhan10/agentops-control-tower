"""Build one offline file with a CSP allowing only the two bundled scripts."""
import base64
import hashlib
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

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

# A ZIP avoids hosting redirects that open HTML in a new page instead of saving it.
if "--zip" in sys.argv[2:]:
    info = ZipInfo("runspan.html", date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = ZIP_DEFLATED
    with ZipFile(out.with_suffix(".zip"), "w") as archive:
        archive.writestr(info, page.encode("utf-8"))
