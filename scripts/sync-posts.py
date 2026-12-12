#!/usr/bin/env python3
"""Build euoom.github.io from public Knowledge Base markdown."""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import urlparse
from xml.sax.saxutils import escape as xml_escape

import base64
import binascii
import hashlib
import math
import shutil
from urllib.parse import unquote, unquote_to_bytes
from xml.etree import ElementTree
import yaml
from markdown_it import MarkdownIt

SCRIPT_ROOT = Path(__file__).resolve().parent
SITE_ROOT = SCRIPT_ROOT.parent
CONFIG_FILE = SCRIPT_ROOT / "config.json"
POSTS_OUTPUT_DIR = SITE_ROOT / "post"
INDEX_OUTPUT_FILE = SITE_ROOT / "posts.json"
GENERATED_IMAGES_DIR = SITE_ROOT / "images" / "generated"
SITE_URL = "https://euoom.github.io"
SITE_TITLE = "euoom — 블로그"
SITE_DESCRIPTION = "만들고, 실험하고, 배운 것을 기록하는 기술 아카이브."

MD = MarkdownIt("commonmark", {"html": False, "linkify": True, "typographer": False}).enable("table")

GATEWAY_ARTIFACTS_ROOT = Path.home() / ".local" / "state" / "euoom-ai-gateway" / "artifacts"
SVG_NAMESPACE = "{http://www.w3.org/2000/svg}"
SVG_STATIC_ELEMENTS = frozenset({
    "svg", "g", "defs", "title", "desc", "rect", "circle", "ellipse", "line",
    "polyline", "polygon", "path", "text", "tspan", "textPath", "use", "symbol",
    "marker", "clipPath", "mask", "pattern", "linearGradient", "radialGradient", "stop",
})
CALLOUT_ICONS = {
    "note": "◈", "summary": "✦", "abstract": "✦", "tldr": "✦", "info": "ℹ",
    "tip": "✧", "hint": "✧", "important": "!", "warning": "▲", "caution": "▲",
    "danger": "✕", "example": "▸", "quote": "”",
}
CALLOUT_TITLES = {
    "note": "Note", "summary": "Summary", "abstract": "Abstract", "tldr": "TL;DR", "info": "Info",
    "tip": "Tip", "hint": "Hint", "important": "Important", "warning": "Warning", "caution": "Caution",
    "danger": "Danger", "example": "Example", "quote": "Quote",
}


def load_source() -> Path:
    """Resolve KB source from explicit overrides, then the shared workspace convention."""
    knowledge_base_root = os.environ.get("KB_ROOT", "").strip()
    if not knowledge_base_root and CONFIG_FILE.is_file():
        config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        knowledge_base_root = str(config.get("knowledge_base_root") or "").strip()
    if knowledge_base_root:
        return Path(knowledge_base_root).expanduser() / "public" / "post"

    workspace_root = SITE_ROOT.parent.parent
    default_root = workspace_root / "knowledge-base"
    if not default_root.is_dir():
        raise SystemExit(
            f"Knowledge Base not found at workspace default: {default_root}. "
            "Set KB_ROOT or scripts/config.json to override it."
        )
    return default_root / "public" / "post"


def parse_frontmatter(raw: str) -> tuple[dict, str]:
    if not raw.startswith("---"):
        return {}, raw.strip()
    parts = raw.split("---", 2)
    if len(parts) != 3:
        raise ValueError("frontmatter closing delimiter (---) is missing")
    metadata = yaml.safe_load(parts[1]) or {}
    if not isinstance(metadata, dict):
        raise ValueError("frontmatter must be a YAML mapping")
    return metadata, parts[2].strip()


def normalize_date(value, fallback: date) -> str:
    if isinstance(value, date):
        return value.isoformat()
    return str(value) if value else fallback.isoformat()


def normalize_tags(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    raise ValueError("tags must be a string or list")


def normalize_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def normalize_url(value) -> str:
    value = str(value or "").strip()
    if not value:
        return ""
    markdown_match = re.search(r"https?://[^\s)\\]+", value)
    candidate = markdown_match.group(0) if markdown_match else value
    parsed = urlparse(candidate)
    return candidate if parsed.scheme in {"http", "https"} and parsed.netloc else ""


def validate_route(route: str) -> str:
    if not isinstance(route, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*(?:/[a-z0-9]+(?:-[a-z0-9]+)*)*", route):
        raise ValueError(f"invalid post route: {route!r}")
    return route


PROJECT_ROOT = None


def project_metadata(meta: dict, source_dir: Path) -> tuple[str, str]:
    name = str(meta.get("project_source") or "")
    if not name:
        return "기간 미등록", ""
    if name in {".", ".."} or any(char in name for char in ("/", "\\")):
        raise ValueError("project_source must be a project filename without directory or extension")
    project_root = (PROJECT_ROOT or source_dir.parent.parent / "project").resolve()
    source = (project_root / (name + ".md")).resolve()
    if source.parent != project_root:
        raise ValueError("project_source escapes project root")
    data, _ = parse_frontmatter(source.read_text(encoding="utf-8"))
    status = str(data.get("상태") or "")
    period = str(data.get("기간") or "")
    parts = period.split("~", 1)
    start = str(data.get("시작일") or parts[0]).strip()
    end = str(data.get("종료일") or (parts[1] if len(parts) > 1 else "")).strip()
    if not start:
        return "기간 미등록", status
    start = date.fromisoformat(start).strftime("%Y.%m")
    if end:
        end = date.fromisoformat(end).strftime("%Y.%m")
    elif status in {"진행중", "개발중", "운영중", "진행 중"}:
        end = "진행 중"
    else:
        end = "종료일 미등록"
    return f"{start} ~ {end}", status


def normalize_budget(value):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("weekly_budget must be a mapping")
    capacity = value.get("capacity")
    if type(capacity) not in (int, float) or not math.isfinite(capacity) or capacity <= 0:
        raise ValueError("weekly_budget capacity must be a positive number")
    items = value.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("weekly_budget requires items")
    normalized = []
    labels = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("weekly_budget item must be a mapping")
        label, hours = item.get("label"), item.get("hours")
        if not isinstance(label, str) or not label.strip() or label in labels:
            raise ValueError("weekly_budget labels must be non-empty and unique")
        if type(hours) not in (int, float) or not math.isfinite(hours) or hours <= 0:
            raise ValueError("weekly_budget hours must be positive numbers")
        labels.add(label)
        normalized.append({"label": label, "hours": hours})
    if sum(item["hours"] for item in normalized) > capacity + 1e-9:
        raise ValueError("weekly_budget allocation exceeds capacity")
    return {"capacity": capacity, "items": sorted(normalized, key=lambda item: -item["hours"])}


def budget_gauge(budget):
    capacity = budget["capacity"]
    items = budget["items"]
    total = sum(item["hours"] for item in items)
    layers, controls, rows = [], [], []
    for i, item in enumerate(items):
        label = html.escape(item["label"], quote=True)
        hours = f'{item["hours"]:g}'
        share = f'{item["hours"] / capacity * 100:g}'
        attrs = f'data-budget-index="{i}" data-label="{label}" data-hours="{hours}" data-share="{share}" aria-label="{label}, {hours}시간, 주간 예산의 {share}%" aria-pressed="false"'
        layers.append(f'<button type="button" class="budget-layer budget-color-{i % 6}" style="height:{share}%" {attrs}><span aria-hidden="true">{hours}h</span></button>')
        controls.append(f'<button type="button" class="budget-swatch budget-color-{i % 6}" {attrs}><span aria-hidden="true"></span></button>')
        rows.append(f'<tr><td>{label}</td><td>{hours}시간</td><td>{share}%</td></tr>')
    ticks = ''.join(f'<span style="bottom:{i * 25}%">{capacity * i / 4:g}<i></i></span>' for i in range(5))
    table = '<table><thead><tr><th>활동</th><th>주간 배정</th><th>예산 중 비중</th></tr></thead><tbody>' + ''.join(rows) + f'<tr><th>합계</th><td>{total:g}시간</td><td>{total / capacity * 100:g}%</td></tr></tbody></table>'
    return f'''<section class="budget-gauge" data-budget-gauge aria-label="주간 {capacity:g}시간 배정">
<div class="budget-visual"><div class="beaker-rim" aria-hidden="true"></div><div class="beaker-glass"><div class="beaker-liquid">{''.join(layers)}</div><div class="beaker-reflection" aria-hidden="true"></div></div><div class="beaker-scale" aria-hidden="true">{ticks}</div></div>
<div class="budget-info"><p class="budget-eyebrow">WEEKLY BUDGET</p><div class="budget-detail" aria-live="polite" aria-atomic="true"><h3 data-budget-label>주간 시간 예산</h3><p class="budget-value"><strong data-budget-hours>{capacity:g}</strong><span>시간</span></p><p class="budget-share" data-budget-share>{len(items)}개 활동에 {total:g}시간 배정</p></div><div class="budget-controls" aria-label="시간 배분 항목 선택">{''.join(controls)}</div></div></section>{table}'''


def sanitize_static_svg(raw: str | bytes) -> str | None:
    """Validate and normalize static SVG markup, stripping unsafe tags/attributes."""
    try:
        source = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        source = source.strip()
        if not source or re.search(r"<!\s*(?:doctype|entity)|<\?xml-stylesheet", source, re.IGNORECASE):
            return None
        # Auto-heal markdown-linkified xmlns (e.g. xmlns="[http://...](http://...)") and missing xmlns on <svg>.
        source = re.sub(
            r'xmlns\s*=\s*(["\'])\[https?://www\.w3\.org/2000/svg\]\(https?://www\.w3\.org/2000/svg\)\1',
            'xmlns="http://www.w3.org/2000/svg"',
            source,
            count=1,
            flags=re.IGNORECASE,
        )
        if re.match(r"^<svg(?=[\s>])(?![^>]*\bxmlns\s*=)", source, re.IGNORECASE):
            source = re.sub(r"^<svg", '<svg xmlns="http://www.w3.org/2000/svg"', source, count=1, flags=re.IGNORECASE)
        root = ElementTree.fromstring(source)
    except (UnicodeError, ElementTree.ParseError):
        return None
    if root.tag != SVG_NAMESPACE + "svg":
        return None

    for element in root.iter():
        if not element.tag.startswith(SVG_NAMESPACE) or element.tag[len(SVG_NAMESPACE):] not in SVG_STATIC_ELEMENTS:
            return None
        for name, value in element.attrib.items():
            local_name = name.rsplit("}", 1)[-1].lower()
            if local_name.startswith("on") or local_name == "base":
                return None
            if local_name == "href" and not re.fullmatch(r"#[\w.:-]+", value):
                return None
            if local_name == "style" and re.search(r"[@\\]|/\*|url\s*\(", value, re.IGNORECASE):
                return None
            if re.search(r"url\s*\(", value, re.IGNORECASE) and not re.fullmatch(
                r"url\(\s*#[\w.:-]+\s*\)", value, re.IGNORECASE,
            ):
                return None

    view_box = re.split(r"[\s,]+", root.get("viewBox", "").strip())
    if len(view_box) == 4:
        try:
            width, height = map(float, view_box[2:])
            if all(math.isfinite(v) and 0 < v <= 32768 for v in (width, height)):
                for axis, size in (("width", width), ("height", height)):
                    current = root.get(axis, "").strip()
                    if not current or current.endswith("%") or current.lower() == "auto":
                        root.set(axis, f"{size:g}")
        except ValueError:
            pass

    ElementTree.register_namespace("", "http://www.w3.org/2000/svg")
    return ElementTree.tostring(root, encoding="unicode")


def materialize_static_assets(body: str, source_file: Path, source_dir: Path, generated_dir: Path | None = None) -> str:
    """Promote local gateway SVGs, SVG data URLs, and relative KB images into static site assets."""
    out_dir = generated_dir if generated_dir is not None else GENERATED_IMAGES_DIR

    def write_generated_svg(data: bytes) -> str | None:
        cleaned = sanitize_static_svg(data)
        if cleaned is None:
            return None
        encoded = cleaned.encode("utf-8")
        digest = hashlib.sha256(encoded).hexdigest()[:16]
        filename = f"svg-{digest}.svg"
        out_dir.mkdir(parents=True, exist_ok=True)
        target = out_dir / filename
        if not target.exists():
            target.write_bytes(encoded)
        return f"/images/generated/{filename}"

    def replace_data_svg(match: re.Match) -> str:
        alt = match.group("alt")
        payload = match.group("data")
        try:
            raw = base64.b64decode(payload, validate=True) if match.group("base64") else unquote_to_bytes(payload)
        except (binascii.Error, ValueError):
            return match.group(0)
        public_path = write_generated_svg(raw)
        return f"![{alt}]({public_path})" if public_path else match.group(0)

    body = re.sub(
        r"!\[(?P<alt>[^\]]*)\]\(<?data:image/svg\+xml(?:;charset=utf-8)?(?P<base64>;base64)?,(?P<data>[^\s<>)]+)>?\)",
        replace_data_svg,
        body,
        flags=re.IGNORECASE,
    )

    def replace_gateway_svg(match: re.Match) -> str:
        alt = match.group("alt")
        filename = match.group("filename")
        artifact_file = GATEWAY_ARTIFACTS_ROOT / "browser-svg" / filename
        if not artifact_file.is_file():
            return match.group(0)
        public_path = write_generated_svg(artifact_file.read_bytes())
        return f"![{alt}]({public_path})" if public_path else match.group(0)

    body = re.sub(
        r"!\[(?P<alt>[^\]]*)\]\(https?://(?:127\.0\.0\.1|localhost)(?::[0-9]+)?/v1/browser-svg/(?P<filename>data-[a-f0-9]{16}\.svg)(?:\?[^)]*)?\)",
        replace_gateway_svg,
        body,
    )

    def replace_relative_image(match: re.Match) -> str:
        alt = match.group("alt")
        raw_path = match.group("path").strip()
        if raw_path.startswith(("/", "http://", "https://", "data:", "#")):
            return match.group(0)
        candidate = (source_file.parent / unquote(raw_path)).resolve()
        kb_root = source_dir.parent.parent.resolve()
        try:
            candidate.relative_to(kb_root)
        except ValueError:
            return match.group(0)
        if not candidate.is_file():
            return match.group(0)
        ext = candidate.suffix.lower()
        if ext == ".svg":
            public_path = write_generated_svg(candidate.read_bytes())
            return f"![{alt}]({public_path})" if public_path else match.group(0)
        if ext in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif"}:
            digest = hashlib.sha256(candidate.read_bytes()).hexdigest()[:16]
            filename = f"{candidate.stem}-{digest}{ext}"
            out_dir.mkdir(parents=True, exist_ok=True)
            target = out_dir / filename
            if not target.exists():
                shutil.copy2(candidate, target)
            return f"![{alt}](/images/generated/{filename})"
        return match.group(0)

    body = re.sub(r"!\[(?P<alt>[^\]]*)\]\((?P<path>[^)\s]+)\)", replace_relative_image, body)
    return body


def build_post(source: Path, source_dir: Path, generated_dir: Path | None = None) -> dict:
    meta, body = parse_frontmatter(source.read_text(encoding="utf-8"))
    slug = str(meta.get("slug") or source.stem).strip()
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError(f"invalid slug: {slug!r}; use lowercase letters, numbers and hyphens")
    relative = source.relative_to(source_dir)
    parent_parts = relative.parent.parts if relative.parent != Path(".") else ()
    for part in parent_parts:
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", part):
            raise ValueError(f"invalid route segment: {part!r}; use lowercase letters, numbers and hyphens")
    route = "/".join((*parent_parts, slug))
    aliases = meta.get("aliases", [])
    if not isinstance(aliases, list):
        raise ValueError("aliases must be a list of previous post routes")
    aliases = list(dict.fromkeys(validate_route(alias) for alias in aliases))
    if route in aliases:
        raise ValueError("aliases must not include the current route")
    kind = parent_parts[0] if parent_parts else ""
    entry_kind = str(meta.get("kind") or ("project" if kind == "project" and len(parent_parts) == 1 else "plan" if parent_parts[:2] == ("periodic", "monthly") else "article"))
    if entry_kind not in {"project", "article", "solution", "plan"}:
        raise ValueError("kind must be project, article, solution or plan")
    project_period, project_status = project_metadata(meta, source_dir) if entry_kind == "project" else ("", "")
    project = "/".join(parent_parts[:2]) if kind == "project" and len(parent_parts) > 1 else ""
    section = "projects" if entry_kind == "project" else "weekly" if parent_parts[:2] == ("periodic", "weekly") else "events" if kind == "event" else "notes" if kind else ""
    month = str(meta.get("month") or "")
    if entry_kind == "plan":
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", month):
            raise ValueError("monthly plans require month: YYYY-MM")
        date.fromisoformat(month + "-01")
    activity_date = normalize_date(meta.get("activity_date"), date.fromtimestamp(source.stat().st_mtime)) if meta.get("activity_date") else ""
    if activity_date:
        activity_date = date.fromisoformat(activity_date).isoformat()
    attempt = meta.get("attempt", 1)
    if type(attempt) is not int or attempt < 1:
        raise ValueError("attempt must be a positive integer")
    topics = normalize_tags(meta.get("topics"))
    weeks = meta.get("weeks", [])
    if not isinstance(weeks, list):
        raise ValueError("weeks must be a list of ISO week IDs, e.g. 2026-W43")
    for week in weeks:
        if not isinstance(week, str) or not re.fullmatch(r"[0-9]{4}-W[0-9]{2}", week):
            raise ValueError(f"invalid ISO week: {week!r}")
        date.fromisocalendar(int(week[:4]), int(week[-2:]), 1)
    weeks = list(dict.fromkeys(weeks))
    if section == "weekly" and not weeks:
        raise ValueError("weekly reflections require explicit ISO weeks; date is the publication date, not necessarily the review period")
    body = materialize_static_assets(body, source, source_dir, generated_dir=generated_dir)
    return {
        "weekly_budget": normalize_budget(meta.get("weekly_budget")),
        "has_plan": entry_kind == "plan" and any(
            line.strip() and not re.match(r"^\s*(?:#{1,6}(?:\s|$)|[-*+]\s*(?:\[ \])?\s*$)", line)
            for line in re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL).splitlines()
        ),
        "month": month,
        "weeks": weeks,
        "kind": entry_kind,
        "project_period": project_period,
        "project_status": project_status,
        "project": project,
        "activity_date": activity_date,
        "question_id": str(meta.get("question_id") or ""),
        "attempt": attempt,
        "topics": topics,
        "aliases": aliases,
        "section": section,
        "slug": slug,
        "route": route,
        "title": str(meta.get("title") or slug.replace("-", " ").title()).strip(),
        "date": normalize_date(meta.get("date"), date.fromtimestamp(source.stat().st_mtime)),
        "tags": normalize_tags(meta.get("tags")),
        "summary": str(meta.get("summary") or "").strip(),
        "icon": str(meta.get("icon") or "✦").strip(),
        "featured": normalize_bool(meta.get("featured", False)),
        "project_url": normalize_url(meta.get("project_url")),
        "content": body,
    }


def _extract_callouts(source: str) -> tuple[str, list[str]]:
    """Convert Obsidian-style callouts (> [!type] Optional Title) into stashed card HTML."""
    lines = source.splitlines()
    out_lines: list[str] = []
    callout_blocks: list[str] = []
    i = 0
    in_fence = False
    while i < len(lines):
        line = lines[i]
        if re.match(r"^\s*```", line):
            in_fence = not in_fence
            out_lines.append(line)
            i += 1
            continue
        if not in_fence:
            match = re.match(r"^>\s*\[!([A-Za-z0-9_-]+)\](?:[+-])?(?:\s+(.*))?$", line)
            if match:
                raw_type = match.group(1).lower()
                kind = raw_type if raw_type in CALLOUT_TITLES else "note"
                custom_title = (match.group(2) or "").strip()
                title_text = custom_title or CALLOUT_TITLES.get(raw_type, raw_type.capitalize())
                icon = CALLOUT_ICONS.get(raw_type, "◈")
                inner_lines: list[str] = []
                i += 1
                while i < len(lines) and re.match(r"^>", lines[i]):
                    stripped = re.sub(r"^>\s?", "", lines[i])
                    inner_lines.append(stripped)
                    i += 1
                inner_md = "\n".join(inner_lines).strip()
                inner_html = render_markdown(inner_md) if inner_md else ""
                card_html = (
                    f'<aside class="callout-card callout-{html.escape(kind, quote=True)}" data-callout="{html.escape(kind, quote=True)}">'
                    f'<div class="callout-header"><span class="callout-icon" aria-hidden="true">{icon}</span>'
                    f'<strong class="callout-title">{html.escape(title_text)}</strong></div>'
                    f'{f"<div class=\"callout-body\">{inner_html}</div>" if inner_html else ""}'
                    "</aside>"
                )
                index = len(callout_blocks)
                callout_blocks.append(card_html)
                out_lines.append(f"\nEUOOMCALLOUTBLOCK{index}\n")
                continue
        out_lines.append(line)
        i += 1
    return "\n".join(out_lines), callout_blocks


TEXT_COLOR_CLASSES = frozenset({"accent", "green", "blue", "amber", "red", "purple", "muted"})


def _stash_inline_highlights(source: str) -> tuple[str, list[str]]:
    """Convert ==highlight== and Pandoc-style [text]{.color} spans into safe HTML."""
    fenced_blocks: list[str] = []
    inline_spans: list[str] = []

    def stash_fence(match: re.Match) -> str:
        idx = len(fenced_blocks)
        fenced_blocks.append(match.group(0))
        return f"EUOOMHLFENCE{idx}END"

    protected = re.sub(r"```.*?```|`[^`\n]+`", stash_fence, source, flags=re.DOTALL)

    def restore_fences(raw: str) -> str:
        for idx, code in enumerate(fenced_blocks):
            raw = raw.replace(f"EUOOMHLFENCE{idx}END", code)
        return raw

    def stash_color_span(match: re.Match) -> str:
        text = restore_fences(match.group(1))
        attr = match.group(2).strip()
        idx = len(inline_spans)
        if attr.startswith("."):
            cls = attr[1:].lower()
            if cls not in TEXT_COLOR_CLASSES:
                return match.group(0)
            inline_spans.append(f'<span class="text-{cls}">{MD.renderInline(text)}</span>')
        else:
            color_match = re.fullmatch(r"color\s*=\s*(#[0-9a-fA-F]{3,8})", attr)
            if not color_match:
                return match.group(0)
            inline_spans.append(f'<span style="color:{color_match.group(1)}">{MD.renderInline(text)}</span>')
        return f"EUOOMINLINESPAN{idx}END"

    protected = re.sub(
        r"\[([^\]\n]+?)\]\{(\.[a-zA-Z-]+|color\s*=\s*#[0-9a-fA-F]{3,8})\}",
        stash_color_span,
        protected,
    )

    def stash_highlight(match: re.Match) -> str:
        text = restore_fences(match.group(1))
        idx = len(inline_spans)
        inline_spans.append(f'<mark class="hl">{MD.renderInline(text)}</mark>')
        return f"EUOOMINLINESPAN{idx}END"

    protected = re.sub(
        r"(?<!\\)==(?!\s)([^=\n]+?)(?<!\s)(?<!\\)==",
        stash_highlight,
        protected,
    )

    punct_cls = r"[!\"#$%&')+,\-./:;<=>?@\\\]^_|}~”’」』】》〉]"

    def make_cjk_emphasis_stasher(open_tag: str, close_tag: str):
        def _stash(match: re.Match) -> str:
            text = restore_fences(match.group(1))
            idx = len(inline_spans)
            inline_spans.append(f"{open_tag}{MD.renderInline(text)}{close_tag}")
            return f"EUOOMINLINESPAN{idx}END"
        return _stash

    # CriticMarkup strikethrough: {--text--} -> <del>text</del>
    # Keeps '~' and '~~' free for Korean range expressions (e.g. 10~20%).
    protected = re.sub(
        r"(?<!\\)\{--(?!\s)((?:(?!--\})[^\n])+?)(?<!\s)--\}",
        make_cjk_emphasis_stasher("<del>", "</del>"),
        protected,
    )

    # CommonMark rejects closing '*', '**', '***', '_', '__', '___' when preceded by ASCII/CJK
    # punctuation and immediately followed by a Korean particle or word character.
    protected = re.sub(
        rf"(?<!\\)(?<!\*)\*\*\*(?!\s)((?:(?!\*\*\*)[^\n])+?{punct_cls})\*\*\*(?=[가-힣A-Za-z0-9])",
        make_cjk_emphasis_stasher("<strong><em>", "</em></strong>"),
        protected,
    )
    protected = re.sub(
        rf"(?<!\\)(?<!\*)\*\*(?!\s)((?:(?!\*\*)[^\n])+?{punct_cls})\*\*(?=[가-힣A-Za-z0-9])",
        make_cjk_emphasis_stasher("<strong>", "</strong>"),
        protected,
    )
    protected = re.sub(
        rf"(?<!\\)(?<!\*)\*(?!\s)(?!\*)((?:(?!\*)[^\n])+?{punct_cls})\*(?!\*)(?=[가-힣A-Za-z0-9])",
        make_cjk_emphasis_stasher("<em>", "</em>"),
        protected,
    )
    protected = re.sub(
        rf"(?<!\\)(?<![A-Za-z0-9_])___(?!\s)((?:(?!___)[^\n])+?{punct_cls})___(?=[가-힣A-Za-z0-9])",
        make_cjk_emphasis_stasher("<strong><em>", "</em></strong>"),
        protected,
    )
    protected = re.sub(
        rf"(?<!\\)(?<![A-Za-z0-9_])__(?!\s)((?:(?!__)[^\n])+?{punct_cls})__(?=[가-힣A-Za-z0-9])",
        make_cjk_emphasis_stasher("<strong>", "</strong>"),
        protected,
    )
    protected = re.sub(
        rf"(?<!\\)(?<![A-Za-z0-9_])_(?!\s)(?!_)((?:(?!_)[^\n])+?{punct_cls})_(?!_)(?=[가-힣A-Za-z0-9])",
        make_cjk_emphasis_stasher("<em>", "</em>"),
        protected,
    )

    protected = restore_fences(protected)

    return protected, inline_spans


def _stash_math(source: str) -> tuple[str, list[str]]:
    """Protect $$...$$ and $...$ math expressions from markdown-it emphasis/escaping."""
    fenced_blocks: list[str] = []
    math_blocks: list[str] = []

    def stash_fence(match: re.Match) -> str:
        idx = len(fenced_blocks)
        fenced_blocks.append(match.group(0))
        return f"EUOOMCODEFENCE{idx}END"

    protected = re.sub(r"```.*?```|`[^`\n]+`", stash_fence, source, flags=re.DOTALL)

    def stash_display_math(match: re.Match) -> str:
        expr = match.group(1).strip()
        if not expr:
            return match.group(0)
        idx = len(math_blocks)
        math_blocks.append(f'<div class="math-block">$${html.escape(expr)}$$</div>')
        return f"\nEUOOMMATHBLOCK{idx}END\n"

    protected = re.sub(r"\$\$(.+?)\$\$", stash_display_math, protected, flags=re.DOTALL)

    def stash_inline_math(match: re.Match) -> str:
        expr = match.group(1)
        idx = len(math_blocks)
        math_blocks.append(f'<span class="math-inline">${html.escape(expr)}$</span>')
        return f"EUOOMMATHINLINE{idx}END"

    protected = re.sub(
        r"(?<!\\)(?<!\$)\$(?!\s)((?:[^$\n]|\n(?!\s*\n))+?)(?<!\s)(?<!\\)\$(?!\d)",
        stash_inline_math,
        protected,
    )

    for idx, code in enumerate(fenced_blocks):
        protected = protected.replace(f"EUOOMCODEFENCE{idx}END", code)

    return protected, math_blocks


def render_markdown(source: str) -> str:
    mermaid_blocks: list[str] = []
    svg_blocks: list[str] = []
    youtube_blocks: list[str] = []

    source, callout_blocks = _extract_callouts(source)

    def stash_youtube(match: re.Match) -> str:
        video_id = match.group(1)
        start = match.group(2)
        start_query = f"?start={start}" if start else ""
        index = len(youtube_blocks)
        youtube_blocks.append(
            '<div class="video-embed"><iframe '
            f'src="https://www.youtube-nocookie.com/embed/{video_id}{start_query}" '
            'title="YouTube 영상" loading="lazy" '
            'referrerpolicy="strict-origin-when-cross-origin" '
            'allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" '
            'allowfullscreen></iframe></div>'
        )
        return f"\nEUOOMYOUTUBEBLOCK{index}\n"

    # Explicit video directive only; arbitrary HTML/iframes remain disabled.
    source = re.sub(
        r"(?m)^\[youtube:(?:https?://(?:www\.)?youtube\.com/watch\?v=|https?://youtu\.be/)?"
        r"([A-Za-z0-9_-]{11})(?: start=([0-9]+))?\]\s*$",
        stash_youtube,
        source,
    )

    def stash_mermaid(match: re.Match) -> str:
        index = len(mermaid_blocks)
        mermaid_blocks.append(html.escape(match.group(1).strip()))
        return f"\nEUOOMMERMAIDBLOCK{index}\n"

    source = re.sub(r"```mermaid\s*\n(.*?)```", stash_mermaid, source, flags=re.DOTALL)

    def stash_svg(match: re.Match) -> str:
        raw_svg = match.group(1).strip()
        cleaned = sanitize_static_svg(raw_svg)
        index = len(svg_blocks)
        if cleaned is not None:
            svg_blocks.append(f'<figure class="svg-diagram">{cleaned}</figure>')
        else:
            svg_blocks.append(f"<pre><code>{html.escape(raw_svg)}</code></pre>")
        return f"\nEUOOMSVGBLOCK{index}\n"

    def stash_endnote_refs(raw: str) -> tuple[str, list[str]]:
        fenced_blocks: list[str] = []
        endnote_spans: list[str] = []

        def stash_fence(match: re.Match) -> str:
            idx = len(fenced_blocks)
            fenced_blocks.append(match.group(0))
            return f"EUOOMENFENCE{idx}END"

        protected = re.sub(r"```.*?```|`[^`\n]+`", stash_fence, raw, flags=re.DOTALL)

        def stash_ref(match: re.Match) -> str:
            num = match.group(1)
            idx = len(endnote_spans)
            endnote_spans.append(f'<sup id="endnote-ref-{num}"><a href="#endnote-{num}" aria-label="미주 {num}">[{num}]</a></sup>')
            return f"EUOOMENDNOTEREF{idx}END"

        protected = re.sub(r"\[\\\[([1-9]\d*)\\\]\]\(#endnote-\1\)", stash_ref, protected)

        for idx, code in enumerate(fenced_blocks):
            protected = protected.replace(f"EUOOMENFENCE{idx}END", code)
        return protected, endnote_spans

    source = re.sub(r"```svg\s*\n(.*?)```", stash_svg, source, flags=re.DOTALL)
    source, math_blocks = _stash_math(source)
    source, endnote_refs = stash_endnote_refs(source)
    source, inline_spans = _stash_inline_highlights(source)
    rendered = MD.render(source)
    for idx, ref_html in enumerate(endnote_refs):
        rendered = rendered.replace(f"EUOOMENDNOTEREF{idx}END", ref_html)
    for idx, span_html in enumerate(inline_spans):
        for ref_idx, ref_html in enumerate(endnote_refs):
            span_html = span_html.replace(f"EUOOMENDNOTEREF{ref_idx}END", ref_html)
        rendered = rendered.replace(f"EUOOMINLINESPAN{idx}END", span_html)
    # Endnotes use ordinary Markdown links so their text remains readable in other editors.
    rendered = re.sub(
        r'<a href="#endnote-([1-9]\d*)">\[\1\]</a>',
        r'<sup id="endnote-ref-\1"><a href="#endnote-\1" aria-label="미주 \1">[\1]</a></sup>',
        rendered,
    )
    rendered = re.sub(
        r'<li><a href="#endnote-([1-9]\d*)">\1</a>\s*(.*?)</li>',
        r'<li id="endnote-\1" class="inline-note-item">\2 <a href="#endnote-ref-\1" class="inline-note-back" aria-label="본문 위치로 돌아가기">↩</a></li>',
        rendered,
        flags=re.DOTALL,
    )
    rendered = re.sub(
        r'<a href="#note-([a-z0-9-]+)">\[([a-z0-9-]+)\]</a>',
        r'<sup><a href="#note-\1" class="inline-note-ref" aria-label="해설 \2">[\2]</a></sup>',
        rendered,
    )
    rendered = re.sub(
        r'<a href="#note-ref-([a-z0-9-]+)">↩</a>',
        r'<a href="#note-ref-\1" class="inline-note-back" aria-label="본문 위치로 돌아가기">↩</a>',
        rendered,
    )
    rendered = re.sub(
        r'<li><a href="#note-([a-z0-9-]+)">([a-z0-9-]+)</a> ',
        r'<li id="note-\1" class="inline-note-item">',
        rendered,
    )
    def size_slide_comparison(match: re.Match) -> str:
        table = match.group(0)
        headings = [html.unescape(re.sub(r"<[^>]+>", "", value)).strip()
                    for value in re.findall(r"<th\b[^>]*>(.*?)</th>", table, re.DOTALL)]
        if headings == ["모델", "디버깅 결과"]:
            return table.replace('<table>', '<table class="model-results">', 1)
        if headings != ["구분", "내가 기대한 에이전트의 수준", "만들어진 결과물"]:
            return table
        return table.replace("<table>", '<table class="slide-comparison"><colgroup><col class="comparison-label"><col class="comparison-slide"><col class="comparison-slide"></colgroup>', 1)
    rendered = re.sub(r"<table>.*?</table>", size_slide_comparison, rendered, flags=re.DOTALL)
    for index, diagram in enumerate(mermaid_blocks):
        rendered = rendered.replace(
            f"<p>EUOOMMERMAIDBLOCK{index}</p>",
            f'<div class="mermaid">{diagram}</div>',
        )
    for index, diagram in enumerate(svg_blocks):
        rendered = rendered.replace(f"<p>EUOOMSVGBLOCK{index}</p>", diagram)
    for index, card in enumerate(callout_blocks):
        rendered = rendered.replace(f"<p>EUOOMCALLOUTBLOCK{index}</p>", card)
    for index, embed in enumerate(youtube_blocks):
        rendered = rendered.replace(f"<p>EUOOMYOUTUBEBLOCK{index}</p>", embed)
    for index, span_html in enumerate(inline_spans):
        rendered = rendered.replace(f"EUOOMINLINESPAN{index}END", span_html)
    for index, math_html in enumerate(math_blocks):
        rendered = rendered.replace(f"<p>EUOOMMATHBLOCK{index}END</p>", math_html)
        rendered = rendered.replace(f"EUOOMMATHBLOCK{index}END", math_html)
        rendered = rendered.replace(f"EUOOMMATHINLINE{index}END", math_html)
    return rendered


def post_page(post: dict) -> str:
    title = html.escape(post["title"])
    summary = html.escape(post["summary"] or SITE_DESCRIPTION)
    canonical = f"{SITE_URL}/post/{post['route']}/"
    tags = " · ".join(html.escape(tag) for tag in post["tags"])
    project = ""
    if post["project_url"]:
        url = html.escape(post["project_url"], quote=True)
        project = f'<a class="project-link" href="{url}" target="_blank" rel="noopener noreferrer">Open project ↗</a>'
    date_meta = f'<time datetime="{html.escape(post["date"])}">{html.escape(post["date"])}</time>'
    if post.get("kind") == "project":
        date_meta = f'<span class="project-period">{html.escape(post["project_period"])}</span>'
        if post.get("project_status"):
            date_meta += f'<span class="project-status">{html.escape(post["project_status"])}</span>'
    body = render_markdown(post["content"])
    if post.get("weekly_budget"):
        body = body.replace('<p>[weekly-budget]</p>', budget_gauge(post["weekly_budget"]))
    if post.get("kind") == "project":
        body = body.replace('<p>[project-archive]</p>', f'<section data-project-archive="{html.escape(post["route"], quote=True)}" aria-label="프로젝트 공개 학습 기록"><p>공개 기록을 불러오는 중입니다.</p></section>')

    return f'''<!doctype html>
<html lang="ko" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="description" content="{summary}" />
  <meta name="author" content="euoom" />
  <meta name="theme-color" content="#0b0d10" />
  <meta property="og:type" content="article" />
  <meta property="og:title" content="{title}" />
  <meta property="og:description" content="{summary}" />
  <meta property="og:url" content="{canonical}" />
  <meta property="article:published_time" content="{html.escape(post['date'])}" />
  <meta name="twitter:card" content="summary" />
  <link rel="canonical" href="{canonical}" />
  <link rel="alternate" type="application/rss+xml" title="{SITE_TITLE}" href="{SITE_URL}/feed.xml" />
  <title>{title} — euoom</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Fira+Code:wght@400;500;600&family=Inter:wght@400;500;600;700&family=Noto+Sans+KR:wght@400;500;600;700&display=swap" rel="stylesheet" />
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/prismjs@1.29.0/themes/prism-tomorrow.min.css" />
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css" />
  <link rel="stylesheet" href="/styles.css?v=6" />
  <script defer src="https://cdn.jsdelivr.net/npm/prismjs@1.29.0/prism.min.js"></script>
  <script defer src="https://cdn.jsdelivr.net/npm/prismjs@1.29.0/plugins/autoloader/prism-autoloader.min.js"></script>
  <script defer src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
  <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
  <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js"></script>
  <script defer src="/calendar.js?v=20261101-1"></script>
  <script defer src="/post.js?v=20261202-1"></script>
</head>
<body>
  <a class="skip-link" href="#main">본문으로 건너뛰기</a>
  <header class="site-header"><div class="shell header-inner"><a class="brand" href="/"><span class="brand-mark" aria-hidden="true">e.</span><span>euoom</span></a><nav class="site-nav" aria-label="주요 메뉴"><a href="/" class="nav-link">블로그</a><a href="https://github.com/euoom" class="nav-link" target="_blank" rel="noopener noreferrer">GitHub</a><button id="theme-toggle" class="theme-toggle" type="button" aria-label="테마 변경">☀</button></nav></div></header>
  <main id="main" class="shell"><section class="post-detail active"><a class="back-link" href="/">← 블로그로 돌아가기</a><article><header><p class="article-kicker">{html.escape(post['icon'])} · {tags}</p><h1 class="article-title">{title}</h1>{f'<p class="article-summary">{summary}</p>' if post['summary'] else ''}<div class="article-meta">{date_meta}{project}</div></header><div class="markdown-body">{body}</div></article></section></main>
  <footer class="site-footer"><div class="shell footer-inner"><p>© {date.today().year} euoom</p></div></footer>
</body>
</html>
'''


def redirect_page(alias: str, route: str) -> str:
    target = f"/post/{route}/"
    canonical = html.escape(SITE_URL + target, quote=True)
    escaped = html.escape(target, quote=True)
    return f'''<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<link rel="canonical" href="{canonical}">
<meta name="robots" content="noindex,follow">
<meta http-equiv="refresh" content="0; url={escaped}">
<title>글 주소가 변경되었습니다</title>
<script>location.replace({json.dumps(target)} + location.search + location.hash);</script>
</head><body><a href="{escaped}">새 주소에서 글 읽기</a></body></html>
'''


def build_feed(posts: list[dict]) -> str:
    items = []
    kst = timezone(timedelta(hours=9))
    for post in posts:
        url = f"{SITE_URL}/post/{post['route']}/"
        published = datetime.fromisoformat(post["date"]).replace(tzinfo=kst)
        items.append(f'''  <item>
    <title>{xml_escape(post['title'])}</title>
    <link>{url}</link>
    <guid isPermaLink="true">{SITE_URL}/post/{post["aliases"][0] if post.get("aliases") else post["route"]}/</guid>
    <pubDate>{format_datetime(published)}</pubDate>
    <description>{xml_escape(post['summary'])}</description>
  </item>''')
    return f'''<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0"><channel>
  <title>{xml_escape(SITE_TITLE)}</title>
  <link>{SITE_URL}/</link>
  <description>{xml_escape(SITE_DESCRIPTION)}</description>
  <language>ko</language>
{chr(10).join(items)}
</channel></rss>
'''


def build_sitemap(posts: list[dict]) -> str:
    urls = [f"  <url><loc>{SITE_URL}/</loc></url>"]
    urls.extend(f"  <url><loc>{SITE_URL}/post/{post['route']}/</loc><lastmod>{post['date']}</lastmod></url>" for post in posts)
    return '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(urls) + "\n</urlset>\n"


def sync(source_dir: Path, clean: bool = True) -> int:
    if not source_dir.is_dir():
        raise SystemExit(f"Source directory not found: {source_dir}")
    # Validate every canonical route and alias before writing or cleaning output.
    posts = []
    owners = {}
    for source in sorted(source_dir.rglob("*.md")):
        try:
            post = build_post(source, source_dir, generated_dir=GENERATED_IMAGES_DIR)
            if post["kind"] == "plan":
                plan_key = "month:" + post["month"]
                if plan_key in owners:
                    raise ValueError(f"duplicate monthly plan: {post['month']}")
                owners[plan_key] = source
            for route in [post["route"], *post["aliases"]]:
                if route in owners:
                    raise ValueError(f"route collision: {route!r} ({owners[route]} and {source})")
                owners[route] = source
            posts.append(post)
        except Exception as exc:
            raise SystemExit(f"Failed to parse {source.relative_to(source_dir)}: {exc}") from exc
    POSTS_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    expected_files = set()
    for post in posts:
        route = Path(post["route"])
        json_output = POSTS_OUTPUT_DIR / route.parent / f"{route.name}.json"
        json_output.parent.mkdir(parents=True, exist_ok=True)
        json_output.write_text(json.dumps(post, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        page_dir = POSTS_OUTPUT_DIR / route
        page_dir.mkdir(parents=True, exist_ok=True)
        (page_dir / "index.html").write_text(post_page(post), encoding="utf-8")
        expected_files.update([json_output, page_dir / "index.html"])
        for alias in post["aliases"]:
            old = Path(alias)
            legacy_json = POSTS_OUTPUT_DIR / old.parent / f"{old.name}.json"
            legacy_json.parent.mkdir(parents=True, exist_ok=True)
            legacy_json.write_text(json.dumps(post, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            legacy_page = POSTS_OUTPUT_DIR / old / "index.html"
            legacy_page.parent.mkdir(parents=True, exist_ok=True)
            legacy_page.write_text(redirect_page(alias, post["route"]), encoding="utf-8")
            expected_files.update([legacy_json, legacy_page])
    posts = [{key: value for key, value in post.items() if key != "content"} for post in posts]
    posts.sort(key=lambda item: (item["date"], item["slug"]), reverse=True)
    INDEX_OUTPUT_FILE.write_text(json.dumps(posts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (SITE_ROOT / "feed.xml").write_text(build_feed(posts), encoding="utf-8")
    (SITE_ROOT / "sitemap.xml").write_text(build_sitemap(posts), encoding="utf-8")
    (SITE_ROOT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n", encoding="utf-8")
    if clean:
        for stale in sorted(POSTS_OUTPUT_DIR.rglob("*"), reverse=True):
            if stale.is_file() and stale not in expected_files:
                stale.unlink()
            elif stale.is_dir() and not any(stale.iterdir()):
                stale.rmdir()
    return len(posts)


def main() -> None:
    global PROJECT_ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, help="explicit Knowledge Base project metadata root")
    parser.add_argument("--source", type=Path, help="override the configured public/post source directory")
    parser.add_argument("--no-clean", action="store_true", help="keep generated post artifacts with no matching source")
    args = parser.parse_args()
    PROJECT_ROOT = args.project_root
    source = (args.source or load_source()).expanduser().resolve()
    count = sync(source, clean=not args.no_clean)
    print(f"Published {count} post(s) from {source} -> {SITE_ROOT}")


if __name__ == "__main__":
    main()
