"""Turn normalized rows into Excel / CSV / JSON / HTML report / ZIP downloads."""
import base64, csv, html, io, json, tempfile, zipfile

from flask import Response, send_file
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import media
from config import COLUMNS, NUMERIC
from requests import RequestException


def _attach(body, name, mimetype):
    return Response(body, mimetype=mimetype,
                    headers={"Content-Disposition": f"attachment; filename={name}"})


def _media_cell(files, sep):
    return sep.join(f["url"] for f in files or [])


def to_json(rows):
    return _attach(json.dumps(rows, ensure_ascii=False, indent=2), "posts.json", "application/json")


def to_csv(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        clean = {}
        for k, v in row.items():
            if k == "media":
                v = _media_cell(v, " | ")
            elif isinstance(v, (dict, list)):
                v = json.dumps(v, ensure_ascii=False)
            if isinstance(v, str) and v.startswith(("=", "+", "-", "@")):
                v = "'" + v  # stop Excel running post text as a formula
            clean[k] = v
        writer.writerow(clean)
    # BOM so Excel shows Khmer text correctly
    return _attach(out.getvalue().encode("utf-8-sig"), "posts.csv", "text/csv")


def to_xlsx(rows):
    book = Workbook()
    sheet = book.active
    sheet.title = "Posts"
    sheet.append(COLUMNS)
    for row in rows:
        values = []
        for c in COLUMNS:
            v = row.get(c)
            if c == "media":
                v = _media_cell(v, "\n")
            elif isinstance(v, (dict, list)):
                v = json.dumps(v, ensure_ascii=False)
            if isinstance(v, str):
                v = ILLEGAL_CHARACTERS_RE.sub("", v)[:32767]  # Excel's cell limits
            values.append(v)
        sheet.append(values)
        for cell in sheet[sheet.max_row]:
            if cell.data_type == "f":
                cell.data_type = "s"  # post text must never run as a formula

    # Fit each column to its longest line, capped so long text wraps instead
    for i, column in enumerate(sheet.columns, 1):
        longest = max(len(line) for cell in column
                      for line in str("" if cell.value is None else cell.value).split("\n"))
        sheet.column_dimensions[get_column_letter(i)].width = min(max(longest + 2, 8), 50)
        for cell in column:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1877F2")
        cell.alignment = Alignment(vertical="center")
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    out = io.BytesIO()
    book.save(out)
    out.seek(0)
    return send_file(out, as_attachment=True, download_name="posts.xlsx")


# ---------- HTML report (media embedded inside the file) ----------
REPORT_STYLE = """<style>
 body{font-family:system-ui,"Khmer OS",sans-serif;margin:24px;background:#f0f2f5;color:#1c1e21}
 .wrap{overflow:auto;background:#fff;border:1px solid #e4e6eb;border-radius:12px}
 table{border-collapse:collapse;font-size:13px;width:100%}
 th{position:sticky;top:0;background:#1877f2;color:#fff;text-align:left;padding:10px 12px;white-space:nowrap}
 td{padding:10px 12px;border-bottom:1px solid #e4e6eb;vertical-align:top}
 td div{max-width:220px;max-height:200px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.7}
 td.wide div{width:380px;max-width:380px}
 td.num{text-align:right} td.num div{max-width:none}
 img,video{width:160px;display:block;margin-bottom:4px;border-radius:8px}
</style>"""


def _embed(url, mime):
    """Return the file as a data: URI so it lives inside the HTML (None if it fails)."""
    if not media.allowed(url):
        return None
    try:
        data = media.fetch(url)
    except RequestException:
        return None
    return f"data:{mime};base64," + base64.b64encode(data).decode()


def _media_html(files):
    parts = []
    for f in files:
        if f["type"] == "video":
            src = _embed(f["url"], "video/mp4")
            tag = f'<video controls src="{src}"'
            if f.get("audio"):
                sound = _embed(f["audio"], "audio/mp4")
                if sound:
                    tag += f' data-audio="{sound}"'
            tag += "></video>"
        else:
            src = _embed(f["url"], "image/jpeg")
            tag = f'<img src="{src}">'
        parts.append(tag if src else "(download failed)")
    return "".join(parts)


# Some Facebook videos are video-only; their sound is embedded separately.
# Attach it only after the browser confirms the video itself has no audio.
REPORT_AUDIO_JS = """<script>
document.querySelectorAll('video[data-audio]').forEach(v => {
  const a = new Audio(v.dataset.audio);
  let tries = 0, attached = false;
  const sync = () => { if (a.readyState >= 1 && Math.abs(a.currentTime - v.currentTime) > 0.12) a.currentTime = v.currentTime; };
  const attach = () => {
    if (attached) return;
    const noAudio = v.mozHasAudio === false ||
      (typeof v.webkitAudioDecodedByteCount === 'number' && v.webkitAudioDecodedByteCount === 0);
    if (!noAudio || v.paused || v.currentTime < 0.5) { if (tries++ < 8) setTimeout(attach, 800); return; }
    attached = true;
    sync();
    a.volume = v.volume; a.muted = v.muted;
    a.play().catch(() => {});
  };
  v.addEventListener('play', () => setTimeout(attach, 2000));
  v.addEventListener('pause', () => a.pause());
  v.addEventListener('ended', () => a.pause());
  v.addEventListener('seeking', sync);
  v.addEventListener('seeked', sync);
  v.addEventListener('volumechange', () => { a.volume = v.volume; a.muted = v.muted; });
  a.addEventListener('loadedmetadata', sync, {once: true});
  a.addEventListener('playing', sync);
  setInterval(() => {
    if (!v.paused && !a.paused) sync();
    if (attached && (v.mozHasAudio === true || (v.webkitAudioDecodedByteCount || 0) > 0)) {
      a.pause(); attached = false;  // the video itself turned out to have sound
    }
  }, 1000);
});
</script>"""


def to_html(rows):
    head = "".join(f"<th>{html.escape(c)}</th>" for c in COLUMNS)
    body = []
    for row in rows:
        cells = []
        for c in COLUMNS:
            v = row.get(c)
            if c == "media":
                cell = _media_html(v or [])
            else:
                if isinstance(v, (dict, list)):
                    v = json.dumps(v, ensure_ascii=False)
                cell = html.escape("" if v is None else str(v))
            cls = ' class="wide"' if c == "text" else ' class="num"' if c in NUMERIC else ""
            cells.append(f"<td{cls}><div>{cell}</div></td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    page = (f'<!doctype html><meta charset="utf-8"><title>Posts</title>{REPORT_STYLE}'
            f'<div class="wrap"><table><tr>{head}</tr>{"".join(body)}</table></div>'
            f'{REPORT_AUDIO_JS}')
    return _attach(page, "posts.html", "text/html")


def to_zip(rows):
    tmp = tempfile.TemporaryFile()
    failed = []
    with zipfile.ZipFile(tmp, "w") as z:
        for i, row in enumerate(rows, 1):
            for j, f in enumerate(row.get("media") or [], 1):
                if not media.allowed(f["url"]):
                    continue
                ext = "mp4" if f["type"] == "video" else "jpg"
                try:
                    z.writestr(f"{row['platform']}_post{i:03}_{j}.{ext}", media.fetch(f["url"]))
                except RequestException:
                    failed.append(f["url"])
        if failed:
            z.writestr("failed.txt", "\n".join(failed))
    tmp.seek(0)
    return send_file(tmp, mimetype="application/zip", as_attachment=True, download_name="media.zip")


EXPORTERS = {"xlsx": to_xlsx, "csv": to_csv, "json": to_json, "html": to_html, "zip": to_zip}
