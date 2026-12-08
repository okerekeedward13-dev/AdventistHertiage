from pathlib import Path
import html
import json
import re

ROOT = Path(__file__).resolve().parent.parent
SUMMARIES_DIR = ROOT / "summaries"
QUIZZES_DIR = ROOT / "quizzes"
SITE_DIR = ROOT / "study-site"
REVISION_DIR = ROOT / "revision"
LETTERS = "ABCD"


def inline(text):
    text = html.escape(text, quote=False)
    codes = []

    def code_repl(match):
        codes.append(match.group(1))
        return f"\x00{len(codes) - 1}\x00"

    text = re.sub(r"`([^`]+)`", code_repl, text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    for index, code in enumerate(codes):
        text = text.replace(f"\x00{index}\x00", f"<code>{html.escape(code)}</code>")
    return text


def is_block_start(line):
    stripped = line.strip()
    return bool(
        re.match(r"^#{1,6}\s+", stripped)
        or re.match(r"^\s*([-*+]|\d+\.)\s+", line)
        or stripped.startswith("|")
        or stripped.startswith(">")
        or re.match(r"^-{3,}$", stripped)
    )


def parse_table(lines, index):
    rows = []
    while index < len(lines) and lines[index].strip().startswith("|"):
        raw = lines[index].strip().strip("|")
        rows.append([cell.strip() for cell in raw.split("|")])
        index += 1
    if not rows:
        return "", index
    header = rows[0]
    body = rows[1:]
    if body and all(re.fullmatch(r":?-{2,}:?", cell.replace(" ", "")) for cell in body[0]):
        body = body[1:]

    def row_html(cells, tag):
        cells = cells + [""] * (len(header) - len(cells))
        return "<tr>" + "".join(f"<{tag}>{inline(cell)}</{tag}>" for cell in cells[: len(header)]) + "</tr>"

    parts = ['<div class="table-wrap"><table><thead>', row_html(header, "th"), "</thead><tbody>"]
    for row in body:
        parts.append(row_html(row, "td"))
    parts.append("</tbody></table></div>")
    return "".join(parts), index


def parse_list(lines, index):
    items = []
    while index < len(lines):
        match = re.match(r"^(\s*)([-*+]|\d+\.)\s+(.*)$", lines[index])
        if not match:
            break
        indent = len(match.group(1).expandtabs(2))
        ordered = match.group(2)[0].isdigit()
        items.append((indent, ordered, inline(match.group(3).strip())))
        index += 1
        while index < len(lines) and not lines[index].strip():
            index += 1
        if index >= len(lines) or not re.match(r"^\s*([-*+]|\d+\.)\s+", lines[index]):
            break
    if not items:
        return "", index
    tag = "ol" if items[0][1] else "ul"
    base = min(item[0] for item in items)
    parts = [f'<{tag} class="md-list">']
    for indent, _, content in items:
        level = max(0, min(3, (indent - base) // 2))
        parts.append(f'<li class="lv{level}">{content}</li>')
    parts.append(f"</{tag}>")
    return "".join(parts), index


def md_to_html(markdown):
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    parts = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line.strip():
            index += 1
            continue
        if line.lstrip().startswith("|") and index + 1 < len(lines) and re.match(r"^\s*\|?[\s:|-]+\|", lines[index + 1]):
            block, index = parse_table(lines, index)
            parts.append(block)
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            level = len(heading.group(1))
            parts.append(f"<h{level}>{inline(heading.group(2))}</h{level}>")
            index += 1
            continue
        if re.match(r"^\s*-{3,}\s*$", line):
            parts.append("<hr>")
            index += 1
            continue
        if line.lstrip().startswith(">"):
            quote = []
            while index < len(lines) and lines[index].lstrip().startswith(">"):
                quote.append(lines[index].lstrip()[1:].lstrip())
                index += 1
            parts.append("<blockquote>" + md_to_html("\n".join(quote)) + "</blockquote>")
            continue
        if re.match(r"^\s*([-*+]|\d+\.)\s+", line):
            block, index = parse_list(lines, index)
            parts.append(block)
            continue
        paragraph = [line.strip()]
        index += 1
        while index < len(lines) and lines[index].strip() and not is_block_start(lines[index]):
            paragraph.append(lines[index].strip())
            index += 1
        parts.append("<p>" + inline(" ".join(paragraph)) + "</p>")
    return "\n".join(parts)


def load_summaries():
    summaries = []
    for path in sorted(SUMMARIES_DIR.glob("[0-9][0-9]_*.md")):
        text = path.read_text(encoding="utf-8").strip()
        first_heading = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), path.stem)
        title = re.sub(r"^Topic\s+\d+:\s*", "", first_heading)
        summaries.append(
            {
                "id": path.name[:2],
                "title": title,
                "file": path.name,
                "stem": path.stem,
                "text": text,
                "html": md_to_html(text),
            }
        )
    return summaries


def load_quizzes():
    quizzes = []
    for path in sorted(QUIZZES_DIR.glob("quiz-[0-9][0-9].json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for question in data["questions"]:
            if len(question["options"]) != 4:
                raise ValueError(f"{path}: question does not have 4 options")
            if not 0 <= question["answer"] < 4:
                raise ValueError(f"{path}: answer index out of range")
        quizzes.append(data)
    return quizzes


def quiz_markdown(quiz):
    parts = [
        f"# Quiz {quiz['id']}: {quiz['title']}",
        "",
        "**Instructions:** Choose the best answer for each question. The answer key and explanations are at the end.",
        "",
    ]
    for number, question in enumerate(quiz["questions"], 1):
        parts.append(f"### Question {number}")
        parts.append(question["q"])
        parts.append("")
        for letter, option in zip(LETTERS, question["options"]):
            parts.append(f"- **{letter}.** {option}")
        parts.append("")
    parts.extend(["---", "", "## Answer key", ""])
    for number, question in enumerate(quiz["questions"], 1):
        letter = LETTERS[question["answer"]]
        correct = question["options"][question["answer"]]
        parts.append(f"{number}. **{letter}. {correct}** — {question['explanation']}")
    return "\n".join(parts).strip() + "\n"


def write_quiz_files(summaries, quizzes):
    summary_stems = {summary["id"]: summary["stem"] for summary in summaries}
    for quiz in quizzes:
        stem = summary_stems.get(quiz["id"], f"{quiz['id']}_{quiz['id']}")
        (QUIZZES_DIR / f"{stem}.md").write_text(quiz_markdown(quiz), encoding="utf-8")
    all_parts = [
        "# Adventist Heritage — All Quizzes",
        "",
        f"**Total:** {sum(len(quiz['questions']) for quiz in quizzes)} questions across {len(quizzes)} topics.",
        "",
        "## Contents",
        "",
    ]
    for quiz in quizzes:
        all_parts.append(f"- Quiz {quiz['id']}: {quiz['title']} ({len(quiz['questions'])} questions)")
    all_parts.extend(["", "---", ""])
    for quiz in quizzes:
        all_parts.append(quiz_markdown(quiz))
        all_parts.extend(["", "---", ""])
    (QUIZZES_DIR / "ALL_QUIZZES.md").write_text("\n".join(all_parts).strip() + "\n", encoding="utf-8")


def write_all_summaries(summaries):
    parts = ["# Adventist Heritage — All Topic Summaries", "", "## Contents", ""]
    for summary in summaries:
        parts.append(f"- Topic {summary['id']}: {summary['title']}")
    parts.extend(["", "---", ""])
    for summary in summaries:
        parts.append(summary["text"])
        parts.extend(["", "---", ""])
    (SUMMARIES_DIR / "ALL_SUMMARIES.md").write_text("\n".join(parts).strip() + "\n", encoding="utf-8")


def site_data(summaries, quizzes):
    summary_payload = [
        {"id": summary["id"], "title": summary["title"], "html": summary["html"]}
        for summary in summaries
    ]
    quiz_payload = [
        {"id": quiz["id"], "title": quiz["title"], "questions": quiz["questions"]}
        for quiz in quizzes
    ]
    payload = {"summaries": summary_payload, "quizzes": quiz_payload}
    text = json.dumps(payload, ensure_ascii=False)
    return text.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def write_site(summaries, quizzes):
    cheat_path = REVISION_DIR / "CHEAT_SHEET.md"
    cheat_html = md_to_html(cheat_path.read_text(encoding="utf-8")) if cheat_path.exists() else "<p>Cheat sheet not found.</p>"
    data_json = site_data(summaries, quizzes)
    template = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#152238">
<title>Adventist Heritage Study Pack</title>
<style>
:root{
  --ink:#152238;
  --ink-soft:#2b3a52;
  --muted:#5f6b7a;
  --paper:#f6f2e8;
  --card:#fffdf8;
  --line:#ded6c8;
  --gold:#b8893b;
  --gold-soft:#f3e4c7;
  --green:#2f6b4f;
  --green-soft:#eaf5ee;
  --red:#a33a3a;
  --red-soft:#fbecec;
  --shadow:0 10px 30px rgba(21,34,56,.07);
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{
  margin:0;
  background:
    radial-gradient(circle at 8% 4%, rgba(184,137,59,.10), transparent 26rem),
    radial-gradient(circle at 96% 18%, rgba(47,107,79,.07), transparent 24rem),
    var(--paper);
  color:var(--ink);
  font-family:"Segoe UI",system-ui,-apple-system,BlinkMacSystemFont,"Helvetica Neue",Arial,sans-serif;
  line-height:1.62;
}
button{font:inherit;cursor:pointer}
a{color:#2f5d8a}
.site-header{
  position:sticky;top:0;z-index:20;
  background:rgba(21,34,56,.98);
  color:#fff;
  border-bottom:3px solid var(--gold);
  backdrop-filter:blur(8px);
}
.header-inner{
  max-width:1120px;margin:0 auto;padding:.7rem 1rem;
  display:flex;align-items:center;justify-content:space-between;gap:1rem;
}
.brand{
  display:flex;align-items:center;gap:.7rem;color:#fff;text-decoration:none;
  background:none;border:0;padding:0;text-align:left;
}
.brand-mark{
  display:grid;place-items:center;width:42px;height:42px;border-radius:12px;
  border:1px solid rgba(255,255,255,.35);color:var(--gold);
  font-weight:800;letter-spacing:.06em;
}
.brand-text{display:flex;flex-direction:column;line-height:1.1}
.brand-text strong{font-family:Georgia,"Times New Roman",serif;font-size:1rem}
.brand-text small{color:#c9d2df;font-size:.67rem;letter-spacing:.12em;text-transform:uppercase;margin-top:.18rem}
.tabs{display:flex;gap:.2rem;overflow-x:auto;scrollbar-width:none}
.tabs::-webkit-scrollbar{display:none}
.tab{
  background:transparent;border:0;color:#c9d2df;padding:.5rem .7rem;
  border-radius:999px;white-space:nowrap;font-size:.9rem;
}
.tab:hover{background:rgba(255,255,255,.08);color:#fff}
.tab.is-active{background:var(--gold);color:var(--ink);font-weight:700}
.wrap{max-width:1120px;margin:0 auto;padding:2rem 1rem 4rem}
.eyebrow{
  margin:0 0 .45rem;color:var(--gold);font-size:.72rem;font-weight:800;
  letter-spacing:.16em;text-transform:uppercase;
}
h1,h2,h3,h4{font-family:Georgia,"Times New Roman",serif;line-height:1.16;color:var(--ink)}
h1{font-size:clamp(2rem,5vw,3.6rem);letter-spacing:-.025em;margin:0 0 .7rem}
h2{font-size:clamp(1.4rem,3vw,2rem);margin:0 0 .5rem}
h3{font-size:1.08rem;margin:0 0 .4rem}
.lede{font-size:1.06rem;color:var(--muted);max-width:64ch;margin:0}
.hero{
  display:grid;grid-template-columns:1.35fr .85fr;gap:2rem;align-items:center;
  padding:2.2rem 0 2rem;
}
.hero-actions{display:flex;gap:.6rem;flex-wrap:wrap;margin-top:1.2rem}
.btn{
  display:inline-flex;align-items:center;justify-content:center;gap:.4rem;
  border:1px solid var(--line);background:var(--card);color:var(--ink);
  padding:.6rem .9rem;border-radius:10px;text-decoration:none;
  font-weight:650;transition:transform .16s ease,box-shadow .16s ease,background .16s ease;
}
.btn:hover{transform:translateY(-1px);box-shadow:0 5px 14px rgba(21,34,56,.10)}
.btn-primary{background:var(--ink);border-color:var(--ink);color:#fff}
.btn-primary:hover{background:#1d2f4b}
.btn-secondary{background:transparent}
.btn-small{padding:.42rem .7rem;font-size:.84rem;border-radius:8px}
.hero-panel{display:grid;grid-template-columns:1fr 1fr;gap:.75rem}
.stat{
  background:var(--card);border:1px solid var(--line);border-radius:16px;
  padding:1rem;box-shadow:var(--shadow);
}
.stat strong{display:block;font-family:Georgia,serif;font-size:2rem;line-height:1}
.stat span{display:block;color:var(--muted);font-size:.8rem;margin-top:.25rem}
.section{padding:1.5rem 0}
.section-head{
  display:flex;justify-content:space-between;align-items:end;gap:1rem;
  margin-bottom:1rem;
}
.section-head p{color:var(--muted);margin:0;max-width:44ch}
.topic-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(235px,1fr));gap:.85rem}
.topic-card{
  background:var(--card);border:1px solid var(--line);border-radius:16px;
  padding:1rem;box-shadow:var(--shadow);display:flex;flex-direction:column;gap:.65rem;
}
.topic-top{display:flex;align-items:center;justify-content:space-between;gap:.5rem}
.topic-number{
  display:grid;place-items:center;width:2rem;height:2rem;border-radius:9px;
  background:var(--ink);color:var(--gold);font-weight:800;font-size:.78rem;
}
.topic-tag{font-size:.68rem;color:var(--muted);letter-spacing:.08em;text-transform:uppercase}
.topic-card h3{font-size:1rem;min-height:2.4em}
.card-actions{display:flex;gap:.4rem;margin-top:auto;flex-wrap:wrap}
.study-plan{padding:1.5rem 0 0}
.plan-card{
  background:var(--ink);color:#e8edf4;border-radius:20px;padding:1.4rem;
  border:1px solid #2c405e;box-shadow:var(--shadow);
}
.plan-card h2{color:#fff}
.plan-card .eyebrow{color:var(--gold)}
.plan-list{margin:.8rem 0 0;padding-left:1.2rem;display:grid;gap:.55rem}
.plan-list strong{color:#fff}
.page-head{padding:1.4rem 0 1.1rem}
.split{display:grid;grid-template-columns:270px minmax(0,1fr);gap:1.4rem;align-items:start}
.summary-nav{
  position:sticky;top:86px;display:flex;flex-direction:column;gap:.32rem;
  max-height:calc(100vh - 110px);overflow:auto;padding-right:.2rem;
}
.summary-link{
  display:flex;align-items:flex-start;gap:.55rem;text-align:left;
  background:transparent;border:1px solid transparent;border-radius:10px;
  padding:.55rem .55rem;color:var(--ink);line-height:1.35;
}
.summary-link:hover{background:#efe8da}
.summary-link span:first-child{
  display:grid;place-items:center;min-width:1.7rem;height:1.7rem;border-radius:7px;
  background:#e7dfcf;color:var(--ink-soft);font-weight:800;font-size:.7rem;
}
.summary-link span:last-child{font-size:.86rem}
.summary-link.is-active{background:var(--ink);color:#fff}
.summary-link.is-active span:first-child{background:var(--gold);color:var(--ink)}
.summary-content{
  background:var(--card);border:1px solid var(--line);border-radius:20px;
  padding:1.5rem;box-shadow:var(--shadow);min-width:0;
}
.summary-toolbar{
  display:flex;justify-content:space-between;align-items:center;gap:.8rem;
  border-bottom:1px solid var(--line);padding-bottom:.8rem;margin-bottom:1.1rem;
}
.pill{
  display:inline-block;background:var(--gold-soft);color:#6b4b18;
  border-radius:999px;padding:.25rem .65rem;font-size:.74rem;font-weight:700;
}
.summary-footer{
  display:flex;justify-content:space-between;gap:.6rem;flex-wrap:wrap;
  border-top:1px solid var(--line);padding-top:1rem;margin-top:2rem;
}
.prose{font-size:1rem;min-width:0}
.prose h1{font-size:clamp(1.7rem,3vw,2.3rem);margin-top:0}
.prose h2{font-size:1.4rem;margin-top:1.8rem;padding-top:.7rem;border-top:1px solid var(--line)}
.prose h3{font-size:1.08rem;margin-top:1.3rem}
.prose p{margin:.6rem 0}
.prose ul,.prose ol{padding-left:1.25rem;margin:.5rem 0}
.prose li{margin:.28rem 0}
.prose .lv1{margin-left:.9rem;list-style:circle}
.prose .lv2{margin-left:1.8rem;list-style:square}
.prose blockquote{
  margin:1rem 0;padding:.8rem 1rem;border-left:4px solid var(--gold);
  background:#fff8e8;color:#4a3b20;border-radius:0 8px 8px 0;
}
.prose blockquote p{margin:.25rem 0}
.prose table{width:100%;border-collapse:collapse;font-size:.9rem}
.prose th,.prose td{border:1px solid var(--line);padding:.48rem .55rem;vertical-align:top}
.prose th{background:#eee7d8;text-align:left;font-weight:700}
.prose tr:nth-child(even) td{background:#fbf8f1}
.table-wrap{overflow-x:auto;margin:1rem 0;border-radius:8px}
.prose code{background:#efe8da;border:1px solid #e0d6c3;border-radius:5px;padding:.08rem .3rem;font-size:.9em}
.prose hr{border:0;border-top:1px solid var(--line);margin:1.5rem 0}
.quiz-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(245px,1fr));gap:.9rem}
.quiz-card{
  background:var(--card);border:1px solid var(--line);border-radius:16px;
  padding:1rem;box-shadow:var(--shadow);display:flex;flex-direction:column;gap:.6rem;
}
.quiz-card-top{display:flex;align-items:center;justify-content:space-between;gap:.5rem}
.badge{
  background:var(--gold-soft);color:#6b4b18;border-radius:999px;
  padding:.2rem .55rem;font-size:.7rem;font-weight:800;letter-spacing:.04em;
  text-transform:uppercase;
}
.quiz-card h3{font-size:1.02rem;min-height:2.5em}
.quiz-card p{color:var(--muted);font-size:.84rem;margin:0}
.quiz-card .btn{margin-top:auto;align-self:flex-start}
.quiz-top{display:flex;justify-content:space-between;align-items:center;gap:1rem;flex-wrap:wrap;margin-bottom:.8rem}
.quiz-meta{color:var(--muted);font-size:.86rem}
.progress{height:8px;background:#e3dccd;border-radius:999px;overflow:hidden;margin:.2rem 0 1rem}
.progress span{display:block;height:100%;background:var(--gold);transition:width .25s ease}
.question-card{
  background:var(--card);border:1px solid var(--line);border-radius:20px;
  padding:1.25rem;box-shadow:var(--shadow);
}
.question-card h2{font-size:clamp(1.25rem,2.5vw,1.7rem);margin:.45rem 0 1rem}
.options{display:grid;gap:.55rem}
.option{
  display:flex;gap:.7rem;align-items:flex-start;text-align:left;
  background:#fff;border:1px solid var(--line);border-radius:11px;
  padding:.75rem .85rem;color:var(--ink);width:100%;
}
.option:hover:not(:disabled){border-color:var(--gold);background:#fffaf0}
.option:disabled{cursor:default;opacity:1}
.option-letter{
  display:grid;place-items:center;min-width:1.65rem;height:1.65rem;border-radius:50%;
  background:#eee7d8;font-weight:800;font-size:.75rem;flex:none;
}
.option.is-correct{border-color:var(--green);background:var(--green-soft)}
.option.is-correct .option-letter{background:var(--green);color:#fff}
.option.is-wrong{border-color:var(--red);background:var(--red-soft)}
.option.is-wrong .option-letter{background:var(--red);color:#fff}
.feedback{margin-top:1rem;padding:.9rem 1rem;border-radius:12px;border:1px solid}
.feedback.good{background:var(--green-soft);border-color:#b8d8c4}
.feedback.bad{background:var(--red-soft);border-color:#e5bebe}
.feedback p{margin:.3rem 0}
.hint{color:var(--muted);font-size:.85rem;margin:1rem 0 0}
.action-row{display:flex;gap:.6rem;flex-wrap:wrap;margin-top:1rem}
.results-card{
  background:var(--card);border:1px solid var(--line);border-radius:20px;
  padding:1.3rem;box-shadow:var(--shadow);
}
.score-big{font-family:Georgia,serif;font-size:clamp(2.4rem,7vw,4.2rem);line-height:1;margin:.2rem 0 .4rem}
.result-actions{display:flex;gap:.6rem;flex-wrap:wrap;margin:1rem 0 1.4rem}
.review-list{list-style:none;padding:0;margin:0;display:grid;gap:.7rem}
.review-list li{border:1px solid var(--line);border-radius:12px;padding:.8rem .9rem;background:#fff}
.review-list li.good{border-left:4px solid var(--green)}
.review-list li.bad{border-left:4px solid var(--red)}
.review-list p{margin:.28rem 0}
.muted{color:var(--muted)}
.site-footer{border-top:1px solid var(--line);background:#efe8da;color:var(--muted);font-size:.82rem}
.site-footer .wrap{padding:1.2rem 1rem}
@media(max-width:860px){
  .hero{grid-template-columns:1fr;padding-top:1.4rem}
  .split{grid-template-columns:1fr}
  .summary-nav{position:static;flex-direction:row;overflow-x:auto;max-height:none;padding-bottom:.45rem}
  .summary-link{min-width:205px}
  .summary-content{padding:1.05rem}
  .section-head{display:block}
  .section-head p{margin-top:.4rem}
  .site-header{position:static}
}
@media(max-width:560px){
  .header-inner{flex-direction:column;align-items:stretch;gap:.5rem}
  .brand{justify-content:flex-start}
  .hero-panel{grid-template-columns:1fr 1fr}
  .stat{padding:.8rem}
  .stat strong{font-size:1.65rem}
  .wrap{padding:1.3rem .8rem 3rem}
  h1{font-size:1.9rem}
  .question-card,.results-card{padding:1rem}
  .option{padding:.7rem}
  .summary-toolbar{align-items:flex-start;flex-direction:column}
}
@media(prefers-reduced-motion:reduce){
  html{scroll-behavior:auto}
  .btn,.progress span{transition:none}
  .btn:hover{transform:none}
}
@media print{
  .site-header,.site-footer,.page-head,.btn,.summary-toolbar,.summary-footer{display:none!important}
  body{background:#fff}
  .wrap{max-width:none;padding:0}
  .summary-content,.question-card,.results-card{box-shadow:none;border:0;padding:0}
  .prose h2{break-after:avoid}
}
</style>
</head>
<body>
<header class="site-header">
  <div class="header-inner">
    <a class="brand" href="#" data-action="tab" data-tab="home">
      <span class="brand-mark">AH</span>
      <span class="brand-text"><strong>Adventist Heritage</strong><small>RELH155 study pack</small></span>
    </a>
    <nav class="tabs" aria-label="Study sections">
      <button class="tab is-active" data-action="tab" data-tab="home">Home</button>
      <button class="tab" data-action="tab" data-tab="summaries">Summaries</button>
      <button class="tab" data-action="tab" data-tab="quizzes">Quizzes</button>
      <button class="tab" data-action="tab" data-tab="cheat">Cheat sheet</button>
    </nav>
  </div>
</header>
<main id="app" class="wrap"></main>
<footer class="site-footer">
  <div class="wrap">Built from the Adventist Heritage class folder: Knight textbook, class slides, question banks and revision questions.</div>
</footer>
<script>
const DATA = __DATA__;
const CHEAT = __CHEAT__;
const LETTERS = ["A","B","C","D"];
const app = document.getElementById("app");
const state = {
  tab: "home",
  summaryId: DATA.summaries[0].id,
  quizId: null,
  qIndex: 0,
  score: 0,
  answered: false,
  selected: null,
  answers: [],
  finished: false
};

function esc(value) {
  return String(value).replace(/[&<>"']/g, function (character) {
    return {"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[character];
  });
}

function summaryById(id) {
  return DATA.summaries.find(function (summary) { return summary.id === id; });
}

function quizById(id) {
  return DATA.quizzes.find(function (quiz) { return quiz.id === id; });
}

function totalQuestions() {
  return DATA.quizzes.reduce(function (total, quiz) { return total + quiz.questions.length; }, 0);
}

function updateTabs() {
  document.querySelectorAll(".tab").forEach(function (tab) {
    tab.classList.toggle("is-active", tab.dataset.tab === state.tab);
  });
}

function scrollTop() {
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  window.scrollTo({top: 0, behavior: reduce ? "auto" : "smooth"});
}

function homeHTML() {
  const cards = DATA.summaries.map(function (summary) {
    return '<article class="topic-card">' +
      '<div class="topic-top"><span class="topic-number">' + summary.id + '</span><span class="topic-tag">Topic</span></div>' +
      '<h3>' + esc(summary.title) + '</h3>' +
      '<div class="card-actions">' +
        '<button class="btn btn-small" data-action="open-summary" data-id="' + summary.id + '">Summary</button>' +
        '<button class="btn btn-small btn-primary" data-action="open-quiz" data-id="' + summary.id + '">Quiz</button>' +
      '</div>' +
    '</article>';
  }).join("");
  return '<section class="hero">' +
    '<div>' +
      '<p class="eyebrow">RELH155 · Adventist Heritage</p>' +
      '<h1>Everything you need for the mid-semester exam.</h1>' +
      '<p class="lede">Ten topic summaries, ' + totalQuestions() + ' practice questions with instant explanations, and a one-page cheat sheet. Built only from your class folder.</p>' +
      '<div class="hero-actions">' +
        '<button class="btn btn-primary" data-action="tab" data-tab="summaries">Read summaries</button>' +
        '<button class="btn btn-secondary" data-action="tab" data-tab="quizzes">Start a quiz</button>' +
      '</div>' +
    '</div>' +
    '<div class="hero-panel">' +
      '<div class="stat"><strong>' + DATA.summaries.length + '</strong><span>topic summaries</span></div>' +
      '<div class="stat"><strong>' + totalQuestions() + '</strong><span>practice questions</span></div>' +
      '<div class="stat"><strong>1</strong><span>cheat sheet</span></div>' +
      '<div class="stat"><strong>100%</strong><span>from your folder</span></div>' +
    '</div>' +
  '</section>' +
  '<section class="section">' +
    '<div class="section-head"><div><p class="eyebrow">The full course</p><h2>10 topics, one story</h2></div><p>Read a topic, then test it immediately. Every quiz gives the answer and a short explanation.</p></div>' +
    '<div class="topic-grid">' + cards + '</div>' +
  '</section>' +
  '<section class="study-plan">' +
    '<div class="plan-card">' +
      '<p class="eyebrow">Tonight\'s route</p>' +
      '<h2>A simple exam plan</h2>' +
      '<ol class="plan-list">' +
        '<li><strong>Skim the cheat sheet.</strong> Lock in the dates, names and lists first.</li>' +
        '<li><strong>Read the summaries topic by topic.</strong> Stop after each one and say the big idea out loud.</li>' +
        '<li><strong>Take the matching quiz.</strong> Read the explanation for every miss, not just the score.</li>' +
        '<li><strong>Return to the weak topics.</strong> Use the summary links, then retake the quiz.</li>' +
      '</ol>' +
    '</div>' +
  '</section>';
}

function summariesHTML() {
  const summary = summaryById(state.summaryId) || DATA.summaries[0];
  const index = DATA.summaries.findIndex(function (item) { return item.id === summary.id; });
  const previous = DATA.summaries[index - 1];
  const next = DATA.summaries[index + 1];
  const nav = DATA.summaries.map(function (item) {
    return '<button class="summary-link ' + (item.id === summary.id ? 'is-active' : '') + '" data-action="select-summary" data-id="' + item.id + '">' +
      '<span>' + item.id + '</span><span>' + esc(item.title) + '</span>' +
    '</button>';
  }).join("");
  return '<section class="page-head"><p class="eyebrow">Summaries</p><h1>10 topics, one story</h1><p class="lede">Concise notes with exam focus, key dates, memory aids and source cautions.</p></section>' +
    '<div class="split">' +
      '<aside class="summary-nav" aria-label="Topics">' + nav + '</aside>' +
      '<article class="summary-content">' +
        '<div class="summary-toolbar"><span class="pill">Topic ' + summary.id + '</span><button class="btn btn-small" data-action="open-quiz" data-id="' + summary.id + '">Quiz this topic</button></div>' +
        '<div class="prose">' + summary.html + '</div>' +
        '<div class="summary-footer">' +
          (previous ? '<button class="btn btn-small" data-action="select-summary" data-id="' + previous.id + '">&larr; ' + esc(previous.title) + '</button>' : '<span></span>') +
          (next ? '<button class="btn btn-small" data-action="select-summary" data-id="' + next.id + '">' + esc(next.title) + ' &rarr;</button>' : '<span></span>') +
        '</div>' +
      '</article>' +
    '</div>';
}

function quizzesHTML() {
  const quiz = state.quizId ? quizById(state.quizId) : null;
  if (quiz) {
    return state.finished ? resultsHTML(quiz) : questionHTML(quiz);
  }
  const cards = DATA.quizzes.map(function (item) {
    return '<article class="quiz-card">' +
      '<div class="quiz-card-top"><span class="topic-number">' + item.id + '</span><span class="badge">' + item.questions.length + ' questions</span></div>' +
      '<h3>' + esc(item.title) + '</h3>' +
      '<p>Multiple choice. Instant feedback. Answer key at the end.</p>' +
      '<button class="btn btn-primary btn-small" data-action="start-quiz" data-id="' + item.id + '">Start quiz</button>' +
    '</article>';
  }).join("");
  return '<section class="page-head"><p class="eyebrow">Quizzes</p><h1>Test yourself</h1><p class="lede">' + totalQuestions() + ' questions across all 10 topics. Choose an answer to see the result and the explanation immediately.</p></section>' +
    '<div class="quiz-grid">' + cards + '</div>';
}

function questionHTML(quiz) {
  const question = quiz.questions[state.qIndex];
  const selected = state.selected;
  const correct = state.answered && selected === question.answer;
  const progress = ((state.qIndex + (state.answered ? 1 : 0)) / quiz.questions.length) * 100;
  const options = question.options.map(function (option, index) {
    let className = "option";
    if (state.answered) {
      if (index === question.answer) className += " is-correct";
      else if (index === selected) className += " is-wrong";
    }
    return '<button class="' + className + '" data-action="answer" data-index="' + index + '"' + (state.answered ? ' disabled' : '') + '>' +
      '<span class="option-letter">' + LETTERS[index] + '</span><span>' + esc(option) + '</span>' +
    '</button>';
  }).join("");
  let feedback = "";
  if (state.answered) {
    feedback = '<div class="feedback ' + (correct ? 'good' : 'bad') + '">' +
      '<strong>' + (correct ? 'Correct.' : 'Not quite.') + '</strong>' +
      '<p>The correct answer is <strong>' + LETTERS[question.answer] + '. ' + esc(question.options[question.answer]) + '</strong>.</p>' +
      '<p>' + esc(question.explanation) + '</p>' +
    '</div>';
  }
  const last = state.qIndex === quiz.questions.length - 1;
  const action = state.answered
    ? '<div class="action-row"><button class="btn btn-primary" data-action="' + (last ? 'finish' : 'next') + '">' + (last ? 'See results' : 'Next question') + '</button></div>'
    : '<p class="hint">Choose one answer. Feedback appears immediately.</p>';
  return '<div class="quiz-top">' +
      '<button class="btn btn-small" data-action="back-quizzes">&larr; All quizzes</button>' +
      '<div class="quiz-meta">Question ' + (state.qIndex + 1) + ' of ' + quiz.questions.length + ' · Score ' + state.score + '</div>' +
    '</div>' +
    '<div class="progress" aria-hidden="true"><span style="width:' + progress + '%"></span></div>' +
    '<section class="question-card">' +
      '<p class="eyebrow">Quiz ' + quiz.id + ' · ' + esc(quiz.title) + '</p>' +
      '<h2>' + esc(question.q) + '</h2>' +
      '<div class="options">' + options + '</div>' +
      feedback +
      action +
    '</section>';
}

function resultsHTML(quiz) {
  const percent = Math.round((state.score / quiz.questions.length) * 100);
  let message = "Keep going. Use the cheat sheet, then retake the quiz.";
  if (percent >= 90) message = "Excellent. You are exam-ready.";
  else if (percent >= 75) message = "Strong. Review the misses and you are set.";
  else if (percent >= 60) message = "Good start. Re-read the summary for the missed items.";
  const review = quiz.questions.map(function (question, index) {
    const answer = state.answers[index];
    const correct = answer && answer.correct;
    const yourText = answer ? question.options[answer.selected] : "No answer";
    return '<li class="' + (correct ? 'good' : 'bad') + '">' +
      '<p><strong>' + (index + 1) + '. ' + esc(question.q) + '</strong></p>' +
      '<p class="muted">Your answer: ' + esc(yourText) + '</p>' +
      '<p class="muted">Correct: ' + LETTERS[question.answer] + '. ' + esc(question.options[question.answer]) + '</p>' +
      '<p>' + esc(question.explanation) + '</p>' +
    '</li>';
  }).join("");
  return '<div class="quiz-top">' +
      '<button class="btn btn-small" data-action="back-quizzes">&larr; All quizzes</button>' +
      '<div class="quiz-meta">Quiz ' + quiz.id + '</div>' +
    '</div>' +
    '<section class="results-card">' +
      '<p class="eyebrow">Quiz complete</p>' +
      '<h1>' + esc(quiz.title) + '</h1>' +
      '<p class="score-big">' + state.score + ' / ' + quiz.questions.length + '</p>' +
      '<p class="lede">' + percent + '% · ' + message + '</p>' +
      '<div class="result-actions">' +
        '<button class="btn btn-primary" data-action="retake">Retake quiz</button>' +
        '<button class="btn" data-action="back-quizzes">Choose another quiz</button>' +
      '</div>' +
      '<h2>Review</h2>' +
      '<ol class="review-list">' + review + '</ol>' +
    '</section>';
}

function cheatHTML() {
  return '<section class="page-head"><p class="eyebrow">Revision</p><h1>One-page cheat sheet</h1><p class="lede">The dates, names and lists most likely to be tested. Print it or keep it open on your phone.</p><div class="hero-actions"><button class="btn btn-small" data-action="print">Print cheat sheet</button></div></section>' +
    '<article class="prose">' + CHEAT + '</article>';
}

function render() {
  if (state.tab === "home") app.innerHTML = homeHTML();
  else if (state.tab === "summaries") app.innerHTML = summariesHTML();
  else if (state.tab === "quizzes") app.innerHTML = quizzesHTML();
  else app.innerHTML = cheatHTML();
  updateTabs();
}

function startQuiz(id) {
  state.tab = "quizzes";
  state.quizId = id;
  state.qIndex = 0;
  state.score = 0;
  state.answered = false;
  state.selected = null;
  state.answers = [];
  state.finished = false;
  render();
  scrollTop();
}

function answer(index) {
  if (state.answered) return;
  const quiz = quizById(state.quizId);
  const question = quiz.questions[state.qIndex];
  state.selected = index;
  state.answered = true;
  const correct = index === question.answer;
  if (correct) state.score += 1;
  state.answers[state.qIndex] = {selected: index, correct: correct};
  render();
}

document.addEventListener("click", function (event) {
  const target = event.target.closest("[data-action]");
  if (!target) return;
  const action = target.dataset.action;
  if (action === "tab") {
    event.preventDefault();
    state.tab = target.dataset.tab;
    if (state.tab !== "quizzes") {
      state.quizId = null;
      state.finished = false;
    }
    render();
    scrollTop();
    return;
  }
  if (action === "open-summary") {
    state.tab = "summaries";
    state.summaryId = target.dataset.id;
    render();
    scrollTop();
    return;
  }
  if (action === "select-summary") {
    state.summaryId = target.dataset.id;
    render();
    scrollTop();
    return;
  }
  if (action === "open-quiz" || action === "start-quiz") {
    startQuiz(target.dataset.id);
    return;
  }
  if (action === "answer") {
    answer(Number(target.dataset.index));
    return;
  }
  if (action === "next") {
    state.qIndex += 1;
    state.answered = false;
    state.selected = null;
    render();
    scrollTop();
    return;
  }
  if (action === "finish") {
    state.finished = true;
    render();
    scrollTop();
    return;
  }
  if (action === "retake") {
    startQuiz(state.quizId);
    return;
  }
  if (action === "back-quizzes") {
    state.quizId = null;
    state.finished = false;
    render();
    scrollTop();
    return;
  }
  if (action === "print") {
    window.print();
  }
});

render();
</script>
</body>
</html>
"""
    page = (
        template.replace("__DATA__", data_json)
        .replace("__CHEAT__", json.dumps(cheat_html, ensure_ascii=False).replace("<", "\\u003c"))
    )
    (SITE_DIR / "index.html").write_text(page, encoding="utf-8")


def main():
    SITE_DIR.mkdir(exist_ok=True)
    summaries = load_summaries()
    quizzes = load_quizzes()
    if not summaries:
        raise SystemExit("No summaries found")
    if not quizzes:
        raise SystemExit("No quiz JSON files found")
    write_quiz_files(summaries, quizzes)
    write_all_summaries(summaries)
    write_site(summaries, quizzes)
    print(f"Summaries: {len(summaries)}")
    print(f"Quizzes: {len(quizzes)}")
    print(f"Questions: {sum(len(quiz['questions']) for quiz in quizzes)}")
    print(f"Site: {SITE_DIR / 'index.html'}")


if __name__ == "__main__":
    main()
