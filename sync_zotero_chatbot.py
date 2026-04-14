#!/usr/bin/env python3
"""Sync Zotero collection content into a local Graphify/HyperGraphRAG corpus."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from PyPDF2 import PdfReader
from pyzotero import zotero

# 從專案根目錄的 .env 載入 ZOTERO_API_KEY 等
load_dotenv(Path(__file__).resolve().parent / ".env")


DEFAULT_USER_ID = "20225851"
DEFAULT_COLLECTION_PATH = "心輔中心Project/Chatbot"
DEFAULT_OUTPUT_DIR = Path("/home/cykuah/projects/HyperGraphRAG/paper-source")
FULLTEXT_MIN_CHARS = 500


@dataclass
class SyncPaths:
    root: Path
    pdfs: Path
    docs: Path
    manifest: Path
    missing: Path
    contexts: Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Sync Zotero papers into Graphify-ready Markdown and HyperGraphRAG contexts."
    )
    parser.add_argument(
        "--collection-path",
        default=DEFAULT_COLLECTION_PATH,
        help="Slash-delimited Zotero collection path to sync.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Destination directory for paper-source outputs.",
    )
    parser.add_argument(
        "--user-id",
        default=os.environ.get("ZOTERO_USER_ID", DEFAULT_USER_ID),
        help="Zotero user ID. Defaults to ZOTERO_USER_ID or 20225851.",
    )
    return parser.parse_args()


def ensure_api_key() -> str:
    api_key = os.environ.get("ZOTERO_API_KEY")
    if not api_key:
        raise SystemExit("Missing ZOTERO_API_KEY environment variable.")
    return api_key


def prepare_paths(root: Path) -> SyncPaths:
    pdfs = root / "pdfs"
    docs = root / "docs"
    pdfs.mkdir(parents=True, exist_ok=True)
    docs.mkdir(parents=True, exist_ok=True)
    return SyncPaths(
        root=root,
        pdfs=pdfs,
        docs=docs,
        manifest=root / "manifest.json",
        missing=root / "missing_content.json",
        contexts=root / "fulltext_contexts.json",
    )


def slugify(value: str, fallback: str) -> str:
    normalized = unicodedata.normalize("NFKD", value or "")
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii")
    ascii_value = ascii_value.lower()
    ascii_value = re.sub(r"[^a-z0-9]+", "-", ascii_value).strip("-")
    return ascii_value or fallback.lower()


def clean_text(value: str) -> str:
    text = value.replace("\x00", " ")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def yaml_quote(value: Any) -> str:
    if value is None:
        return '""'
    return json.dumps(str(value), ensure_ascii=False)


def zotero_client(user_id: str, api_key: str) -> zotero.Zotero:
    return zotero.Zotero(user_id, "user", api_key)


def resolve_collection_key(zot: zotero.Zotero, collection_path: str) -> str:
    segments = [segment.strip() for segment in collection_path.split("/") if segment.strip()]
    if not segments:
        raise ValueError("Collection path is empty.")

    collections = zot.all_collections()
    by_parent: dict[str | None, list[dict[str, Any]]] = {}
    for collection in collections:
        parent = collection["data"].get("parentCollection") or None
        by_parent.setdefault(parent, []).append(collection)

    parent_key: str | None = None
    for segment in segments:
        candidates = by_parent.get(parent_key, [])
        match = next((c for c in candidates if c["data"]["name"] == segment), None)
        if match is None:
            raise ValueError(f"Unable to resolve Zotero collection path: {collection_path}")
        parent_key = match["data"]["key"]

    if parent_key is None:
        raise ValueError(f"Unable to resolve Zotero collection path: {collection_path}")
    return parent_key


def creator_string(item_data: dict[str, Any]) -> str:
    creators = item_data.get("creators", [])
    names: list[str] = []
    for creator in creators:
        first = (creator.get("firstName") or "").strip()
        last = (creator.get("lastName") or "").strip()
        name = " ".join(part for part in [first, last] if part).strip()
        if not name:
            name = (creator.get("name") or "").strip()
        if name:
            names.append(name)
    return ", ".join(names)


def item_year(item_data: dict[str, Any]) -> str:
    date = (item_data.get("date") or "").strip()
    match = re.search(r"(19|20)\d{2}", date)
    return match.group(0) if match else ""


def item_source_url(item_data: dict[str, Any], item_key: str) -> str:
    url = (item_data.get("url") or "").strip()
    if url:
        return url
    doi = (item_data.get("DOI") or "").strip()
    if doi:
        return f"https://doi.org/{doi}"
    return f"zotero://select/library/items/{item_key}"


def select_pdf_attachment(children: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, list[str]]:
    candidates: list[dict[str, Any]] = []
    extra_keys: list[str] = []
    for child in children:
        data = child["data"]
        if data.get("itemType") != "attachment":
            continue
        filename = (data.get("filename") or "").lower()
        content_type = (data.get("contentType") or "").lower()
        if content_type == "application/pdf" or filename.endswith(".pdf"):
            candidates.append(child)
    if not candidates:
        return None, extra_keys
    primary = candidates[0]
    extra_keys = [child["data"]["key"] for child in candidates[1:]]
    return primary, extra_keys


def fetch_zotero_fulltext(zot: zotero.Zotero, attachment_key: str) -> str:
    try:
        payload = zot.fulltext_item(attachment_key)
    except Exception:
        return ""
    if not isinstance(payload, dict):
        return ""
    content = clean_text(payload.get("content", ""))
    return content if len(content) >= FULLTEXT_MIN_CHARS else ""


def dump_pdf(zot: zotero.Zotero, attachment_key: str, destination: Path) -> bool:
    try:
        zot.dump(attachment_key, filename=destination.name, path=destination.parent)
    except Exception:
        return False
    return destination.exists() and destination.stat().st_size > 0


def extract_pdf_text(pdf_path: Path) -> str:
    reader = PdfReader(str(pdf_path))
    pages: list[str] = []
    for page in reader.pages:
        page_text = page.extract_text() or ""
        cleaned = clean_text(page_text)
        if cleaned:
            pages.append(cleaned)
    text = "\n\n".join(pages)
    return text if len(text) >= FULLTEXT_MIN_CHARS else ""


def markdown_document(frontmatter: dict[str, Any], body: str) -> str:
    lines = ["---"]
    for key, value in frontmatter.items():
        lines.append(f"{key}: {yaml_quote(value)}")
    lines.extend(["---", "", body.strip(), ""])
    return "\n".join(lines)


def context_document(item_data: dict[str, Any], body: str) -> str:
    sections = [
        f"Title: {item_data.get('title', '').strip()}",
        f"Authors: {creator_string(item_data)}",
        f"Year: {item_year(item_data)}",
        f"DOI: {(item_data.get('DOI') or '').strip()}",
        "",
        body.strip(),
    ]
    return "\n".join(sections).strip()


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    args = parse_args()
    api_key = ensure_api_key()
    paths = prepare_paths(args.output_dir)
    zot = zotero_client(args.user_id, api_key)
    collection_key = resolve_collection_key(zot, args.collection_path)
    items = zot.everything(zot.collection_items_top(collection_key))

    captured_at = datetime.now(timezone.utc).isoformat()
    contributor = os.environ.get("USER", "unknown")
    manifest: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    contexts: list[str] = []

    for item in items:
        item_data = item["data"]
        item_key = item_data["key"]
        title = (item_data.get("title") or item_key).strip()
        slug = slugify(title, item_key)
        children = zot.everything(zot.children(item_key))
        attachment, extra_attachment_keys = select_pdf_attachment(children)
        if attachment is None:
            missing.append(
                {
                    "item_key": item_key,
                    "title": title,
                    "reason": "no_pdf_attachment",
                }
            )
            continue

        attachment_data = attachment["data"]
        attachment_key = attachment_data["key"]
        base_name = f"{item_key}__{attachment_key}__{slug}"
        pdf_path = paths.pdfs / f"{base_name}.pdf"
        doc_path = paths.docs / f"{base_name}.md"

        fulltext = fetch_zotero_fulltext(zot, attachment_key)
        text_source = "zotero_fulltext" if fulltext else ""

        if not dump_pdf(zot, attachment_key, pdf_path):
            missing.append(
                {
                    "item_key": item_key,
                    "attachment_key": attachment_key,
                    "title": title,
                    "reason": "pdf_download_failed",
                }
            )
            continue

        if not fulltext:
            fulltext = extract_pdf_text(pdf_path)
            text_source = "local_pdf_extract" if fulltext else ""

        if not fulltext:
            missing.append(
                {
                    "item_key": item_key,
                    "attachment_key": attachment_key,
                    "title": title,
                    "reason": "fulltext_unavailable",
                    "pdf_path": str(pdf_path),
                }
            )
            continue

        source_url = item_source_url(item_data, item_key)
        author = creator_string(item_data)
        year = item_year(item_data)
        doi = (item_data.get("DOI") or "").strip()
        frontmatter = {
            "title": title,
            "source_url": source_url,
            "captured_at": captured_at,
            "author": author,
            "contributor": contributor,
            "zotero_item_key": item_key,
            "zotero_attachment_key": attachment_key,
            "doi": doi,
            "year": year,
            "pdf_path": str(pdf_path),
            "text_source": text_source,
        }
        doc_path.write_text(
            markdown_document(frontmatter, fulltext),
            encoding="utf-8",
        )

        manifest.append(
            {
                "item_key": item_key,
                "attachment_key": attachment_key,
                "title": title,
                "authors": author,
                "year": year,
                "doi": doi,
                "source_url": source_url,
                "zotero_collection_path": args.collection_path,
                "pdf_path": str(pdf_path),
                "doc_path": str(doc_path),
                "text_source": text_source,
                "content_char_count": len(fulltext),
                "extra_attachment_keys": extra_attachment_keys,
            }
        )
        contexts.append(context_document(item_data, fulltext))

    manifest.sort(key=lambda entry: entry["title"].lower())
    missing.sort(key=lambda entry: entry["title"].lower())
    write_json(paths.manifest, manifest)
    write_json(paths.missing, missing)
    write_json(paths.contexts, contexts)

    print(
        f"Synced {len(manifest)} paper(s) from '{args.collection_path}' "
        f"to {paths.root} ({len(missing)} skipped)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
