import html
import re


FENCED_CODE_RE = re.compile(r"```([a-zA-Z0-9_+-]*)\n(.*?)```", re.DOTALL)
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
ITALIC_RE = re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)")

PY_KEYWORDS = (
    "False", "None", "True", "and", "as", "assert", "async", "await", "break",
    "class", "continue", "def", "del", "elif", "else", "except", "finally",
    "for", "from", "global", "if", "import", "in", "is", "lambda", "nonlocal",
    "not", "or", "pass", "raise", "return", "try", "while", "with", "yield",
)
PY_KW_RE = re.compile(r"\b(" + "|".join(PY_KEYWORDS) + r")\b")
COMMENT_RE = re.compile(r"(#.*)$", re.MULTILINE)
STRING_RE = re.compile(r"(&quot;.*?&quot;|&#x27;.*?&#x27;)")


def extract_code_blocks(text):
    blocks = []
    for match in FENCED_CODE_RE.finditer(text or ""):
        blocks.append({
            "language": (match.group(1) or "text").strip(),
            "code": match.group(2).rstrip("\n"),
        })
    return blocks


def _highlight_code(code, language=""):
    escaped = html.escape(code)
    lang = (language or "").lower()
    if lang in ("py", "python", ""):
        escaped = STRING_RE.sub(r'<span style="color:#86efac;">\1</span>', escaped)
        escaped = PY_KW_RE.sub(r'<span style="color:#c084fc;font-weight:bold;">\1</span>', escaped)
        escaped = COMMENT_RE.sub(r'<span style="color:#64748b;font-style:italic;">\1</span>', escaped)
    return escaped


def _format_inline_text(segment):
    placeholders = {}

    def store_inline(match):
        token = f"@@INLINE_{len(placeholders)}@@"
        placeholders[token] = (
            '<code style="background:#1e293b;color:#38bdf8;'
            'padding:1px 5px;border-radius:4px;font-family:monospace;">'
            f'{html.escape(match.group(1))}</code>'
        )
        return token

    working = INLINE_CODE_RE.sub(store_inline, segment)
    escaped = html.escape(working)
    escaped = BOLD_RE.sub(r"<b>\1</b>", escaped)
    escaped = ITALIC_RE.sub(r"<i>\1</i>", escaped)

    lines_out = []
    for line in escaped.splitlines():
        stripped = line.strip()
        if stripped.startswith("### "):
            lines_out.append(f'<div style="color:#7dd3fc;font-weight:bold;margin:6px 0 2px 0;">{stripped[4:]}</div>')
        elif stripped.startswith("## "):
            lines_out.append(f'<div style="color:#38bdf8;font-size:14px;font-weight:bold;margin:8px 0 3px 0;">{stripped[3:]}</div>')
        elif stripped.startswith("# "):
            lines_out.append(f'<div style="color:#a78bfa;font-size:15px;font-weight:bold;margin:8px 0 4px 0;">{stripped[2:]}</div>')
        elif stripped.startswith("- ") or stripped.startswith("* "):
            lines_out.append(f'<div style="margin-left:12px;">• {stripped[2:]}</div>')
        else:
            lines_out.append(line + "<br>")

    rendered = "".join(lines_out)
    for token, replacement in placeholders.items():
        rendered = rendered.replace(token, replacement)
    return rendered


def markdown_to_html(text):
    raw = str(text or "")
    parts = []
    cursor = 0
    for match in FENCED_CODE_RE.finditer(raw):
        if match.start() > cursor:
            parts.append(_format_inline_text(raw[cursor:match.start()]))
        lang = (match.group(1) or "código").strip()
        code = match.group(2).rstrip("\n")
        highlighted = _highlight_code(code, lang)
        parts.append(
            f'<div style="background:#070d1d;border:1px solid #2b3863;'
            f'border-radius:6px;padding:8px;margin:6px 0;">'
            f'<div style="color:#7dd3fc;font-size:11px;margin-bottom:4px;">{html.escape(lang)}</div>'
            f'<pre style="margin:0;color:#e2e8f0;font-family:monospace;white-space:pre-wrap;">'
            f'{highlighted}</pre></div>'
        )
        cursor = match.end()

    if cursor < len(raw):
        parts.append(_format_inline_text(raw[cursor:]))

    return "".join(parts)
