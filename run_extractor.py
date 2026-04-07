#!/usr/bin/env python3
"""
run_extractor.py

Generic SiteSucker mirror extractor.

Workflow:
1. Prompt for the site-specific mirror folder
   Example:
   /Users/agdlc/Dev/PythonProjects/WebScraperTools/Webpages/StrongLifts
2. Read extract_config.yaml from that folder
3. Select matching HTML pages using include/exclude rules
4. Convert them to Markdown in the configured output folder
5. Optionally copy referenced local images
6. Optionally merge all generated markdown into one file

Dependencies:
    pip install pyyaml beautifulsoup4 markdownify

Recommended layout:
WebScraperTools/
  run_extractor.py
  Webpages/
    StrongLifts/
      extract_config.yaml
      stronglifts.com/
      corpus_md/
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from urllib.parse import unquote

try:
    import yaml
except ImportError as exc:
    raise SystemExit("Missing dependency: pyyaml\nInstall with: pip install pyyaml") from exc

try:
    from bs4 import BeautifulSoup
except ImportError as exc:
    raise SystemExit("Missing dependency: beautifulsoup4\nInstall with: pip install beautifulsoup4") from exc

try:
    from markdownify import markdownify as md
except ImportError as exc:
    raise SystemExit("Missing dependency: markdownify\nInstall with: pip install markdownify") from exc


# -----------------------------
# Data models
# -----------------------------

@dataclass
class OutputConfig:
    format: str
    folder: str
    copy_images: bool
    merge_to_single_file: bool


@dataclass
class PathRules:
    exact: list[str]
    prefixes: list[str]


@dataclass
class ExtractRules:
    remove_selectors: list[str]
    keep_tables: bool
    keep_images: bool
    html_fallback_for_complex_tables: bool


@dataclass
class SiteConfig:
    site_name: str
    site_root: str
    output: OutputConfig
    include: PathRules
    exclude: PathRules
    extract: ExtractRules


# -----------------------------
# Config loading
# -----------------------------

def load_config(config_path: Path) -> SiteConfig:
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))

    required = ["site_name", "site_root", "output", "include", "exclude", "extract"]
    missing = [key for key in required if key not in raw]
    if missing:
        raise ValueError(f"Config missing required keys: {', '.join(missing)}")

    output = raw["output"]
    include = raw["include"]
    exclude = raw["exclude"]
    extract = raw["extract"]

    if output.get("format") != "markdown":
        raise ValueError("Only output.format: markdown is supported in v1")

    return SiteConfig(
        site_name=raw["site_name"],
        site_root=raw["site_root"],
        output=OutputConfig(
            format=output["format"],
            folder=output["folder"],
            copy_images=bool(output["copy_images"]),
            merge_to_single_file=bool(output["merge_to_single_file"]),
        ),
        include=PathRules(
            exact=list(include.get("exact", []) or []),
            prefixes=list(include.get("prefixes", []) or []),
        ),
        exclude=PathRules(
            exact=list(exclude.get("exact", []) or []),
            prefixes=list(exclude.get("prefixes", []) or []),
        ),
        extract=ExtractRules(
            remove_selectors=list(extract.get("remove_selectors", []) or []),
            keep_tables=bool(extract["keep_tables"]),
            keep_images=bool(extract["keep_images"]),
            html_fallback_for_complex_tables=bool(extract["html_fallback_for_complex_tables"]),
        ),
    )


# -----------------------------
# Selection logic
# -----------------------------

def relpath_str(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def is_included(rel_path: str, rules: PathRules) -> bool:
    return rel_path in rules.exact or any(rel_path.startswith(prefix) for prefix in rules.prefixes)


def is_excluded(rel_path: str, rules: PathRules) -> bool:
    return rel_path in rules.exact or any(rel_path.startswith(prefix) for prefix in rules.prefixes)


def discover_selected_pages(site_folder: Path, config: SiteConfig) -> list[Path]:
    site_root_path = site_folder / config.site_root
    if not site_root_path.exists():
        raise FileNotFoundError(f"Configured site_root not found: {site_root_path}")

    html_files = sorted(site_root_path.rglob("*.html"))
    selected: list[Path] = []

    for html_file in html_files:
        rel = relpath_str(html_file, site_folder)
        if is_included(rel, config.include) and not is_excluded(rel, config.exclude):
            selected.append(html_file)

    return selected


# -----------------------------
# Output naming helpers
# -----------------------------

_invalid_name = re.compile(r"[^A-Za-z0-9._-]+")


def output_md_name(rel_path: str) -> str:
    clean = rel_path
    if clean.endswith("/index.html"):
        clean = clean[: -len("/index.html")]
    elif clean.endswith(".html"):
        clean = clean[: -len(".html")]

    clean = clean.strip("/")
    if not clean:
        return "home.md"

    clean = clean.replace("/", "__")
    clean = _invalid_name.sub("_", clean)
    clean = re.sub(r"_+", "_", clean).strip("_")
    return f"{clean}.md"


def derive_page_url(rel_path: str) -> str:
    if rel_path.endswith("/index.html"):
        return "https://" + rel_path[: -len("index.html")]
    if rel_path.endswith(".html"):
        return "https://" + rel_path
    return "https://" + rel_path


# -----------------------------
# HTML extraction helpers
# -----------------------------

def first_text(*candidates) -> str | None:
    for candidate in candidates:
        if candidate is None:
            continue
        text = candidate.get_text(" ", strip=True)
        if text:
            return text
    return None


def derive_title(soup: BeautifulSoup, fallback: str) -> str:
    h1 = soup.find("h1")
    title_tag = soup.find("title")
    title = first_text(h1, title_tag)
    return title or fallback


def is_complex_table(tag) -> bool:
    if tag.find("table"):
        return True
    if tag.find(attrs={"rowspan": True}) or tag.find(attrs={"colspan": True}):
        return True
    return False


def find_main_container(soup: BeautifulSoup):
    candidates = [
        "main",
        "article",
        '[role="main"]',
        ".entry-content",
        ".post-content",
        ".article-content",
        ".content",
        ".site-content",
        "#content",
        ".inside-article",
    ]
    for selector in candidates:
        found = soup.select_one(selector)
        if found is not None:
            return found
    return soup.body or soup


def copy_local_image(
    site_folder: Path,
    page_file: Path,
    src: str,
    assets_dir: Path,
) -> str | None:
    if not src:
        return None

    if src.startswith(("http://", "https://", "data:", "mailto:", "tel:", "#")):
        return None

    src_clean = src.split("?", 1)[0].split("#", 1)[0]
    if not src_clean:
        return None

    decoded = unquote(src_clean)

    candidates = []
    if decoded.startswith("/"):
        candidates.append(site_folder / decoded.lstrip("/"))
    candidates.append((page_file.parent / decoded).resolve())

    source = None
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            source = candidate
            break

    if source is None:
        return None

    rel_asset = source.relative_to(site_folder)
    target = assets_dir / rel_asset
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return target.relative_to(assets_dir.parent).as_posix()


def build_markdown_for_page(
    html_file: Path,
    site_folder: Path,
    output_dir: Path,
    config: SiteConfig,
) -> tuple[str, str]:
    rel_path = relpath_str(html_file, site_folder)
    page_url = derive_page_url(rel_path)
    raw_html = html_file.read_text(encoding="utf-8", errors="ignore")
    soup = BeautifulSoup(raw_html, "html.parser")

    for selector in config.extract.remove_selectors:
        for node in soup.select(selector):
            node.decompose()

    content_root = find_main_container(soup)
    title = derive_title(soup, fallback=html_file.parent.name or "Untitled")

    if not config.extract.keep_tables:
        for table in content_root.find_all("table"):
            table.decompose()

    table_placeholders: dict[str, str] = {}
    if config.extract.keep_tables and config.extract.html_fallback_for_complex_tables:
        index = 1
        for table in content_root.find_all("table"):
            if is_complex_table(table):
                placeholder = f"TABLE_PLACEHOLDER_{index}"
                table_placeholders[placeholder] = str(table)
                table.replace_with(placeholder)
                index += 1

    if not config.extract.keep_images:
        for img in content_root.find_all("img"):
            img.decompose()
    else:
        assets_dir = output_dir / "assets"
        for img in content_root.find_all("img"):
            src = img.get("src", "")
            copied_rel = None
            if config.output.copy_images:
                copied_rel = copy_local_image(site_folder, html_file, src, assets_dir)
            if copied_rel:
                img["src"] = copied_rel

    markdown_body = md(
        str(content_root),
        heading_style="ATX",
        bullets="*",
    )

    for placeholder, html in table_placeholders.items():
        markdown_body = markdown_body.replace(placeholder, html)

    markdown_body = re.sub(r"\n{3,}", "\n\n", markdown_body).strip()

    frontmatter = [
        "---",
        f'title: "{title.replace(chr(34), chr(39))}"',
        f'source_path: "{rel_path}"',
        f'source_url: "{page_url}"',
        f'site_name: "{config.site_name}"',
        "---",
        "",
    ]

    if not markdown_body.startswith("# "):
        frontmatter.append(f"# {title}")
        frontmatter.append("")

    full_markdown = "\n".join(frontmatter) + markdown_body + "\n"
    return output_md_name(rel_path), full_markdown


# -----------------------------
# Write outputs
# -----------------------------

def write_markdown_outputs(site_folder: Path, config: SiteConfig, selected_pages: Iterable[Path]) -> Path:
    output_dir = site_folder / config.output.folder
    output_dir.mkdir(parents=True, exist_ok=True)

    merged_parts: list[str] = []
    pages = list(selected_pages)

    print(f"\nSelected {len(pages)} page(s) for extraction.\n")

    for idx, html_file in enumerate(pages, start=1):
        rel = relpath_str(html_file, site_folder)
        filename, markdown = build_markdown_for_page(html_file, site_folder, output_dir, config)
        out_path = output_dir / filename
        out_path.write_text(markdown, encoding="utf-8")
        merged_parts.append(markdown)
        print(f"[{idx:>2}/{len(pages)}] {rel} -> {filename}")

    if config.output.merge_to_single_file and merged_parts:
        merged_path = output_dir / "unified.md"
        merged_path.write_text("\n\n".join(merged_parts), encoding="utf-8")
        print(f"\nWrote merged file: {merged_path}")

    return output_dir


# -----------------------------
# Main flow
# -----------------------------

def prompt_site_folder() -> Path:
    raw = input("Enter full path to site-specific mirror folder: ").strip()
    if not raw:
        raise SystemExit("No path entered.")
    site_folder = Path(raw).expanduser().resolve()
    if not site_folder.exists():
        raise SystemExit(f"Folder does not exist: {site_folder}")
    if not site_folder.is_dir():
        raise SystemExit(f"Not a directory: {site_folder}")
    return site_folder


def main() -> None:
    site_folder = prompt_site_folder()
    config_path = site_folder / "extract_config.yaml"

    if not config_path.exists():
        raise SystemExit(f"Config not found: {config_path}")

    config = load_config(config_path)
    selected_pages = discover_selected_pages(site_folder, config)

    if not selected_pages:
        raise SystemExit("No matching pages found from current include/exclude rules.")

    output_dir = write_markdown_outputs(site_folder, config, selected_pages)

    print("\nDone.")
    print(f"Config:  {config_path}")
    print(f"Output:  {output_dir}")


if __name__ == "__main__":
    main()
