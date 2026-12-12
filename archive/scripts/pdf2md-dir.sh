#!/usr/bin/env bash
# Convert every PDF in a directory to Markdown with pymupdf4llm (same engine as pdf2md-PyMuPDF4LLM.sh).
#   pdf2md-dir.sh [-f] [-j N] [-o OUTDIR] [DIR]
#     DIR     directory with the PDFs (default: current directory; not recursive)
#     -o      output directory (default: "markdown" next to DIR, i.e. DIR/../markdown)
#     -f      re-convert even if the .md is newer than its PDF
#     -j N    parallel conversions (default 4)
# Output: <OUTDIR>/<name>.md for each <name>.pdf / .PDF. A failing PDF is reported and skipped.
set -euo pipefail

PYMUPDF_PYTHON="$HOME/envs/pymupdf_env/bin/python"
FORCE=0 JOBS=4 OUTDIR=""

usage() { sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }
while getopts "fj:o:h" opt; do
  case "$opt" in
    f) FORCE=1 ;;
    j) JOBS="$OPTARG" ;;
    o) OUTDIR="$OPTARG" ;;
    h) usage 0 ;;
    *) usage 1 ;;
  esac
done
shift $((OPTIND - 1))
[ $# -le 1 ] || usage 1

SRC="$(realpath "${1:-.}")"
[ -d "$SRC" ] || { echo "Error: directory '$SRC' not found" >&2; exit 1; }
OUTDIR="$(realpath -m "${OUTDIR:-$(dirname "$SRC")/markdown}")"
[ "$OUTDIR" != "$SRC" ] || { echo "Error: output directory is the PDF directory" >&2; exit 1; }
[[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || { echo "Error: -j needs a positive number" >&2; exit 1; }
[ -x "$PYMUPDF_PYTHON" ] || { echo "Error: $PYMUPDF_PYTHON not found" >&2; exit 1; }

echo "PDFs from: $SRC"
echo "Markdown to: $OUTDIR"

"$PYMUPDF_PYTHON" - "$SRC" "$OUTDIR" "$FORCE" "$JOBS" <<'EOF'
import multiprocessing, os, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

src, out, force, jobs = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3] == "1", int(sys.argv[4])

def convert(pdf, md):
    import pymupdf4llm
    t = time.time()
    text = pymupdf4llm.to_markdown(str(pdf))
    tmp = md.with_name(md.name + ".part")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, md)              # no half-written .md if it fails midway
    return len(text), time.time() - t

pdfs = sorted(p for p in src.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
if not pdfs:
    sys.exit(f"No PDF files in {src}")
todo, skipped = [], 0
for p in pdfs:
    md = out / (p.stem + ".md")
    if not force and md.exists() and md.stat().st_mtime >= p.stat().st_mtime:
        skipped += 1
    else:
        todo.append((p, md))
out.mkdir(parents=True, exist_ok=True)
print(f"{len(pdfs)} PDFs: {len(todo)} to convert, {skipped} up to date (use -f to redo)")

ok, failed = 0, []
# "fork": Python 3.14 defaults to forkserver, which cannot re-import a script read from stdin
with ProcessPoolExecutor(max_workers=min(jobs, max(1, len(todo))), mp_context=multiprocessing.get_context("fork")) as ex:
    futs = {ex.submit(convert, p, md): p for p, md in todo}
    for f in as_completed(futs):
        p = futs[f]
        try:
            n, dt = f.result()
            ok += 1
            print(f"  ok    {p.name}  ({n} chars, {dt:.1f} s)")
        except Exception as e:
            failed.append(p.name)
            print(f"  FAIL  {p.name}: {type(e).__name__}: {e}", file=sys.stderr)

print(f"Done: {ok} converted, {skipped} skipped, {len(failed)} failed")
sys.exit(1 if failed else 0)
EOF
