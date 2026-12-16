"""Turn normalized rows into Excel / CSV / JSON / HTML report / ZIP downloads."""
import base64, csv, html, io, json, math, re, tempfile, unicodedata, zipfile
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from flask import Response, send_file
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.chart import BarChart, PieChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.series import DataPoint
from openpyxl.formatting.rule import CellIsRule, DataBarRule
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

import media
from config import COLUMNS, NUMERIC
from requests import RequestException


def _attach(body, name, mimetype):
    # filename* carries non-Latin names (e.g. Khmer pages); the plain filename is
    # the ASCII fallback for old browsers. Both must be quoted.
    ascii_name = re.sub(r"[^A-Za-z0-9._+-]", "_", name)
    stem, _, ext = ascii_name.rpartition(".")
    if not re.search(r"[A-Za-z0-9]", stem):  # name had no Latin letters at all
        ascii_name = f"download.{ext}"
    return Response(body, mimetype=mimetype, headers={
        "Content-Disposition":
            f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name, safe='')}"})


def _slug(text):
    """A page name that is safe in a file name, on every OS.

    Keeps letters in any script (including Khmer vowel signs, which are
    combining marks), digits and a few harmless separators; drops emoji and
    characters Windows/macOS reject.
    """
    keep = []
    for ch in str(text or ""):
        cat = unicodedata.category(ch)
        if cat[0] in "LMN" or ch in " .+-_()&,'":
            keep.append(ch)
        elif ch.isspace():
            keep.append(" ")
    name = re.sub(r"\s+", " ", "".join(keep)).strip(" .")
    if name.upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                        *(f"LPT{i}" for i in range(1, 10))}:
        name = f"page {name}"  # reserved device names on Windows
    return name[:60].strip(" .")


def _account_name(rows):
    """The account(s) in these rows, for the download file name (e.g. 'nike')."""
    names = []
    for row in rows:
        name = _slug(row.get("author"))
        if name and name not in names:
            names.append(name)
    if not names:
        return _slug(next((str(r.get("platform") or "").capitalize() for r in rows
                           if r.get("platform")), "")) or "posts"
    if len(names) > 2:  # a long merged list would make an unusable file name
        return " + ".join(names[:2]) + f" +{len(names) - 2}"
    return " + ".join(names)


def _filename(rows, label, ext):
    """Downloads are named after the account, e.g. 'nike_Postraw.xlsx'."""
    return f"{_account_name(rows)}_{label}.{ext}"


def _media_cell(files, sep):
    return sep.join(f["url"] for f in files or [])


def to_json(rows):
    return _attach(json.dumps(rows, ensure_ascii=False, indent=2),
                   _filename(rows, "Posts", "json"), "application/json")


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
    return _attach(out.getvalue().encode("utf-8-sig"), _filename(rows, "Posts", "csv"), "text/csv")


# ---------- Excel report ----------
UTC_OFFSET_HOURS = 7  # Cambodia (UTC+7). Change this if you want other local times in the sheet.
BRAND = {"facebook": "1877F2", "tiktok": "FE2C55"}
NAVY, LIGHT, STRIPE, LINE = "0B1F4B", "EEF3FF", "F7F9FD", "D9E0EE"
TYPE_FILL = {"Video": "E9E0FF", "Photo": "DDF5E8", "Text": "ECEFF4"}
MAX_LINK = 2000  # Excel drops hyperlinks longer than ~2080 characters
THIN = Side(style="thin", color=LINE)
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def _fill(color):
    return PatternFill("solid", fgColor=color)


def _text(cell, value, limit=32767):
    """Put user text in a cell as plain text (never a formula) and strip characters Excel rejects."""
    value = ILLEGAL_CHARACTERS_RE.sub("", "" if value is None else str(value))[:limit]
    cell.value = value
    if cell.data_type == "f":
        cell.data_type = "s"


def _link(cell, label, url):
    cell.value = label
    if url and len(url) <= MAX_LINK:
        cell.hyperlink = url
        cell.font = Font(color="0563C1", underline="single")


def _local_time(iso):
    """'2026-12-13T02:31:15.000Z' -> a real Excel date/time in local time (or the original text)."""
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return t.astimezone(timezone(timedelta(hours=UTC_OFFSET_HOURS))).replace(tzinfo=None)
    except ValueError:
        return iso or ""


def _media_label(files):
    photos = sum(f["type"] == "photo" for f in files)
    videos = sum(f["type"] == "video" for f in files)
    parts = []
    if videos:
        parts.append(f"{videos} video" + ("s" if videos > 1 else ""))
    if photos:
        parts.append(f"{photos} photo" + ("s" if photos > 1 else ""))
    return " + ".join(parts) or "—"


def _row_height(text):
    """Enough height for the post text (about 60 characters per line), within sensible limits."""
    lines = sum(max(1, math.ceil(len(line) / 55)) for line in str(text or "").split("\n"))
    return max(36, min(lines * 20, 120))


# 3 big categories and their 13 pages. Edit pages here only.
CATEGORIES = [  # (category, pages, colour)
    ("CMLD Main Page", ["CMLD"], "2878E8"),
    ("Sale Page", ["Thida", "Mouyky", "Sopheakna", "Monika"], "E84C70"),
    ("Project Page", ["GLM 271", "GPPC", "LM 60M", "LM 271", "PL 6A", "PL 50M", "PL 598", "PL PCT"], "10A879"),
]
CONTENT_TYPES = ("House Review", "Promotion", "Project Review", "Event", "Location",
                 "Testimonial", "Construction", "Lifestyle", "Branding")
MAX_WEEKS = 26  # the weekly section shows at most this many (latest) weeks
# one fixed colour per content type, so both charts use the same colour for the same type
TYPE_COLORS = dict(zip(CONTENT_TYPES, ("2563EB", "F97316", "10B981", "EF4444", "8B5CF6",
                                       "14B8A6", "78716C", "EC4899", "EAB308")))

POST_COLS = [  # (key, header, width) - the order here is the order in Excel
    ("no", "No", 6), ("platform", "Platform", 11), ("author", "Account", 20),
    ("posted", "Posted", 21), ("exported", "Exported on", 21), ("type", "Type", 10),
    ("text", "Post content", 62), ("page", "Page (fill in)", 18), ("main_category", "Category (auto)", 18),
    ("manual", "Content type (fill in)", 24), ("media", "Media", 15),
    ("likes", "Likes", 10), ("comments", "Comments", 11), ("shares", "Shares", 10), ("views", "Views", 11),
    ("engagement", "Engagement", 13), ("rate", "Eng. rate", 10), ("link", "Post link", 12),
]
COL = {key: i for i, (key, _, _) in enumerate(POST_COLS, 1)}


def L(key):
    """Excel column letter of a Posts column, e.g. L('likes') -> 'J'."""
    return get_column_letter(COL[key])


def _fit_width(ws, landscape=True):
    """Print/PDF: shrink to one page wide instead of cutting columns onto extra pages."""
    ws.page_setup.orientation = "landscape" if landscape else "portrait"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def _header(ws, row, titles, color):
    for c, title in enumerate(titles, 1):
        cell = ws.cell(row=row, column=c, value=title)
        cell.font = Font(bold=True, color="FFFFFF", size=11)
        cell.fill = _fill(color)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BOX
    ws.row_dimensions[row].height = 30


def _posts_sheet(ws, rows, color, exported):
    ws.title = "Posts"
    _header(ws, 1, [h for _, h, _ in POST_COLS], color)
    for key in ("page", "manual"):
        ws.cell(1, COL[key]).fill = _fill("F59E0B")  # amber = "you fill this one in"
    for i, (_, _, width) in enumerate(POST_COLS, 1):
        ws.column_dimensions[get_column_letter(i)].width = width

    left = {COL[k] for k in ("author", "text", "page", "main_category", "manual", "media")}
    numbers = {COL[k] for k in ("likes", "comments", "shares", "views", "engagement", "rate")}
    for r, row in enumerate(rows, 2):
        files = row.get("media") or []
        put = lambda key, value=None: ws.cell(r, COL[key], value)
        put("no", row["no"])
        _text(put("platform"), (row.get("platform") or "").capitalize())
        _text(put("author"), row.get("author"))
        put("posted", _local_time(row.get("time"))).number_format = "dd mmm yyyy, hh:mm AM/PM"
        put("exported", exported).number_format = "dd mmm yyyy, hh:mm AM/PM"
        _text(put("type"), row.get("type"))
        _text(put("text"), row.get("text"))
        usable = next((f["url"] for f in files if len(f["url"]) <= MAX_LINK), None)  # first link Excel can keep
        _link(put("media"), _media_label(files), usable)
        for key in ("likes", "comments", "shares", "views"):
            put(key, row.get(key) or 0).number_format = "#,##0"
        put("engagement", f"={L('likes')}{r}+{L('comments')}{r}+{L('shares')}{r}").number_format = "#,##0"
        put("rate", f'=IFERROR({L("engagement")}{r}/{L("views")}{r},"")').number_format = "0.0%"
        _link(put("link"), "Open post" if row.get("url") else "", row.get("url"))

        stripe = _fill(STRIPE) if r % 2 == 1 else None
        for c in range(1, len(POST_COLS) + 1):
            cell = ws.cell(r, c)
            cell.border = BOX
            if stripe:
                cell.fill = stripe
            cell.alignment = Alignment(
                vertical="top" if c == COL["text"] else "center", wrap_text=(c in (COL["text"], COL["manual"])),
                horizontal="left" if c in left else "right" if c in numbers else "center")
        kind = put("type")
        kind.fill = _fill(TYPE_FILL.get(row.get("type"), STRIPE))
        kind.font = Font(bold=True)
        # Excel fills the category from the chosen page
        cell_page = f"{L('page')}{r}"
        (main_name, main_pages, _), (sale_name, sale_pages, _), (project_name, _, _) = CATEGORIES
        is_sale = ",".join(f'{cell_page}="{p}"' for p in sale_pages)
        put("main_category").value = (f'=IF({cell_page}="","",IF({cell_page}="{main_pages[0]}","{main_name}",'
                                      f'IF(OR({is_sale}),"{sale_name}","{project_name}")))')
        put("page").fill = _fill("FFF1D6")
        put("manual").fill = _fill("FFF8DC")
        ws.row_dimensions[r].height = _row_height(row.get("text"))

    # Two dropdowns: choose the page (category is automatic), then the content type.
    last = len(rows) + 1
    page_list = ",".join(p for _, pages, _ in CATEGORIES for p in pages)
    page_pick = DataValidation(
        type="list", allow_blank=True, showErrorMessage=True, formula1=f'"{page_list}"',
        errorTitle="Choose a page", error="Choose a page from the list.",
        showInputMessage=True, promptTitle="Page", prompt="Which page is this post from?")
    content_pick = DataValidation(
        type="list", allow_blank=True, showErrorMessage=True, formula1=f'"{",".join(CONTENT_TYPES)}"',
        errorTitle="Choose a content type", error="Choose one of the nine content types.",
        showInputMessage=True, promptTitle="Content type", prompt="Choose the specific type of content.")
    ws.add_data_validation(page_pick)
    ws.add_data_validation(content_pick)
    page_pick.add(f"{L('page')}2:{L('page')}{last}")
    content_pick.add(f"{L('manual')}2:{L('manual')}{last}")

    # in-cell bars make the best posts jump out
    for key, bar in (("likes", "F9A8B8"), ("views", "C4B5FD"), ("engagement", "9DC3FF")):
        ws.conditional_formatting.add(
            f"{L(key)}2:{L(key)}{last}",
            DataBarRule(start_type="num", start_value=0, end_type="max", color=bar, showValue=True))
    ws.sheet_view.showGridLines = False
    ws.freeze_panes = "D2"  # header + No/Platform/Account stay visible while scrolling
    ws.auto_filter.ref = f"A1:{get_column_letter(len(POST_COLS))}{last}"
    _fit_width(ws)
    ws.print_title_rows = "1:1"


def _tint(hex_color, amount=0.88):
    """Blend a colour with white (0 = same colour, 1 = white)."""
    rgb = [int(hex_color[i:i + 2], 16) for i in (0, 2, 4)]
    return "".join(f"{round(v + (255 - v) * amount):02X}" for v in rgb)


def _merge(ws, row, c1, c2):
    if c2 > c1:
        ws.merge_cells(start_row=row, start_column=c1, end_row=row, end_column=c2)


def _card(ws, row, col, label, formula, color, width=3):
    """A dashboard-style KPI tile: coloured label bar on top, big number below (`width` columns wide)."""
    end = col + width - 1
    gap = Side(style="thick", color="FFFFFF")  # white edges act as the gap between tiles
    for r, fill in ((row, color), (row + 1, _tint(color))):
        _merge(ws, r, col, end)
        for c in range(col, end + 1):
            cell = ws.cell(r, c)
            cell.fill = _fill(fill)
            cell.border = Border(left=gap if c == col else None, right=gap if c == end else None)
    top = ws.cell(row, col, label)
    top.font = Font(name="Segoe UI", bold=True, size=10, color="FFFFFF")
    top.alignment = Alignment(horizontal="center", vertical="center")
    big = ws.cell(row + 1, col, formula)
    big.font = Font(name="Segoe UI", bold=True, size=24, color=color)
    big.alignment = Alignment(horizontal="center", vertical="center")
    big.number_format = "#,##0"
    ws.row_dimensions[row].height = 22
    ws.row_dimensions[row + 1].height = 46


def _summary_sheet(ws, rows, color):
    ws.title = "Summary"
    ws.sheet_view.showGridLines = False
    n = len(rows) + 1
    rng = lambda key: f"Posts!{L(key)}2:{L(key)}{n}"
    for i in range(13):  # the page table below uses columns A-M
        ws.column_dimensions[get_column_letter(i + 1)].width = 13

    ws.column_dimensions["A"].width = 18
    ws["A1"] = "Social Posts Report"
    ws["A1"].font = Font(name="Segoe UI", bold=True, size=22, color=NAVY)
    ws.row_dimensions[1].height = 36
    names = list(dict.fromkeys(r.get("author") for r in rows if r.get("author")))[:3]
    platforms = list(dict.fromkeys((r.get("platform") or "").capitalize() for r in rows))
    now = datetime.now(timezone(timedelta(hours=UTC_OFFSET_HOURS))).strftime("%d %b %Y, %I:%M %p")
    dates = [t for t in (_local_time(r.get("time")) for r in rows) if isinstance(t, datetime)]
    span = f"  ·  posts from {min(dates):%d %b %Y} to {max(dates):%d %b %Y}" if dates else ""
    _text(ws["A2"], f"{' + '.join(platforms)}  ·  {', '.join(names)}{span}  ·  generated {now}")
    ws["A2"].font = Font(name="Segoe UI", color="6B7A99")

    # --- KPI tiles
    tiles = [  # (row, first column, width in columns, label, formula, colour)
        # row 1: three tiles, 4 columns each
        (4, 1, 4, "TOTAL POSTS", f"=COUNTA({rng('no')})", color),
        (4, 5, 4, "VIDEO POSTS", f'=COUNTIF({rng("type")},"Video")', "8B5CF6"),
        (4, 9, 4, "PHOTO POSTS", f'=COUNTIF({rng("type")},"Photo")', "10B981"),
        # row 2: three tiles, 4 columns each
        (7, 1, 4, "TOTAL LIKES", f"=SUM({rng('likes')})", "F43F5E"),
        (7, 5, 4, "TOTAL COMMENTS", f"=SUM({rng('comments')})", "F59E0B"),
        (7, 9, 4, "TOTAL SHARES", f"=SUM({rng('shares')})", "0EA5E9"),
        # row 3: two wide tiles, 6 columns each
        (10, 1, 6, "TOTAL VIEWS", f"=SUM({rng('views')})", "7C4DFF"),
        (10, 7, 6, "AVG LIKES / POST", f"=IFERROR(AVERAGE({rng('likes')}),0)", "EC4899"),
    ]
    for row, col, width, label, formula, tile_color in tiles:
        _card(ws, row, col, label, formula, tile_color, width)
    ws.row_dimensions[6].height = ws.row_dimensions[9].height = 8  # thin gaps between tile rows

    # --- post types table (also feeds the pie chart)
    TY = 13  # title row of the "Post types" table (tiles end at row 11)
    ws.cell(TY, 1, "Post types").font = Font(name="Segoe UI", bold=True, size=13, color=NAVY)
    _header(ws, TY + 1, ["Type", "Posts", "Avg likes", "Avg views", "Avg comments"], color)
    type_colors = {"Video": "8B5CF6", "Photo": "10B981"}
    for r, kind in enumerate(("Video", "Photo"), TY + 2):
        ws.cell(r, 1, kind).font = Font(bold=True, color="FFFFFF")
        ws.cell(r, 1).fill = _fill(type_colors[kind])
        ws.cell(r, 2, f"=COUNTIF({rng('type')},A{r})")
        for c, col in ((3, "likes"), (4, "views"), (5, "comments")):
            ws.cell(r, c, f"=IFERROR(AVERAGEIF({rng('type')},A{r},{rng(col)}),0)")
        for c in range(1, 6):
            cell = ws.cell(r, c)
            cell.border = BOX
            cell.alignment = Alignment(horizontal="center", vertical="center")
            if c > 1:
                cell.number_format = "#,##0"
                cell.fill = _fill(STRIPE if r % 2 else "FFFFFF")

    # --- charts
    pie = PieChart()
    pie.title = "Post types"
    pie.add_data(Reference(ws, min_col=2, min_row=TY + 1, max_row=TY + 3), titles_from_data=True)
    pie.set_categories(Reference(ws, min_col=1, min_row=TY + 2, max_row=TY + 3))
    for i, kind in enumerate(("Video", "Photo")):
        point = DataPoint(idx=i)
        point.graphicalProperties.solidFill = type_colors[kind]
        pie.series[0].dPt.append(point)
    pie.dataLabels = DataLabelList()
    pie.dataLabels.showPercent = True
    pie.dataLabels.showVal = pie.dataLabels.showCatName = pie.dataLabels.showSerName = False
    pie.dataLabels.showLegendKey = False
    pie.legend.position = "b"
    pie.width, pie.height = 9.5, 7.5
    ws.add_chart(pie, f"A{TY + 6}")

    posts = ws.parent["Posts"]
    bars = BarChart()
    bars.type, bars.grouping, bars.overlap, bars.gapWidth = "col", "stacked", 100, 50
    bars.title = "Likes, comments & shares per post"
    bars.add_data(Reference(posts, min_col=COL['likes'], max_col=COL['shares'], min_row=1, max_row=n), titles_from_data=True)
    bars.set_categories(Reference(posts, min_col=COL['no'], min_row=2, max_row=n))
    for series, tint in zip(bars.series, ("F43F5E", "F59E0B", "0EA5E9")):
        series.graphicalProperties.solidFill = tint
        series.graphicalProperties.line.solidFill = tint
    bars.x_axis.title, bars.y_axis.numFmt = "Post no.", "#,##0"
    bars.x_axis.delete = bars.y_axis.delete = False
    bars.legend.position = "b"
    bars.width, bars.height = 21, 7.5
    ws.add_chart(bars, f"E{TY + 6}")

    # --- videos by page and content type: ONE table for all 13 pages (video posts only)
    SEC = TY + 22  # first row of this section (the two charts above end 2 rows earlier)
    ws.cell(SEC, 1, "Videos by page and content type").font = Font(name="Segoe UI", bold=True, size=13, color=NAVY)
    ws.cell(SEC + 1, 1, "On the Posts sheet, choose a Page and a Content type for each post. "
                        "This table counts Video posts only.").font = Font(italic=True, color="6B7A99", size=9)
    head_row = SEC + 2
    first_type, last_type = 3, 2 + len(CONTENT_TYPES)          # content types: columns C..K
    total_col, top_col = last_type + 1, last_type + 2          # Total videos = L, Top content type = M
    t1, t2 = get_column_letter(first_type), get_column_letter(last_type)
    _header(ws, head_row, ["Category", "Page", *CONTENT_TYPES, "Total videos", "Top content type"], color)
    page_range, content_range, type_range = rng("page"), rng("manual"), rng("type")

    def style_row(r, fill, bold=False):
        for c in range(1, top_col + 1):
            cell = ws.cell(r, c)
            cell.border, cell.fill = BOX, _fill(fill)
            cell.font = Font(bold=bold or c in (1, total_col, top_col), color=NAVY)
            cell.alignment = Alignment(horizontal="left" if c <= 2 else "center", vertical="center")
        ws.row_dimensions[r].height = 20

    def top_type(r):
        """Name of the content type with the most videos in this row ('-' when none are tagged yet)."""
        return (f'=IF(MAX({t1}{r}:{t2}{r})=0,"-",INDEX(${t1}${head_row}:${t2}${head_row},'
                f'MATCH(MAX({t1}{r}:{t2}{r}),{t1}{r}:{t2}{r},0)))')

    r = head_row + 1
    total_rows, page_rows = [], []  # one total row per category / every page row
    for name, pages, tint in CATEGORIES:
        first = r
        for page in pages:
            ws.cell(r, 2, page)
            for c in range(first_type, last_type + 1):
                ws.cell(r, c, f'=COUNTIFS({page_range},$B{r},{content_range},{get_column_letter(c)}${head_row},{type_range},"Video")')
            ws.cell(r, total_col, f'=COUNTIFS({page_range},$B{r},{type_range},"Video")')
            ws.cell(r, top_col, top_type(r))
            style_row(r, "FFFFFF")
            page_rows.append(r)
            r += 1
        if len(pages) > 1:
            ws.cell(r, 2, "Total")
            for c in range(first_type, total_col + 1):
                col = get_column_letter(c)
                ws.cell(r, c, f"=SUM({col}{first}:{col}{r - 1})")
            ws.cell(r, top_col, top_type(r))
            style_row(r, _tint(tint, 0.8), bold=True)
            r += 1
        total_rows.append(r - 1)
        for rr in range(first, r):  # the category name sits in one merged cell beside its pages
            ws.cell(rr, 1).fill = _fill(tint)
        ws.cell(first, 1, name)
        if r - 1 > first:
            ws.merge_cells(start_row=first, start_column=1, end_row=r - 1, end_column=1)
        ws.cell(first, 1).font = Font(bold=True, color="FFFFFF")
        ws.cell(first, 1).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    all_row = r
    ws.cell(r, 1, "All pages")
    for c in range(first_type, total_col + 1):
        col = get_column_letter(c)
        ws.cell(r, c, "=" + "+".join(f"{col}{t}" for t in total_rows))
    ws.cell(r, top_col, top_type(r))
    style_row(r, "DCE6F5", bold=True)
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)

    # --- chart data: one row per page (no total rows), kept to the right of the report (column O onward)
    data_col = top_col + 2
    ws.column_dimensions[get_column_letter(data_col)].width = 14
    for j in range(1, len(CONTENT_TYPES) + 1):
        ws.column_dimensions[get_column_letter(data_col + j)].width = 14
    ws.cell(head_row - 1, data_col, "Chart data (feeds chart 1 - do not edit)").font = Font(italic=True, color="6B7A99")
    ws.cell(head_row, data_col, "Page")
    for j, content in enumerate(CONTENT_TYPES, 1):
        ws.cell(head_row, data_col + j, content)
    for i, pr in enumerate(page_rows, 1):
        ws.cell(head_row + i, data_col, f"=B{pr}")
        for j in range(len(CONTENT_TYPES)):
            ws.cell(head_row + i, data_col + 1 + j, f"={get_column_letter(first_type + j)}{pr}")
    for c in range(data_col, data_col + len(CONTENT_TYPES) + 1):
        ws.cell(head_row, c).font = Font(bold=True, color="6B7A99")

    # --- chart 1: one stacked bar per page, one colour per content type
    chart_row = all_row + 3
    stack = BarChart()
    stack.type, stack.grouping, stack.overlap, stack.gapWidth = "col", "stacked", 100, 50
    stack.title = "Videos per page, by content type"
    stack.add_data(Reference(ws, min_col=data_col + 1, max_col=data_col + len(CONTENT_TYPES),
                             min_row=head_row, max_row=head_row + len(page_rows)), titles_from_data=True)
    stack.set_categories(Reference(ws, min_col=data_col, min_row=head_row + 1, max_row=head_row + len(page_rows)))
    for series, content in zip(stack.series, CONTENT_TYPES):
        series.graphicalProperties.solidFill = TYPE_COLORS[content]
        series.graphicalProperties.line.solidFill = TYPE_COLORS[content]
    stack.x_axis.delete = stack.y_axis.delete = False
    stack.y_axis.numFmt, stack.y_axis.title = "0", "Videos"
    stack.legend.position = "b"
    stack.width, stack.height = 18, 9.5
    ws.add_chart(stack, f"A{chart_row}")

    # --- chart 2: total videos of each content type, all pages together (reads the "All pages" row)
    total = BarChart()
    total.type, total.gapWidth, total.title = "col", 50, "Total videos by content type (all pages)"
    total.add_data(Reference(ws, min_col=first_type, max_col=last_type, min_row=all_row), from_rows=True, titles_from_data=False)
    total.set_categories(Reference(ws, min_col=first_type, max_col=last_type, min_row=head_row))
    for idx, content in enumerate(CONTENT_TYPES):
        point = DataPoint(idx=idx)
        point.graphicalProperties.solidFill = TYPE_COLORS[content]
        total.series[0].dPt.append(point)
    total.dataLabels = DataLabelList()
    total.dataLabels.showVal = True
    total.dataLabels.showSerName = total.dataLabels.showCatName = total.dataLabels.showLegendKey = False
    total.legend = None
    total.x_axis.delete = total.y_axis.delete = False
    total.y_axis.numFmt = "0"
    total.width, total.height = 15, 9.5
    ws.add_chart(total, f"H{chart_row}")

    # --- weekly posting: how often each MAIN category posts, and which content types (video posts only)
    cat_range, posted_range = rng("main_category"), rng("posted")
    weeks = []
    if dates:
        monday = lambda d: (d - timedelta(days=d.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        day = monday(min(dates))
        while day <= monday(max(dates)):
            weeks.append(day)
            day += timedelta(days=7)
        weeks = weeks[-MAX_WEEKS:]
    W, n_types, wk_end = len(weeks), len(CONTENT_TYPES), chart_row + 19

    def in_week(d):  # COUNTIFS criteria: the post was published from Monday d up to the next Monday
        start = f"DATE({d.year},{d.month},{d.day})"
        return f'{posted_range},">="&{start},{posted_range},"<"&{start}+7'

    if W:
        WK = chart_row + 20
        ws.cell(WK, 1, "Weekly posting by main category").font = Font(name="Segoe UI", bold=True, size=13, color=NAVY)
        ws.cell(WK + 1, 1, "Weeks start on Monday. Video posts only. A red 0 means that category posted no video that week."
                ).font = Font(italic=True, color="6B7A99", size=9)

        # (1) schedule check: one row per week, one column per main category
        sh = WK + 2
        cat_names = [name for name, _, _ in CATEGORIES]
        _header(ws, sh, ["Week of (Mon)", *cat_names, "Total videos", "Categories posting"], color)
        ws.row_dimensions[sh].height = 32
        first_w, last_w = sh + 1, sh + W
        for i, d in enumerate(weeks):
            r = first_w + i
            ws.cell(r, 1, f"{d:%d %b}")
            for j, name in enumerate(cat_names):
                ws.cell(r, 2 + j, f'=COUNTIFS({cat_range},"{name}",{type_range},"Video",{in_week(d)})')
            ws.cell(r, 5, f"=SUM(B{r}:D{r})")
            ws.cell(r, 6, f'=COUNTIF(B{r}:D{r},">0")&" of {len(cat_names)}"')
        ws.cell(last_w + 1, 1, "Total videos")
        ws.cell(last_w + 2, 1, "Weeks with none")
        for c in range(2, 6):
            col = get_column_letter(c)
            ws.cell(last_w + 1, c, f"=SUM({col}{first_w}:{col}{last_w})")
            if c < 5:
                ws.cell(last_w + 2, c, f"=COUNTIF({col}{first_w}:{col}{last_w},0)")
        for r in range(first_w, last_w + 3):
            extra = r > last_w
            for c in range(1, 7):
                cell = ws.cell(r, c)
                cell.border = BOX
                cell.fill = _fill("DCE6F5" if extra else (STRIPE if r % 2 else "FFFFFF"))
                cell.font = Font(bold=extra or c == 1, color=NAVY)
                cell.alignment = Alignment(horizontal="left" if c == 1 else "center", vertical="center")
            ws.row_dimensions[r].height = 20
        ws.conditional_formatting.add(
            f"B{first_w}:D{last_w}",
            CellIsRule(operator="equal", formula=["0"], font=Font(bold=True, color="B42343"),
                       fill=PatternFill(start_color="FFD6DC", end_color="FFD6DC", fill_type="solid")))

        pulse = BarChart()  # videos per week, one colour per main category
        pulse.type, pulse.gapWidth, pulse.title = "col", 60, "Videos per week by main category"
        pulse.add_data(Reference(ws, min_col=2, max_col=4, min_row=sh, max_row=last_w), titles_from_data=True)
        pulse.set_categories(Reference(ws, min_col=1, min_row=first_w, max_row=last_w))
        for series, (_, _, tint) in zip(pulse.series, CATEGORIES):
            series.graphicalProperties.solidFill = tint
            series.graphicalProperties.line.solidFill = tint
        pulse.x_axis.delete = pulse.y_axis.delete = False
        pulse.y_axis.numFmt = "0"
        pulse.legend.position = "b"
        pulse.width, pulse.height = 12.5, 7
        ws.add_chart(pulse, f"H{sh}")

        # (2) one chart per main category, side by side like the KPI tiles: each bar = one week,
        #     stacked by content type. Their numbers sit in the detail tables just below.
        CR = sh + max(W + 3, 14) + 2
        ws.cell(CR - 1, 1, "Each bar is one week, split by content type. An empty slot means no video that week."
                ).font = Font(italic=True, color="6B7A99", size=9)
        DT = CR + 20  # first detail table; each one is W + 5 rows tall
        for j, (name, _, tint) in enumerate(CATEGORIES):
            t0 = DT + j * (W + 5)
            hdr = t0 + 1
            for c in range(1, 13):
                ws.cell(t0, c).fill = _fill(tint)
            ws.cell(t0, 1, f"{name}  -  videos per week by content type").font = Font(bold=True, size=12, color="FFFFFF")
            ws.row_dimensions[t0].height = 22
            _header(ws, hdr, ["Week of (Mon)", *CONTENT_TYPES, "Total videos", "Not tagged"], tint)
            ws.row_dimensions[hdr].height = 32
            for i, d in enumerate(weeks):
                r = hdr + 1 + i
                ws.cell(r, 1, f"{d:%d %b}")
                for k in range(n_types):
                    col = get_column_letter(2 + k)
                    ws.cell(r, 2 + k, f'=COUNTIFS({cat_range},"{name}",{content_range},{col}${hdr},{type_range},"Video",{in_week(d)})')
                ws.cell(r, 2 + n_types, f'=COUNTIFS({cat_range},"{name}",{type_range},"Video",{in_week(d)})')
                ws.cell(r, 3 + n_types, f"={get_column_letter(2 + n_types)}{r}-SUM(B{r}:{get_column_letter(1 + n_types)}{r})")
            tr = hdr + W + 1
            ws.cell(tr, 1, "Total")
            for c in range(2, 4 + n_types):
                col = get_column_letter(c)
                ws.cell(tr, c, f"=SUM({col}{hdr + 1}:{col}{hdr + W})")
            for r in range(hdr + 1, tr + 1):
                for c in range(1, 4 + n_types):
                    cell = ws.cell(r, c)
                    cell.border = BOX
                    cell.fill = _fill(_tint(tint, 0.8) if r == tr else (STRIPE if r % 2 else "FFFFFF"))
                    cell.font = Font(bold=(r == tr or c in (1, 2 + n_types)), color=NAVY)
                    cell.alignment = Alignment(horizontal="left" if c == 1 else "center", vertical="center")
                ws.row_dimensions[r].height = 20
            wk_end = tr

            stack_w = BarChart()
            stack_w.type, stack_w.grouping, stack_w.overlap, stack_w.gapWidth = "col", "stacked", 100, 40
            stack_w.title = name
            stack_w.add_data(Reference(ws, min_col=2, max_col=1 + n_types, min_row=hdr, max_row=hdr + W), titles_from_data=True)
            stack_w.set_categories(Reference(ws, min_col=1, min_row=hdr + 1, max_row=hdr + W))
            for series, content in zip(stack_w.series, CONTENT_TYPES):
                series.graphicalProperties.solidFill = TYPE_COLORS[content]
                series.graphicalProperties.line.solidFill = TYPE_COLORS[content]
            stack_w.x_axis.delete = stack_w.y_axis.delete = False
            stack_w.y_axis.numFmt = "0"
            stack_w.legend.position = "b"
            stack_w.width, stack_w.height = 10.3, 10
            ws.add_chart(stack_w, f"{get_column_letter(1 + 4 * j)}{CR}")

    # --- every post, oldest -> newest (follows whatever date range / post count was tracked)
    RT = wk_end + 3  # the table of all posts starts after the weekly section
    ws.cell(RT, 1, f"All {len(rows)} posts by date (oldest to newest)").font = Font(name="Segoe UI", bold=True, size=13, color=NAVY)
    spans = [("#", 1, 1), ("Post", 2, 4), ("Posted", 5, 6), ("Type", 7, 7), ("Likes", 8, 8),
             ("Comments", 9, 9), ("Views", 10, 10), ("Link", 11, 12)]
    for title, c1, c2 in spans:
        for c in range(c1, c2 + 1):
            cell = ws.cell(RT + 1, c)
            cell.fill, cell.border = _fill(color), BOX
        _merge(ws, RT + 1, c1, c2)
        head = ws.cell(RT + 1, c1, title)
        head.font = Font(bold=True, color="FFFFFF")
        head.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[RT + 1].height = 26
    by_date = sorted(rows, key=lambda x: (lambda t: t if isinstance(t, datetime) else datetime.max)(_local_time(x.get("time"))))
    for rank, row in enumerate(by_date, 1):
        r = RT + 1 + rank
        first = next((l for l in (row.get("text") or "").splitlines() if l.strip()), "(no text)")
        ws.cell(r, 1, rank)
        _text(ws.cell(r, 2), f"#{row['no']}  {first[:60]}")
        ws.cell(r, 5, _local_time(row.get("time"))).number_format = "dd mmm yyyy, hh:mm AM/PM"
        _text(ws.cell(r, 7), row.get("type"))
        for col, key in ((8, "likes"), (9, "comments"), (10, "views")):
            ws.cell(r, col, row.get(key) or 0).number_format = "#,##0"
        _link(ws.cell(r, 11), "Open post" if row.get("url") else "", row.get("url"))
        for _, c1, c2 in spans:
            for c in range(c1, c2 + 1):
                ws.cell(r, c).border = BOX
                ws.cell(r, c).fill = _fill(STRIPE if r % 2 else "FFFFFF")
            _merge(ws, r, c1, c2)
            ws.cell(r, c1).alignment = Alignment(vertical="center", horizontal="left" if c1 == 2 else "center")
        ws.row_dimensions[r].height = 24
    ws.print_area = f"A1:M{RT + 1 + len(rows)}"  # printing skips the chart-data block on the right
    _fit_width(ws)


def to_xlsx(rows):
    platforms = {r.get("platform") for r in rows}
    color = BRAND.get(next(iter(platforms))) if len(platforms) == 1 else None
    color = color or NAVY
    book = Workbook()
    summary, posts = book.active, book.create_sheet()
    exported = datetime.now(timezone(timedelta(hours=UTC_OFFSET_HOURS))).replace(tzinfo=None)
    _posts_sheet(posts, rows, color, exported)
    _summary_sheet(summary, rows, color)
    summary.sheet_properties.tabColor = NAVY
    posts.sheet_properties.tabColor = color
    out = io.BytesIO()
    book.save(out)
    out.seek(0)
    return send_file(out, as_attachment=True, download_name=_filename(rows, "Posts", "xlsx"))


# ---------- raw Excel: one plain sheet in the same order as the dashboard table ----------
RAW_COLS = [  # (key, header, width) - mirrors the dashboard: #, Account, Type, Ads, ...
    ("no", "#", 6), ("author", "Account", 26), ("type", "Type", 10), ("has_ad", "Ads", 8),
    ("text", "Post content", 70), ("media", "Media (links)", 46),
    ("likes", "Likes", 10), ("comments", "Comments", 11), ("shares", "Shares", 10), ("views", "Views", 11),
    ("time", "Time", 20), ("url", "Action", 10),
]
RAW_COL = {key: i for i, (key, _, _) in enumerate(RAW_COLS, 1)}


def _raw_sheet(ws, rows, color):
    """Dashboard-shaped data, no summary/charts/dropdowns: easy to filter or feed elsewhere."""
    ws.title = "Posts"
    _header(ws, 1, [h for _, h, _ in RAW_COLS], color)
    for i, (_, _, width) in enumerate(RAW_COLS, 1):
        ws.column_dimensions[get_column_letter(i)].width = width

    left = {RAW_COL[k] for k in ("author", "text", "media")}
    numbers = {RAW_COL[k] for k in ("likes", "comments", "shares", "views")}
    for r, row in enumerate(rows, 2):
        put = lambda key, value=None: ws.cell(r, RAW_COL[key], value)
        put("no", row.get("no"))
        _text(put("author"), row.get("author"))
        _text(put("type"), row.get("type"))
        _text(put("has_ad"), row.get("has_ad") or "—")
        _text(put("text"), row.get("text"))

        urls = [f["url"] for f in row.get("media") or [] if isinstance(f, dict) and f.get("url")]
        media = put("media")
        _text(media, "\n".join(urls))
        if urls and len(urls[0]) <= MAX_LINK:  # click opens the first photo/video
            media.hyperlink = urls[0]
            media.font = Font(color="0563C1", underline="single")

        for key in ("likes", "comments", "shares", "views"):
            put(key, row.get(key) or 0).number_format = "#,##0"
        put("time", _local_time(row.get("time"))).number_format = "dd mmm yyyy, hh:mm AM/PM"
        _link(put("url"), "View" if row.get("url") else "", row.get("url"))

        for key, _, _ in RAW_COLS:
            cell = ws.cell(r, RAW_COL[key])
            cell.border = BOX
            cell.alignment = Alignment(
                vertical="top" if key in ("text", "media") else "center",
                wrap_text=key in ("text", "media"),
                horizontal="left" if RAW_COL[key] in left else "right" if RAW_COL[key] in numbers else "center")
        ws.row_dimensions[r].height = _row_height(row.get("text"))

    ws.sheet_view.showGridLines = False
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(RAW_COLS))}{len(rows) + 1}"
    ws.print_title_rows = "1:1"
    _fit_width(ws)


def to_xlsx_raw(rows):
    platforms = {r.get("platform") for r in rows}
    color = BRAND.get(next(iter(platforms))) if len(platforms) == 1 else None
    color = color or NAVY
    book = Workbook()
    sheet = book.active
    _raw_sheet(sheet, rows, color)
    sheet.sheet_properties.tabColor = color
    out = io.BytesIO()
    book.save(out)
    out.seek(0)
    return send_file(out, as_attachment=True, download_name=_filename(rows, "Postraw", "xlsx"))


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
    page = (f'<!doctype html><meta charset="utf-8"><title>{html.escape(_account_name(rows))} Posts</title>{REPORT_STYLE}'
            f'<div class="wrap"><table><tr>{head}</tr>{"".join(body)}</table></div>'
            f'{REPORT_AUDIO_JS}')
    return _attach(page, _filename(rows, "Posts", "html"), "text/html")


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
    return send_file(tmp, mimetype="application/zip", as_attachment=True,
                     download_name=_filename(rows, "Media", "zip"))


EXPORTERS = {"xlsx": to_xlsx, "xlsx-raw": to_xlsx_raw, "csv": to_csv, "json": to_json,
             "html": to_html, "zip": to_zip}