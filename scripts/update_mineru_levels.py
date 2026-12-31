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
CHAPTER = re.compile(r"^(?:chương|chapter)\s+(\d{1,3}(?:\.\d{1,2})*)(?=$|\.(?!\d)|[\s:–—-])", re.I)
# Avoid course identifiers such as 6.825 and years such as 2025.
NUMBERED = re.compile(r"^(\d{1,3}(?:\.\d{1,2})*)[.:]?\s+[^\W\d_]")


def heading_level(block, following):
    title = block.get("content")
    if not isinstance(title, str) or not title.strip():
        return None
    title = title.strip()
    chapter = CHAPTER.match(title)
    if chapter:
        return chapter[1].count(".") + 1

    number = NUMBERED.match(title)
    if number and "." in number[1]:
        return number[1].count(".") + 1
    if block["type"] == "doc_title":
        return 1

    # A single number may be a list item. Require a matching subsection.
    if number and isinstance(following, str):
        child = NUMBERED.match(following.strip())
        if child and child[1].startswith(number[1] + "."):
            return 1
    return None


def update_levels(document):
    headings = [
        block
        for page in document["pages"]
        for block in page["blocks"]
        if block["type"] in {"paragraph_title", "doc_title"}
    ]
    changes = Counter()
    for i, block in enumerate(headings):
        following = headings[i + 1].get("content") if i + 1 < len(headings) else None
        level = heading_level(block, following)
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
