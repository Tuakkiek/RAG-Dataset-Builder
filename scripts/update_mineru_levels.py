"""Preview MinerU heading corrections. Use --apply to back up and replace files."""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile


ROOT = Path(__file__).resolve().parents[1]
CHAPTER = re.compile(
    r"^(?:chương|chöông|chapter)\s*[-:–—]?\s*(\d{1,3}(?:\.\d{1,2})*|[IVXL]+)"
    r"(?=$|\.(?!\d)|[\s:–—-])", re.I
)
# Limit component lengths to avoid years and course codes such as 6.825.
NUMBERED = re.compile(
    r"^((?:\d{1,3}|[A-Z]|[IVXL]+)(?:\.\d{1,2})+)"
    r"(?:\.(?!\d)\s*|[):]\s*|\s+)(?=\S)"
)
JOINED = re.compile(r"^(\d{1,3}(?:\.\d{1,2}){2,})(?=[^\W\d_])")
SINGLE = re.compile(r"^(\d{1,3})[.:]?\s+[^\W\d_]")
PAGE_CHAPTER = re.compile(r"^(\d{1,3})\.\s+[^\W\d_]")


def section_number(title):
    # Normalize OCR spacing only for recognition, never edit the title itself.
    title = re.sub(r"(?<=\d)\s+\.(?=\d)", ".", title.strip())
    # OCR can join the last digit directly to a word, e.g. 1.2.2.4Phép.
    match = NUMBERED.match(title) or JOINED.match(title)
    return match[1] if match else None


def heading_level(block, following):
    title = block.get("content")
    if not isinstance(title, str) or not title.strip():
        return None
    title = title.strip()
    chapter = CHAPTER.match(title)
    if chapter:
        return chapter[1].count(".") + 1

    number = section_number(title)
    if number:
        return number.count(".") + 1
    if block["type"] == "doc_title":
        return 1

    # A single number may be a list item. Require a matching subsection.
    single = SINGLE.match(title)
    if single and isinstance(following, str):
        child = section_number(following)
        if child and child.startswith(single[1] + "."):
            return 1
    return None


def update_levels(document):
    headings = []
    page_numbers = {}
    for page in document["pages"]:
        for position, block in enumerate(page["blocks"]):
            if block["type"] not in {"paragraph_title", "doc_title"}:
                continue
            title = block.get("content")
            if position == 0 and isinstance(title, str):
                match = PAGE_CHAPTER.match(title.strip())
                if match:
                    page_numbers[len(headings)] = int(match[1])
            headings.append(block)

    # Some books number chapters without subsections. Require at least five
    # consecutive page-opening titles from 1, ignoring lists within a page.
    numbers = list(page_numbers.values())
    sequential = len(numbers) >= 5 and numbers == list(range(1, len(numbers) + 1))
    changes = Counter()
    for i, block in enumerate(headings):
        following = headings[i + 1].get("content") if i + 1 < len(headings) else None
        level = 1 if sequential and i in page_numbers else heading_level(block, following)
        if level is not None and block.get("level") != level:
            changes[block.get("level"), level] += 1
            block["level"] = level
    return changes


def replace_file(path, original, document, backup):
    backup.parent.mkdir(parents=True, exist_ok=True)
    with backup.open("xb") as stream:
        stream.write(original)

    output = json.dumps(document, ensure_ascii=False, indent=2).encode("utf-8")
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
    try:
        temp.write_bytes(output)
        if path.read_bytes() != original:
            raise OSError("File nguồn đã thay đổi trong lúc xử lý")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT / "data" / "mineru")
    parser.add_argument("--apply", action="store_true", help="Ghi đè và sao lưu vào tmp/")
    args = parser.parse_args()
    files = sorted(args.root.rglob("structured_content.json"))
    if not files:
        parser.error(f"Không tìm thấy structured_content.json trong {args.root}")

    backup = ROOT / "tmp" / "mineru_levels" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    totals = Counter()
    changed = errors = 0
    for path in files:
        try:
            original = path.read_bytes()
            document = json.loads(original)
            changes = update_levels(document)
            if not changes:
                continue
            if args.apply:
                replace_file(path, original, document, backup / path.relative_to(args.root))
            totals.update(changes)
            changed += 1
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            print(f"{path}: {exc}", file=sys.stderr)
            errors += 1

    mode = "Đã cập nhật" if args.apply else "Chạy thử"
    print(f"{mode} — {changed}/{len(files)} file, {sum(totals.values())} tiêu đề, {errors} lỗi")
    for (old, new), count in totals.most_common():
        print(f"  Level {old} -> {new}: {count}")
    if args.apply and changed:
        print(f"Bản sao gốc: {backup}")
    return int(errors > 0)


if __name__ == "__main__":
    sys.exit(main())
