#!/usr/bin/env bash
# PDF -> Markdown with MedGemma-2 E4B vision, one page image at a time (for scanned pages, tables, and to catch text
# that the text-layer converter pdf2md-dir.sh drops). Everything stays on this machine.
#   pdf2md-vision.sh [-f] [-k] [-d DPI] [-o OUTDIR] [-u URL] [DIR | FILE.pdf ...]
#     DIR / FILE   PDFs to convert (default: all *.pdf in the current directory; not recursive)
#     -o           output directory (default: "markdown" next to the PDF directory, as in pdf2md-dir.sh)
#     -f           re-convert even if the .md is newer than its PDF
#     -k           keep the model server running afterwards (if this script started it)
#     -d DPI       page render resolution (default 200)
#     -u URL       model server (default http://127.0.0.1:8096, profile medgemma2-e4b; started if not running)
# Output: <OUTDIR>/<name>.md (pages separated by "<!-- page N -->"). When the PDF has a text layer, each page's numbers are
# compared with it; pages where the model added or lost numbers, or hit the length limit, go to <OUTDIR>/<name>.check.txt.
set -euo pipefail

PY="$HOME/envs/pymupdf_env/bin/python"
SERVE=/home/sum/Downloads/AI-Runtime/serve.sh; PROFILE=medgemma2-e4b
URL=http://127.0.0.1:8096 FORCE=0 KEEP=0 DPI=200 OUTDIR=""

usage() { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }
while getopts "fkd:o:u:h" opt; do
  case "$opt" in
    f) FORCE=1 ;; k) KEEP=1 ;; d) DPI="$OPTARG" ;; o) OUTDIR="$OPTARG" ;; u) URL="$OPTARG" ;;
    h) usage 0 ;; *) usage 1 ;;
  esac
done
shift $((OPTIND - 1))
[[ "$DPI" =~ ^[1-9][0-9]*$ ]] || { echo "Error: -d needs a number" >&2; exit 1; }
[ -x "$PY" ] || { echo "Error: $PY not found" >&2; exit 1; }

# inputs: one directory, or one or more PDF files
PDFS=()
if [ $# -eq 0 ] || { [ $# -eq 1 ] && [ -d "$1" ]; }; then
  SRC="$(realpath "${1:-.}")"
  while IFS= read -r -d '' f; do PDFS+=("$f"); done < <(find "$SRC" -maxdepth 1 -type f -iname '*.pdf' -print0 | sort -z)
else
  for f in "$@"; do [ -f "$f" ] || { echo "Error: '$f' not found" >&2; exit 1; }; PDFS+=("$(realpath "$f")"); done
  SRC="$(dirname "${PDFS[0]}")"
fi
[ ${#PDFS[@]} -gt 0 ] || { echo "No PDF files in $SRC" >&2; exit 1; }
OUTDIR="$(realpath -m "${OUTDIR:-$(dirname "$SRC")/markdown}")"
[ "$OUTDIR" != "$SRC" ] || { echo "Error: output directory is the PDF directory" >&2; exit 1; }

# anything to do? (avoid starting the model for nothing)
TODO=0
for f in "${PDFS[@]}"; do
  b=$(basename "$f"); md="$OUTDIR/${b%.*}.md"
  head -c 1024 "$f" | grep -aq '%PDF' || continue     # not a PDF: reported as FAIL below, no reason to start the model
  if [ $FORCE = 1 ] || [ ! "$md" -nt "$f" ]; then TODO=$((TODO + 1)); fi
done
if [ $TODO = 0 ]; then echo "Nothing to convert: all PDFs up to date in $OUTDIR (use -f to redo)"; exit 0; fi

# model server: use a running one, else start the profile (and stop it again at the end unless -k)
STARTED=0
if ! curl -sf "$URL/health" > /dev/null 2>&1; then
  [ "$URL" = http://127.0.0.1:8096 ] || { echo "Error: no server at $URL" >&2; exit 1; }
  echo "Starting $PROFILE ..."
  "$SERVE" "$PROFILE" || exit 1
  STARTED=1
fi
cleanup() { if [ $STARTED = 1 ] && [ $KEEP = 0 ]; then "$SERVE" "$PROFILE" stop > /dev/null; fi; }
trap cleanup EXIT

echo "Markdown to: $OUTDIR"
"$PY" -I - "$URL" "$OUTDIR" "$FORCE" "$DPI" "${PDFS[@]}" <<'EOF'
import base64, json, os, re, sys, time, urllib.request
from pathlib import Path
import pymupdf

url, out, force, dpi = sys.argv[1], Path(sys.argv[2]), sys.argv[3] == "1", int(sys.argv[4])
pdfs = [Path(p) for p in sys.argv[5:]]
PROMPT = ("Convert this PDF page image to GitHub-flavored Markdown. Transcribe all text exactly as printed, in reading order, "
          "including numbers, units, dates and reference ranges. Keep headings, lists and tables (as Markdown tables). "
          "Do not summarize, translate, correct, add or omit anything. If the page is blank, output nothing. Output only the Markdown.")
NUM = re.compile(r"\d+(?:[.,]\d+)*")

def nums(s):
    # thousands separators and decimal commas vary between text layer and model: compare digit strings
    return {re.sub(r"[.,]", "", n) for n in NUM.findall(s)}

def convert_page(png):
    body = {"messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}},
                {"type": "text", "text": PROMPT}]}],
            "max_tokens": 4096, "temperature": 0.0, "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(url + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=900))
    c = r["choices"][0]
    md = (c["message"].get("content") or "").strip()
    md = re.sub(r"^```(?:markdown|md)?\s*\n(.*?)\n?```$", r"\1", md, flags=re.S)   # drop a wrapping code fence
    return md, c.get("finish_reason")

out.mkdir(parents=True, exist_ok=True)
done = skipped = failed = flagged_docs = 0
t_all = time.time()
for pdf in pdfs:
    md_path, chk_path = out / (pdf.stem + ".md"), out / (pdf.stem + ".check.txt")
    if not force and md_path.exists() and md_path.stat().st_mtime >= pdf.stat().st_mtime:
        skipped += 1; print(f"  skip  {pdf.name} (up to date)"); continue
    try:
        doc = pymupdf.open(pdf)
    except Exception as e:
        failed += 1; print(f"  FAIL  {pdf.name}: {e}", file=sys.stderr); continue
    t0 = time.time(); parts, issues, unchecked = [], [], 0
    print(f"  {pdf.name}: {doc.page_count} pages")
    try:
        for i, page in enumerate(doc, 1):
            png = page.get_pixmap(dpi=dpi).tobytes("png")
            md, finish = convert_page(png)
            parts.append(f"<!-- page {i} -->\n\n{md}\n")
            layer = page.get_text()
            note = []
            if finish == "length":
                note.append("output hit the length limit - page may be cut off")
            if len(layer.strip()) >= 50:
                ref, got = nums(layer), nums(md)
                extra, missing = sorted(got - ref), sorted(ref - got)
                if extra: note.append(f"numbers not in the PDF text layer: {' '.join(extra[:15])}")
                if missing: note.append(f"numbers in the PDF but not in the output: {' '.join(missing[:15])}")
            else:
                unchecked += 1
            if note: issues.append(f"page {i}: " + "; ".join(note))
            print(f"    page {i}/{doc.page_count}  {len(md)} chars" + ("  CHECK" if note else ""), flush=True)
    except Exception as e:
        failed += 1; print(f"  FAIL  {pdf.name}: {type(e).__name__}: {e}", file=sys.stderr); continue
    tmp = md_path.with_name(md_path.name + ".part")
    tmp.write_text("\n".join(parts), encoding="utf-8"); os.replace(tmp, md_path)
    if issues:
        flagged_docs += 1
        chk_path.write_text(f"{pdf.name}: pages to check against the PDF\n" + "\n".join(issues) + "\n", encoding="utf-8")
    elif chk_path.exists():
        chk_path.unlink()
    done += 1
    msg = f"  ok    {pdf.name}  ({doc.page_count} pages, {time.time() - t0:.0f} s"
    msg += f", {len(issues)} to check" if issues else ""
    msg += f", {unchecked} without text layer (numbers unchecked)" if unchecked else ""
    print(msg + ")")
print(f"Done: {done} converted, {skipped} skipped, {failed} failed, {flagged_docs} with pages to check ({time.time() - t_all:.0f} s)")
sys.exit(1 if failed else 0)
EOF
