"""Build reader/*.html from the participant Markdown.

The labs stay in Markdown for the exercise build. This is a separate reading
copy: one HTML page per lab, with the width and navigation of a short book.
"""

from __future__ import annotations

import html
import re
import shutil
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reader"
ASSETS = Path(__file__).resolve().parent

SLUG_REMOVE = re.compile(r"[!\"#$%&'()*+,./:;<=>?@\[\\\]^`{|}~]+")
HEADING_RE = re.compile(r"^(#+) (.+)$")
TIME_RE = re.compile(r"\*\*Suggested time:\*\*\s*(.+)")
FENCE_RE = re.compile(r"```[\s\S]*?```")
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
LINK_RE = re.compile(r"(!?)\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
ATTR_RE = re.compile(r"((?:href|src)=[\"'])([^\"']+)")
MATH_BLOCK_RE = re.compile(r"\$\$([\s\S]+?)\$\$")
MATH_INLINE_RE = re.compile(r"(?<!\\)\$(?!\$)(.+?)(?<!\\)\$", re.S)
HTML_BLOCK_RE = re.compile(r"<(details|blockquote)\b(?![^>]*\bmarkdown=)")
MERMAID_RE = re.compile(
    r'<pre><code class="language-mermaid">(.*?)</code></pre>', re.S
)

DAY_TITLES = {
    0: "Setup",
    1: "LLM internals",
    2: "Coding agents and control",
    3: "Inference security",
    4: "Training and data",
    5: "Adversarial ML",
    6: "Infrastructure",
    7: "Threat modeling and hardware",
}

SKIP_PREFIXES = (
    "contributors/",
    "6.1-side-channel-monitoring/viewer/",
    "6.1-side-channel-monitoring/setup/",
    "6.1-side-channel-monitoring/experiments/",
)


def main() -> None:
    # Only the contents-list pages are written. Section README files stay Markdown.
    primary = [rel for rel in collect_sources() if is_primary(rel)]
    primary.sort(key=sort_key)
    names = assign_names(primary)
    pages = {rel.as_posix(): f"{names[rel]}.html" for rel in primary}

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "assets").mkdir(exist_ok=True)
    shutil.copy(ASSETS / "reader.css", OUT / "assets" / "style.css")
    shutil.copy(ASSETS / "reader.js", OUT / "assets" / "render.js")
    copy_vendor()

    rendered: dict[Path, str] = {}
    titles: dict[Path, str] = {}
    for rel in primary:
        body, title = convert(rel, pages)
        rendered[rel] = body
        titles[rel] = title

    write_index(primary, titles, pages)
    written = {OUT / "index.html"}
    for index, rel in enumerate(primary):
        prev_rel = primary[index - 1] if index else None
        next_rel = primary[index + 1] if index + 1 < len(primary) else None
        write_page(
            rel,
            rendered[rel],
            titles[rel],
            pages,
            prev_rel,
            next_rel,
            titles,
        )
        written.add(OUT / pages[rel.as_posix()])

    for stale in OUT.glob("*.html"):
        if stale not in written:
            stale.unlink()

    print(f"Wrote {len(written)} pages to {OUT.relative_to(ROOT)}/")


def copy_vendor() -> None:
    """KaTeX 0.16.21 and Mermaid 11.4.1, so equations render without a CDN."""
    vendor = ASSETS / "vendor"
    katex_dst = OUT / "assets" / "katex"
    if katex_dst.exists():
        shutil.rmtree(katex_dst)
    shutil.copytree(vendor / "katex", katex_dst)
    shutil.copy(vendor / "mermaid.min.js", OUT / "assets" / "mermaid.min.js")


def collect_sources() -> list[Path]:
    found: list[Path] = []
    for path in ROOT.rglob("*.md"):
        rel = path.relative_to(ROOT)
        posix = rel.as_posix()
        if any(part.startswith(".") for part in rel.parts):
            continue
        if any(posix.startswith(prefix) for prefix in SKIP_PREFIXES):
            continue
        if posix == "README.md" or path.name == "README.md":
            found.append(rel)
        elif path.name.endswith("_instructions.md"):
            found.append(rel)
        elif path.name in {"llm-training-guide.md", "optional-iaps-discussion.md"}:
            found.append(rel)
    return found


def is_primary(rel: Path) -> bool:
    if rel.name.endswith("_instructions.md"):
        return True
    if rel.as_posix() == "day0-setup/README.md":
        return True
    if rel.as_posix() == "1.0-readings/llm-training-guide.md":
        return True
    return False


def assign_names(sources: list[Path]) -> dict[Path, str]:
    names: dict[Path, str] = {}
    for rel in sources:
        if rel.as_posix() == "README.md":
            names[rel] = "index"
            continue
        folder = rel.parts[0]
        stem = rel.stem
        if stem.endswith("_instructions"):
            short = stem[: -len("_instructions")]
            siblings = [
                other
                for other in sources
                if other.parts[0] == folder and other.name.endswith("_instructions.md")
            ]
            names[rel] = folder if len(siblings) == 1 else f"{folder}-{short}"
        elif rel.name == "llm-training-guide.md":
            names[rel] = folder
        elif rel.name == "README.md" and len(rel.parts) == 2:
            names[rel] = f"{folder}-readme"
        else:
            names[rel] = f"{folder}-{stem.replace('_', '-')}"
    dupes = {name for name in names.values() if list(names.values()).count(name) > 1}
    if dupes:
        raise SystemExit(f"Duplicate reader page names: {sorted(dupes)}")
    return names


def sort_key(rel: Path) -> tuple:
    folder = rel.parts[0]
    if folder.startswith("day0"):
        day = 0
    else:
        match = re.match(r"(\d+)", folder)
        day = int(match.group(1)) if match else 99
    # Setup guide before the day 0 checks. The training guide before section 1.
    rank = 0 if rel.name == "README.md" else 1 if "guide" in rel.name else 2
    return (day, folder, rank, rel.name)


def day_number(rel: Path) -> int:
    return sort_key(rel)[0]


def convert(rel: Path, pages: dict[str, str]) -> tuple[str, str]:
    text = (ROOT / rel).read_text(encoding="utf-8")
    # Slug the real heading text, including inline code, before that code is masked.
    text = stamp_headings(text)
    text, slots = mask_code(text)
    text = rewrite_links(text, rel, pages)
    text = extract_math(text)
    text = HTML_BLOCK_RE.sub(r'<\1 markdown="1"', text)
    text = unmask_code(text, slots)
    body = markdown.markdown(
        text,
        extensions=["extra", "md_in_html", "sane_lists", "attr_list"],
    )
    body = MERMAID_RE.sub(mermaid_block, body)
    body = body.replace("<table>", '<div class="table-wrap"><table>')
    body = body.replace("</table>", "</table></div>")
    title = heading_text(text) or rel.stem
    return body, title


def mask_code(text: str) -> tuple[str, list[str]]:
    slots: list[str] = []

    def repl(match: re.Match[str]) -> str:
        slots.append(match.group(0))
        return f"CODETOKEN{len(slots) - 1}END"

    text = FENCE_RE.sub(repl, text)
    text = INLINE_CODE_RE.sub(repl, text)
    return text, slots


def unmask_code(text: str, slots: list[str]) -> str:
    for index, slot in enumerate(slots):
        text = text.replace(f"CODETOKEN{index}END", slot)
    return text


def rewrite_links(text: str, src: Path, pages: dict[str, str]) -> str:
    def link(match: re.Match[str]) -> str:
        bang, label, url = match.groups()
        return f"{bang}[{label}]({rewrite_url(url, src, pages)})"

    text = LINK_RE.sub(link, text)
    return ATTR_RE.sub(lambda match: match.group(1) + rewrite_url(match.group(2), src, pages), text)


def rewrite_url(url: str, src: Path, pages: dict[str, str]) -> str:
    if re.match(r"^(https?:|mailto:|#)", url):
        return url
    path, sep, frag = url.partition("#")
    path, qsep, query = path.partition("?")
    if not path:
        return url
    target = (ROOT / src).parent.joinpath(path).resolve()
    try:
        rel = target.relative_to(ROOT).as_posix()
    except ValueError:
        return url
    if rel in pages:
        new = pages[rel]
    else:
        new = "../" + rel
    if qsep:
        new += "?" + query
    if sep:
        new += "#" + frag
    return new


def stamp_headings(text: str) -> str:
    """Match the slugs the instruction TOC already links to."""
    counters: dict[str, int] = {}
    lines = []
    in_fence = False
    for line in text.splitlines():
        if line.startswith("```"):
            in_fence = not in_fence
            lines.append(line)
            continue
        if in_fence:
            lines.append(line)
            continue
        match = HEADING_RE.match(line)
        if match is None or "{#" in line:
            lines.append(line)
            continue
        pounds, header = match.groups()
        prefix = header.replace(" ", "-")
        count = counters.get(prefix, 0)
        slug = f"{prefix}-{count}" if count else prefix
        slug = SLUG_REMOVE.sub("", slug.lower())
        counters[prefix] = count + 1
        lines.append(f"{pounds} {header} {{#{slug}}}")
    suffix = "\n" if text.endswith("\n") else ""
    return "\n".join(lines) + suffix


def extract_math(text: str) -> str:
    def block(match: re.Match[str]) -> str:
        latex = html.escape(match.group(1).strip())
        return f'\n\n<div class="tex display">{latex}</div>\n\n'

    def inline(match: re.Match[str]) -> str:
        latex = html.escape(match.group(1).strip())
        return f'<span class="tex">{latex}</span>'

    text = MATH_BLOCK_RE.sub(block, text)
    return MATH_INLINE_RE.sub(inline, text)


def mermaid_block(match: re.Match[str]) -> str:
    return f'<div class="mermaid">{match.group(1)}</div>'


def heading_text(text: str) -> str:
    for line in text.splitlines():
        match = HEADING_RE.match(line)
        if match and match.group(1) == "#":
            return re.sub(r"\s*\{#.*\}\s*$", "", match.group(2)).strip()
    return ""


def short_title(title: str) -> str:
    title = re.sub(r"^Day \d+ — Section [\d.]+:\s*", "", title)
    title = re.sub(r"^Day \d+ —\s*", "", title)
    return title


def suggested_time(rel: Path) -> str:
    readme = ROOT / rel.parts[0] / "README.md"
    if rel.name == "README.md":
        readme = ROOT / rel
    if not readme.is_file():
        return ""
    match = TIME_RE.search(readme.read_text(encoding="utf-8"))
    return match.group(1).strip() if match else ""


def blurb(rel: Path) -> str:
    readme = ROOT / rel.parts[0] / "README.md"
    if not readme.is_file():
        return ""
    text = readme.read_text(encoding="utf-8")
    match = re.search(r"## What to expect\s+(.+?)(?:\n\n|\*\*Suggested time)", text, re.S)
    if not match:
        return ""
    paragraph = re.sub(r"\s+", " ", match.group(1)).strip()
    paragraph = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", paragraph)
    return paragraph


def write_index(primary: list[Path], titles: dict[Path, str], pages: dict[str, str]) -> None:
    groups: dict[int, list[Path]] = {}
    for rel in primary:
        groups.setdefault(day_number(rel), []).append(rel)
    parts = [
        "<p class=\"lede\">Read one section at a time. "
        "This page is the explanation. Do the code in <code>dayN_answers.py</code> "
        "beside it, the same way the lab describes.</p>",
        "<ol class=\"days\">",
    ]
    for day in sorted(groups):
        label = DAY_TITLES.get(day, f"Day {day}")
        parts.append(f"<li class=\"day\"><h2>Day {day} — {label}</h2>")
        for rel in groups[day]:
            time = suggested_time(rel)
            summary = blurb(rel)
            parts.append("<div class=\"section\">")
            parts.append(
                f"<a href=\"{pages[rel.as_posix()]}\">{html.escape(short_title(titles[rel]))}</a>"
            )
            parts.append(f"<span class=\"time\">{html.escape(time)}</span>")
            if summary:
                parts.append(f"<p class=\"blurb\">{html.escape(summary)}</p>")
            parts.append("</div>")
        parts.append("</li>")
    parts.append("</ol>")
    self_study = slice_self_study()
    if self_study:
        parts.append(markdown.markdown(rewrite_links(self_study, Path("README.md"), pages), extensions=["extra"]))
    page = frame("Contents", "\n".join(parts), None, None, has_math=False, has_mermaid=False)
    (OUT / "index.html").write_text(page, encoding="utf-8")


def slice_self_study() -> str:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    start = text.find("## Self-study")
    end = text.find("## License")
    if start < 0:
        return ""
    chunk = text[start:end if end > start else None]
    # That heading lives in the root README, above the slice copied onto the index.
    return chunk.replace(
        "](#completing-exercises)",
        "](../README.md#completing-exercises)",
    )


def write_page(
    rel: Path,
    body: str,
    title: str,
    pages: dict[str, str],
    prev_rel: Path | None,
    next_rel: Path | None,
    titles: dict[Path, str],
) -> None:
    time = suggested_time(rel)
    kicker_bits = [f"Day {day_number(rel)}"]
    if time:
        kicker_bits.append(time)
    kicker = f"<p class=\"kicker\">{html.escape(' · '.join(kicker_bits))}</p>"
    prev_link = nav_link("prev", "Previous", prev_rel, pages, titles) if prev_rel else ""
    next_link = nav_link("next", "Next", next_rel, pages, titles) if next_rel else ""
    page = frame(
        short_title(title),
        kicker + body,
        prev_link,
        next_link,
        has_math='class="tex' in body,
        has_mermaid='class="mermaid"' in body,
    )
    (OUT / pages[rel.as_posix()]).write_text(page, encoding="utf-8")


def nav_link(kind: str, direction: str, rel: Path, pages: dict[str, str], titles: dict[Path, str]) -> str:
    href = pages[rel.as_posix()]
    name = html.escape(short_title(titles[rel]))
    rel_attr = "prev" if kind == "prev" else "next"
    return (
        f'<a class="{kind}" href="{href}" rel="{rel_attr}">'
        f'<span class="dir">{direction}</span><span class="name">{name}</span></a>'
    )


def frame(title: str, body: str, prev_link: str | None, next_link: str | None, has_math: bool, has_mermaid: bool) -> str:
    prev = prev_link or ""
    nxt = next_link or ""
    scripts = ['<script src="assets/render.js" defer></script>']
    if has_math:
        scripts.insert(0, '<link rel="stylesheet" href="assets/katex/katex.min.css">')
        scripts.insert(1, '<script src="assets/katex/katex.min.js" defer></script>')
    if has_mermaid:
        scripts.insert(0, '<script src="assets/mermaid.min.js" defer></script>')
    head_extra = "\n".join(scripts)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<link rel="stylesheet" href="assets/style.css">
{head_extra}
</head>
<body>
<a class="skip" href="#content">Skip to content</a>
<nav class="bar" aria-label="Section">
  <a class="contents" href="index.html">Contents</a>
  {prev}
  {nxt}
</nav>
<main class="sheet" id="content">
{body}
</main>
</body>
</html>
"""


if __name__ == "__main__":
    main()
