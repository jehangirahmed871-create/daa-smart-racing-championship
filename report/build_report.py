"""Compile the final technical report PDF from the members' Markdown sections.

Order follows spec 9.2: title page, introduction, architecture and game flow, data models
and rules, algorithm design (Acts 1-5), integration, testing, five experiments, advanced
challenges and limitations, conclusion and references.

Needs:  py -m pip install markdown pypdf   and Microsoft Edge or Google Chrome (headless print).
Run:    py report/build_report.py
Output: report/Smart_Racing_Championship_Report.pdf (and report/build/report.html)
"""
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

import markdown
from pypdf import PdfReader, PdfWriter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SHOTS = os.path.join(HERE, "screenshots")
RESULTS = os.path.join(ROOT, "experiments", "results")
BUILD = os.path.join(HERE, "build")
OUT_PDF = os.path.join(HERE, "Smart_Racing_Championship_Report.pdf")

CHART_CAPTIONS = {
    "exp1_runtime.png": "Experiment 1: BFS and DFS running time and visited counts against V + E",
    "exp2_expanded.png": "Experiment 2: vertices expanded by Dijkstra and A* as the graph grows",
    "ch2_sweep.png": "Challenge 2: route chosen as the weights move between presets (demo circuit)",
    "exp5_sorting.png": "Experiment 5: comparisons and running time of Merge, Quick and Heap Sort",
    "exp5_topk.png": "Experiment 5: size-k heap top-k against a full sort",
    "ch1_circuits.png": "Challenge 1: the three generated championship circuits",
    "ch1_rejected_forest.png": "Challenge 1: a rejected candidate whose candidate roads form a spanning forest",
    "m1_tests_78_passing_part1.png": "Member 1 test run (part 1 of 3)",
    "m1_tests_78_passing_part2.png": "Member 1 test run (part 2 of 3)",
    "m1_tests_78_passing_part3.png": "Member 1 test run (part 3 of 3, 78 tests OK)",
}
M3_SHOTS = [
    ("07_main_menu.png", "Main Menu"),
    ("08_algorithm_lab_track_generator.png", "Algorithm Lab: track generator in the middle of backtracking"),
    ("09_algorithm_lab_astar.png", "Algorithm Lab: A* with its counters"),
    ("10_algorithm_lab_member2_knapsack.png", "Algorithm Lab: Knapsack DP (Member 2's code)"),
    ("11_dashboard_engine_season.png", "Championship Dashboard after three engine races"),
    ("12_dashboard_10_racers_tie_break.png", "Championship Dashboard: 10-racer season and the racer-ID tie-break"),
]


def read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read().replace("\r\n", "\n")


def sections(text):
    """Split a member file into its level-2 sections: [(heading, body)]."""
    out, cur, buf = [], None, []
    for line in text.split("\n"):
        if line.startswith("## "):
            if cur is not None:
                out.append((cur, "\n".join(buf)))
            cur, buf = line[3:].strip(), []
        elif cur is not None:
            buf.append(line)
    if cur is not None:
        out.append((cur, "\n".join(buf)))
    return out


FILES = {k: sections(read(f)) for k, f in (
    ("m1", "member1_sections.md"), ("m2", "member2_race_and_analytics.md"),
    ("m2x", "member2_experiments.md"), ("m3", "member3_sections.md"))}


def get(key, prefix):
    for head, body in FILES[key]:
        if head.startswith(prefix):
            body = body.strip()
            while body.endswith("---"):
                body = body[:-3].strip()
            return body
    raise KeyError(f"{key}: no section starting with {prefix!r}")


def find_image(name):
    name = os.path.basename(name)
    for d in (SHOTS, RESULTS):
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
    return None


def figure(path, caption):
    uri = "file:///" + path.replace("\\", "/")
    return (f'\n<figure><img src="{uri}" alt="{html.escape(caption)}">'
            f'<figcaption>{caption}</figcaption></figure>\n')


def inline_md(text):
    return markdown.markdown(text).removeprefix("<p>").removesuffix("</p>")


class Body:
    """Turns one section's Markdown into Markdown with embedded figures."""

    def __init__(self):
        self.embedded = set()

    def tables_to_figures(self, text):
        lines, out, i = text.split("\n"), [], 0
        while i < len(lines):
            if lines[i].startswith("|") and i + 1 < len(lines) and re.match(r"^\|[-| :]+\|$", lines[i + 1]):
                j = i + 2
                while j < len(lines) and lines[j].startswith("|"):
                    j += 1
                rows = [[c.strip() for c in r.strip("|").split("|")] for r in lines[i + 2:j]]
                if rows and all(re.fullmatch(r"`[^`]*\.png`", r[0]) for r in rows):
                    header = [c.strip() for c in lines[i].strip("|").split("|")]
                    for r in rows:
                        path = find_image(r[0].strip("`"))
                        bits = [f"{h}: {c}" if h.lower() in ("time", "race time") else c
                                for h, c in zip(header[1:], r[1:])]
                        if path:
                            self.embedded.add(os.path.basename(path))
                            out.append(figure(path, inline_md(" ".join(bits))))
                    i = j
                    continue
            out.append(lines[i])
            i += 1
        return "\n".join(out)

    def __call__(self, text):
        text = self.tables_to_figures(text).replace("(Section 4.6)", "(Section 4.3)")
        # links to CSV files and screenshots become plain references
        text = re.sub(r"\[([^\]]+)\]\((?:\.\./)?experiments/results/([^)]+\.csv)\)",
                      r"\1 (`experiments/results/\2`)", text)
        text = re.sub(r"\[([^\]]+)\]\(screenshots/[^)]+\.png\)", r"(\1: Section 6.4)", text)
        # Markdown images: absolute paths, numbered captions
        def img(m):
            path = find_image(m.group(2))
            self.embedded.add(os.path.basename(path))
            return figure(path, m.group(1))
        text = re.sub(r"!\[([^\]]*)\]\(([^)]+\.png)\)", img, text)
        # charts and screenshots named in a paragraph go right after that paragraph
        blocks = re.split(r"\n\s*\n", text)
        out = []
        for b in blocks:
            out.append(b)
            names = re.findall(r"([A-Za-z0-9_]+\.png)", b)
            if "m1_tests_78_passing_part1.png" in names:
                names += ["m1_tests_78_passing_part2.png", "m1_tests_78_passing_part3.png"]
            if b.startswith("Screenshots (`report/screenshots/`): 07"):
                for n, cap in M3_SHOTS:
                    out.append(figure(find_image(n), cap)); self.embedded.add(n)
            for n in names:
                if n in self.embedded or n not in CHART_CAPTIONS:
                    continue
                path = find_image(n)
                if path:
                    self.embedded.add(n)
                    out.append(figure(path, CHART_CAPTIONS[n]))
        text = "\n\n".join(out)
        # Python-Markdown needs a blank line before a list or table that follows a paragraph
        fixed, prev = [], ""
        for line in text.split("\n"):
            starts_block = re.match(r"^(\* |- |\d+\. |\|)", line)
            prev_plain = prev.strip() and not re.match(r"^(\* |- |\d+\. |\||\s)", prev)
            if starts_block and prev_plain:
                fixed.append("")
            fixed.append(line)
            prev = line
        return "\n".join(fixed)


def demote(body, levels=0):
    if not levels:
        return body
    return re.sub(r"^(#+) ", lambda m: "#" * (len(m.group(1)) + levels) + " ", body, flags=re.M)


def build_markdown():
    conv = Body()
    S = []  # (level, number, title, body)

    def add(level, num, title, body=""):
        S.append((level, num, title, conv(body) if body else ""))

    add(1, "2", "Introduction and problem statement", get("m3", "2. Introduction"))
    add(1, "3", "System architecture and game flow", get("m3", "3. System"))
    add(1, "4", "Data models, cost normalisation and race rules",
        "This section describes the shared data model: the graph and its scalar cost (Member 1), "
        "the race rules and opponents (Member 2), and championship scoring with the one comparator "
        "used everywhere in the game (Member 3).")
    add(2, "4.1", "Graph model, cost normalisation and weights", get("m1", "4.1"))
    add(2, "4.2", "Race rules and opponents", get("m2", "4.2"))
    add(2, "4.3", "Championship scoring and the common comparator", get("m3", "4.6"))
    add(1, "5", "Algorithm design and analysis",
        "Each act of the game is solved by a classical algorithm. For every algorithm we give the "
        "model it works on, how it is used in gameplay, its correctness argument and its complexity.")
    add(2, "5.1", "Act 1: Circuit Explorer (BFS and DFS)", get("m1", "Act 1"))
    add(2, "5.2", "Act 2: Route optimisation (Dijkstra and A*)", get("m1", "Act 2"))
    add(2, "5.3", "Act 3: Resource planning (DP and greedy)", get("m2", "Act 3"))
    add(2, "5.4", "Act 4: Race-event heap", get("m2", "Act 4"))
    add(2, "5.5", "Act 4: Dynamic track, MST and backtracking", get("m3", "Act 4"))
    add(2, "5.6", "Act 5: Championship ranking (sorting and top-k)", get("m3", "Act 5"))
    add(1, "6", "Integration",
        "The game calls the same functions that the tests and experiments measure. The tables below "
        "list where each member's code runs, followed by screenshots of the integrated build.")
    add(2, "6.1", "Navigator: graph and routing", get("m1", "Integration points"))
    add(2, "6.2", "Strategist: race engine verification", get("m2", "Step 9"))
    add(2, "6.3", "Architect: menu, Algorithm Lab, dashboard and track generation",
        get("m3", "Integration points") + "\n\n" +
        "Screenshots (`report/screenshots/`): 07 Main Menu, 08 to 12 Algorithm Lab and Championship Dashboard.")
    add(2, "6.4", "Racing Screen", get("m2", "Screenshots"))
    add(1, "7", "Testing",
        "`python -m unittest discover -s tests -t .` runs **191 tests on the merged `main`, all "
        "passing**: 78 for Member 1, 55 for Member 2 and 58 for Member 3. Each table maps the "
        "spec 9.1 test items to the tests that cover them.")
    add(2, "7.1", "Navigator tests", get("m1", "Testing"))
    add(2, "7.2", "Strategist tests", get("m2", "Testing"))
    add(2, "7.3", "Architect tests", get("m3", "Testing"))
    add(1, "8", "Experiments",
        "Five experiments measure the algorithms on the game's own data. Raw runs and summaries are "
        "in `experiments/results/`, and each experiment can be re-run with the command given in the "
        "README. Absolute times depend on the machine; the operation counts are exact.")
    add(2, "8.1", "Experiment 1: BFS and DFS", get("m1", "Experiment 1"))
    add(2, "8.2", "Experiment 2: Dijkstra vs A*", get("m1", "Experiment 2"))
    add(2, "8.3", "Experiment 3: DP vs greedy pickup selection",
        "**Measurement conditions (Experiments 3 and 4).** " + get("m2x", "Measurement conditions")
        + "\n\n" + get("m2x", "Experiment 3"))
    add(2, "8.4", "Experiment 4: Event heap", get("m2x", "Experiment 4") + "\n\n**Reproduce.**\n\n"
        + get("m2x", "Reproduce"))
    add(2, "8.5", "Experiment 5: Sorting and top-k", get("m3", "Experiment 5"))
    add(1, "9", "Advanced challenges, limitations and future work",
        "The team completed all three advanced challenges.")
    add(2, "9.1", "Challenge 1: Automatic track generation", get("m3", "Advanced Challenge 1"))
    add(2, "9.2", "Challenge 2: Multi-objective route presets", get("m1", "Advanced Challenge 2"))
    add(2, "9.3", "Challenge 3: Live top-k standings", get("m2", "Challenge 3"))
    add(2, "9.4", "Limitations and future work", get("m3", "9. Limitations"))
    add(1, "10", "Conclusion and references", get("m3", "10. Conclusion"))
    return S


TITLE = """
<section class="cover">
  <div class="uni">Design and Analysis of Algorithms &middot; Fall 2026 &middot; Section SE-C</div>
  <h1 class="ttl">Smart Racing Championship</h1>
  <div class="sub">The Algorithmic Racing Challenge</div>
  <div class="sub2">Final technical report</div>
  <table class="team">
    <tr><th>Member</th><th>Role</th><th>Registration no.</th></tr>
    <tr><td>Jehangir Ahmed</td><td>Member 1, Navigator<br><small>graph model, BFS/DFS, Dijkstra/A*, Route Planner</small></td><td>24I-3143</td></tr>
    <tr><td>Ahmed Tanweer</td><td>Member 2, Strategist<br><small>race engine, DP/greedy resources, event heap</small></td><td>23I-3019</td></tr>
    <tr><td>Abdul Wadood</td><td>Member 3, Architect<br><small>track generation (MST, backtracking), sorting, championship</small></td><td>24I-3055</td></tr>
  </table>
  <div class="meta">Submission: <code>24I-3143_23I-3019_24I-3055_SE-C.zip</code><br>05 December 2026</div>
</section>
"""

CSS = """
@page { size: A4; margin: 18mm 17mm 20mm 17mm; }
body { font-family: "Segoe UI", Calibri, Arial, sans-serif; font-size: 10.3pt; line-height: 1.45; color: #1a1a1a; }
h1 { font-size: 19pt; color: #12355b; border-bottom: 2px solid #12355b; padding-bottom: 4px; margin: 0 0 12px; page-break-before: always; }
h2 { font-size: 13.5pt; color: #12355b; margin: 20px 0 8px; page-break-after: avoid; }
h3 { font-size: 11.3pt; color: #23466e; margin: 14px 0 6px; page-break-after: avoid; }
h4 { font-size: 10.5pt; margin: 10px 0 4px; }
p { margin: 0 0 8px; text-align: left; }
code { font-family: Consolas, "Courier New", monospace; font-size: 8.9pt; background: #f1f3f6; padding: 0 2px; border-radius: 2px; }
pre { background: #f5f6f8; border: 1px solid #dde1e6; padding: 8px 10px; font-size: 8.4pt; line-height: 1.35; white-space: pre-wrap; page-break-inside: avoid; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; width: 100%; margin: 6px 0 12px; font-size: 8.6pt; line-height: 1.3; page-break-inside: auto; }
tr { page-break-inside: avoid; }
th, td { border: 1px solid #c9ced6; padding: 3px 5px; vertical-align: top; text-align: left; }
th { background: #e8edf4; }
td code, th code { font-size: 8pt; }
ul, ol { margin: 0 0 8px; padding-left: 20px; }
li { margin-bottom: 2px; }
figure { margin: 10px 0 14px; text-align: center; page-break-inside: avoid; }
figure img { max-width: 100%; max-height: 118mm; border: 1px solid #d5d9df; }
figcaption { font-size: 8.8pt; color: #444; margin-top: 4px; text-align: center; }
hr { display: none; }
.cover { text-align: center; padding-top: 38mm; }
.cover .uni { font-size: 11pt; color: #555; letter-spacing: .3px; }
.cover .ttl { font-size: 30pt; border: none; page-break-before: avoid; margin: 26px 0 6px; }
.cover .sub { font-size: 16pt; color: #23466e; }
.cover .sub2 { font-size: 12pt; color: #666; margin-top: 10px; }
.cover .team { width: 80%; margin: 46px auto 30px; font-size: 10.5pt; }
.cover .team td, .cover .team th { padding: 7px 9px; }
.cover .meta { font-size: 10.5pt; color: #333; line-height: 1.7; }
.toc h1 { page-break-before: always; }
.toc ul { list-style: none; padding-left: 0; font-size: 10.5pt; }
.toc li.l2 { padding-left: 22px; font-size: 9.8pt; color: #333; }
.toc li.l1 { margin-top: 7px; font-weight: 600; }
"""


def build_html():
    S = build_markdown()
    md = markdown.Markdown(extensions=["tables", "fenced_code", "sane_lists"])
    toc = ['<section class="toc"><h1>Contents</h1><ul>']
    parts = []
    for level, num, title, body in S:
        anchor = "s" + num.replace(".", "-")
        toc.append(f'<li class="l{level}">{num}&nbsp;&nbsp;{html.escape(title)}</li>')
        parts.append(f'<h{level} id="{anchor}">{num}&nbsp;&nbsp;{html.escape(title)}</h{level}>')
        if body:
            md.reset()
            parts.append(md.convert(body))
    toc.append("</ul></section>")
    doc = ("<!doctype html><html><head><meta charset='utf-8'><title>Smart Racing Championship report</title>"
           f"<style>{CSS}</style></head><body>{TITLE}{''.join(toc)}{''.join(parts)}</body></html>")
    # number the figures in order
    n = [0]

    def num(m):
        n[0] += 1
        return f"<figcaption><b>Figure {n[0]}.</b> "
    doc = re.sub(r"<figcaption>", num, doc)
    return doc


def browser():
    for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              shutil.which("chromium") or "", shutil.which("google-chrome") or ""):
        if p and os.path.exists(p):
            return p
    sys.exit("Need Microsoft Edge or Google Chrome to print the PDF")


def print_pdf(html_path, pdf_path):
    if os.path.exists(pdf_path):
        os.remove(pdf_path)
    subprocess.run([browser(), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    "--user-data-dir=" + tempfile.mkdtemp(prefix="report-browser-"), "--no-first-run",
                    "--allow-file-access-from-files", f"--print-to-pdf={pdf_path}",
                    "file:///" + html_path.replace("\\", "/")],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
    # Edge can hand the job to a child process and return before the file is written
    for _ in range(120):
        if os.path.exists(pdf_path) and os.path.getsize(pdf_path) > 0:
            time.sleep(1)
            return
        time.sleep(0.5)
    sys.exit(f"browser did not write {pdf_path}")


def add_page_numbers(pdf_path):
    """Stamp 'page i of n' on every page except the cover (second headless print + merge)."""
    pages = len(PdfReader(pdf_path).pages)
    stamps = "".join(
        f'<div class="pg">{"" if i == 1 else f"Smart Racing Championship &middot; page {i} of {pages}"}</div>'
        for i in range(1, pages + 1))
    page_html = os.path.join(BUILD, "numbers.html")
    with open(page_html, "w", encoding="utf-8") as f:
        f.write("<!doctype html><html><head><meta charset='utf-8'><style>"
                "@page{size:A4;margin:0}body{margin:0}"
                ".pg{height:297mm;box-sizing:border-box;page-break-after:always;position:relative}"
                ".pg{font:8pt 'Segoe UI',Arial,sans-serif;color:#777;text-align:center;padding-top:285mm}"
                f"</style></head><body>{stamps}</body></html>")
    nums_pdf = os.path.join(BUILD, "numbers.pdf")
    print_pdf(page_html, nums_pdf)
    stamp = PdfReader(nums_pdf)
    w = PdfWriter(clone_from=pdf_path)
    for page, num in zip(w.pages, stamp.pages):
        page.merge_page(num)
    w.add_metadata({"/Title": "Smart Racing Championship: Final Technical Report",
                    "/Author": "Jehangir Ahmed, Ahmed Tanweer, Abdul Wadood (SE-C)"})
    with open(pdf_path, "wb") as f:
        w.write(f)
    return pages


def main():
    os.makedirs(BUILD, exist_ok=True)
    html_path = os.path.join(BUILD, "report.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(build_html())
    print_pdf(html_path, OUT_PDF)
    pages = add_page_numbers(OUT_PDF)
    print(f"wrote {OUT_PDF} ({pages} pages)")


if __name__ == "__main__":
    main()
