#!/usr/bin/env python3
"""Portable course tools. Python 3.9+, standard library only; no model API keys."""
import argparse
import csv
import functools
import hashlib
import html
import io
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unicodedata

SKILL = Path(__file__).resolve().parents[1]
VERSION = 1


def _unique_fields(pairs):
    # Reject duplicates before dict construction discards earlier values.
    # Field names in progress records can contain the learner's own text.
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError("JSON 对象含有重复字段，请核对原文件。")
        fields[key] = value
    return fields


def read_json(path):
    raw = Path(path).read_text(encoding="utf-8-sig")
    try:
        return json.loads(raw, object_pairs_hook=_unique_fields)
    except RecursionError as exc:
        raise ValueError("JSON 嵌套层级过多，请检查文件结构。") from exc


def write_json(path, data):
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def write_text(path, content):
    """Atomically replace a complete UTF-8 document without translating line endings."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(content)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def normalize(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).replace("’", "'")).strip().lower()


def term_key(term):
    return normalize(term).strip(" .!?;:")


_TIMESTAMP = r"(?:(?:[0-9]{1,6}):)?[0-5][0-9]:[0-5][0-9](?:[.,][0-9]{1,3})?"
_CUE = re.compile(rf"^({_TIMESTAMP})\s*-->\s*({_TIMESTAMP})(?:\s+.*)?$")


def _milliseconds(value):
    clock, _, fraction = value.replace(",", ".").partition(".")
    parts = [int(n) for n in clock.split(":")]
    hours, minutes, seconds = ([0] + parts)[-3:]
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + int(fraction.ljust(3, "0"))


def parse_subtitles(text):
    """Preserve physical line numbers when diagnosing SRT and WebVTT input."""
    lines = text.lstrip("\ufeff").splitlines()
    rows = []
    timed = any("-->" in s and re.match(r"^\s*\d+:", s) for s in lines)
    timed = timed or bool(lines and lines[0].strip().startswith("WEBVTT"))
    last_start = -1
    pos = 0

    def append(body, timestamp):
        for line in body:
            clean = html.unescape(re.sub(r"<[^>]*>", "", line)).strip()
            if clean:
                rows.append({"id": len(rows) + 1, "text": clean, "timestamp": timestamp})

    if not timed:
        append(lines, None)
    while timed and pos < len(lines):
        if not lines[pos].strip():
            pos += 1
            continue
        start = pos
        while pos < len(lines) and lines[pos].strip():
            pos += 1
        if re.match(r"^(?:NOTE|STYLE|REGION)(?:\s|$)", lines[start]):
            continue
        cues = [i for i in range(start, pos) if "-->" in lines[i]]
        if not cues:
            if lines[start].strip().startswith("WEBVTT"):
                continue
            raise ValueError(f"第 {start+1} 行的字幕缺少时间码，请检查分段。")
        if cues[0] > start + 1 and not lines[start].startswith("WEBVTT"):
            raise ValueError(f"第 {start+1} 行有无法匹配时间码的字幕。")
        for index, line_no in enumerate(cues):
            raw = lines[line_no].strip()
            match = _CUE.fullmatch(raw)
            if not match:
                raise ValueError(f"第 {line_no+1} 行时间码格式错误。")
            begin, end = map(_milliseconds, match.groups())
            if end <= begin:
                raise ValueError(f"第 {line_no+1} 行的结束时间必须晚于开始时间。")
            if begin < last_start:
                raise ValueError(f"第 {line_no+1} 行的开始时间早于上一段。")
            last_start = begin
            limit = cues[index + 1] if index + 1 < len(cues) else pos
            # A missing separator may put the next SRT index inside this block.
            if limit < pos and limit > line_no + 2 and lines[limit-1].strip().isdigit():
                limit -= 1
            old_count = len(rows)
            append(lines[line_no+1:limit], raw)
            if len(rows) == old_count:
                raise ValueError(f"第 {line_no+1} 行时间码后缺少字幕正文。")
    if not rows:
        raise ValueError("没有找到字幕对话。请提供 UTF-8 SRT、VTT 或逐行 TXT。")
    return rows


def check_private_output(path, library=None):
    """Keep raw evidence and review handoffs outside initialized lesson sites."""
    try:
        parent = Path(path).parent.resolve()
        current = Path(library).resolve() if library is not None else None
    except (OSError, RuntimeError) as exc:
        raise ValueError("无法确认输出目录，请检查目录链接。") from exc
    for folder in (parent, *parent.parents):
        if folder == current or all((folder / name).is_file() for name in
                                    ("catalog.json", "index.html", "app.js", "progress.js")):
            raise ValueError("证据或复习包不能写入课程库，请另选网站目录外的文件。")


def prepare(input_path, output, source):
    p = Path(input_path)
    destination = Path(output)
    check_private_output(destination)
    if destination.is_symlink() or (destination.exists() and destination.samefile(p)):
        raise ValueError("证据输出不能与输入指向同一文件，也不能替换符号链接。请另选输出文件。")
    if p.stat().st_size > 10_000_000:
        raise ValueError("字幕文件超过 10 MB，请先按集拆分。")
    raw = p.read_text(encoding="utf-8-sig")
    result = {"schemaVersion": VERSION, "source": source,
              "sha256": hashlib.sha256(raw.encode()).hexdigest(), "lines": parse_subtitles(raw)}
    write_json(output, result)
    return {"lines": len(result["lines"]), "output": str(output)}


def string(obj, name, limit=2000):
    value = obj.get(name)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError("字段缺失、为空或过长：" + name)
    return value.strip()


def validate(course, evidence):
    if not isinstance(course, dict) or course.get("schemaVersion") != VERSION:
        raise ValueError("课程 schemaVersion 必须是 1。")
    slug = string(course, "seriesId", 80)
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError("seriesId 仅接受小写字母、数字和连字符。")
    for name in ("season", "episode"):
        if type(course.get(name)) is not int or not 1 <= course[name] <= 999:
            raise ValueError(name + " 必须是 1–999 的整数。")
    for name in ("series", "title", "language", "source"):
        string(course, name)
    if not isinstance(evidence, dict) or not isinstance(evidence.get("lines"), list):
        raise ValueError("字幕证据缺少行列表。")
    if course["source"] != evidence.get("source"):
        raise ValueError("课程来源必须与 prepare 的来源一致。")
    words = course.get("words")
    if not isinstance(words, list) or not 1 <= len(words) <= 100:
        raise ValueError("每集需要 1–100 个词条；不为凑数虚构词汇。")
    lines = {}
    for i, entry in enumerate(evidence["lines"], 1):
        if not isinstance(entry, dict) or type(entry.get("id")) is not int or entry["id"] < 1:
            raise ValueError(f"第 {i} 行证据编号无效。")
        if entry["id"] in lines:
            raise ValueError(f"第 {i} 行证据编号重复。")
        if not isinstance(entry.get("text"), str) or not entry["text"].strip():
            raise ValueError(f"第 {i} 行证据没有正文。")
        lines[entry["id"]] = entry["text"]
    keys = set()
    for word in words:
        if not isinstance(word, dict):
            raise ValueError("词条必须是对象。")
        for name in ("term", "meaning", "ipa", "sentence", "translation", "tip", "sourceForm"):
            string(word, name)
        key = term_key(word["term"])
        if not key or len(key) + len(slug) + 12 > 600:
            raise ValueError("表达无法生成有效的进度编号，请检查内容和长度。")
        if key in keys:
            raise ValueError("本集存在重复词条：" + word["term"])
        keys.add(key)
        line = word.get("sourceLine")
        if type(line) is not int or line not in lines:
            raise ValueError("无效 sourceLine：" + word["term"])
        source_form = normalize(word["sourceForm"])
        source_text = normalize(lines[line])
        if not re.search(r"(?<!\w)" + re.escape(source_form) + r"(?!\w)", source_text):
            raise ValueError("来源行中找不到 sourceForm：" + word["term"])
        if len(source_form.split()) > 12:
            raise ValueError("sourceForm 应是短表达，不能存整段对话。")
        if normalize(word["sentence"]) == source_text:
            raise ValueError("sentence 应为原创练习句，不能复制来源整句。")
    return {"valid": True, "words": len(words), "note": "出现位置已核验；语境词义和 IPA 仍须 Agent 审校。"}


def public_course(course):
    result = {k: course[k] for k in ("schemaVersion", "seriesId", "series", "season", "episode", "title", "language", "source")}
    result["seriesId"] = course["seriesId"].strip()
    result["id"] = f'{result["seriesId"]}-s{course["season"]:02d}e{course["episode"]:02d}'
    result["words"] = []
    for w in course["words"]:
        row = {k: w[k] for k in ("term", "meaning", "ipa", "sentence", "translation", "tip")}
        row["key"] = term_key(w["term"])
        result["words"].append(row)
    return result


def annotate(courses):
    seen = {}
    for course in sorted(courses, key=lambda c: (c["seriesId"], c["season"], c["episode"])):
        for w in course["words"]:
            key = (course["seriesId"], w["key"])
            first = seen.setdefault(key, course["id"])
            w["firstEpisode"] = first
            w["review"] = first != course["id"]
    return courses


def replacement_summary(previous, item, courses, prior_reviews):
    """Compare the validated catalog projections without printing lesson text."""
    old = {w["key"]: w for w in previous["words"]} if previous else {}
    new = {w["key"]: w for w in item["words"]}
    shared = old.keys() & new.keys()
    updated = sum(old[k] != new[k] for k in shared)
    changed_reviews = sum(
        prior_reviews[(c["id"], w["key"])] != (w["review"], w["firstEpisode"])
        for c in courses if c["id"] != item["id"] for w in c["words"]
    )
    return {
        "dryRun": True, "course": item["id"], "action": "replace" if previous else "add",
        "added": len(new.keys() - shared), "removed": len(old.keys() - shared),
        "updated": updated, "unchanged": len(shared) - updated,
        "reordered": [k for k in old if k in shared] != [k for k in new if k in shared],
        "metadataChanged": bool(previous and any(
            previous.get(k) != v for k, v in item.items() if k != "words")),
        "otherReviewChanges": changed_reviews,
    }


def add_course(course, evidence, library, replace=False, *, dry_run=False):
    validate(course, evidence)
    root = Path(library)
    if not (root / "index.html").exists():
        raise ValueError("请先 init 建立独立课程库。")
    target = root / "catalog.json"
    catalog = read_json(target)
    courses = catalog["courses"]
    item = public_course(course)
    positions = [i for i, c in enumerate(courses) if c["id"] == item["id"]]
    # Existing progress keys include the stored course ID. Never silently rename it.
    for c in courses:
        if (c["id"] != item["id"] and c["season"] == item["season"]
                and c["episode"] == item["episode"] and c["seriesId"].strip() == item["seriesId"]):
            raise ValueError("同一剧集的旧编号与当前编号不一致。请先核对课程和学习进度，未写入。")
    if len(positions) > 1:
        raise ValueError("课程库中有多份同编号课程，请先核对，未写入。")
    if positions and not (replace or dry_run):
        raise ValueError("课程已经存在。用 --dry-run 预览，确认后再用 --replace。")
    if dry_run:
        prior_reviews = {
            (c["id"], w["key"]): (w.get("review"), w.get("firstEpisode"))
            for c in courses if c["id"] != item["id"] for w in c["words"]
        }
    previous = None
    if positions:
        previous = courses[positions[0]]
        courses[positions[0]] = item
    else:
        courses.append(item)
    annotate(courses)
    if dry_run:
        return replacement_summary(previous, item, courses, prior_reviews)
    write_json(target, catalog)
    return {"course": item["id"], "words": len(item["words"]), "library": str(root)}


def init_library(library, demo=False):
    root = Path(library)
    if root.exists() and any(root.iterdir()):
        raise ValueError("目标目录非空；请选择新目录，避免影响已有网站。")
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SKILL / "assets" / "web", root, dirs_exist_ok=True)
    write_json(root / "catalog.json", {"schemaVersion": VERSION, "courses": []})
    if demo:
        sample = SKILL / "assets" / "demo"
        evidence = {"source": "Original demo by Series English Agent contributors",
                    "lines": parse_subtitles((sample / "dialogue.srt").read_text(encoding="utf-8"))}
        for path in sorted(sample.glob("lesson-*.json")):
            add_course(read_json(path), evidence, root)
    return {"library": str(root.resolve()), "demo": demo}


def write_export_pair(dest, course_id, cards, notes):
    """Stage both outputs and roll back the cards if publishing the notes fails."""
    dest.mkdir(parents=True, exist_ok=True)
    csv_path = dest / (course_id + ".csv")
    md_path = dest / (course_id + ".md")
    for target in (csv_path, md_path):
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise ValueError("导出目标须为普通文件，请更换输出目录。")

    staging = Path(tempfile.mkdtemp(dir=dest, prefix=".export-"))
    backup = staging / "previous.csv"
    keep_backup = False
    try:
        for target, content in ((csv_path, cards), (md_path, notes)):
            with (staging / target.name).open("w", encoding="utf-8", newline="") as stream:
                stream.write(content)
            (staging / target.name).chmod(0o600)
        had_cards = csv_path.exists()
        if had_cards:
            shutil.copy2(csv_path, backup)
        os.replace(staging / csv_path.name, csv_path)
        try:
            os.replace(staging / md_path.name, md_path)
        except OSError as failure:
            try:
                if had_cards:
                    os.replace(backup, csv_path)
                else:
                    csv_path.unlink()
            except OSError as rollback:
                keep_backup = True
                raise OSError("笔记写入失败且卡片未能回滚。请检查输出目录中的 " + staging.name) from rollback
            raise OSError("笔记写入失败，已撤回本次卡片导出。") from failure
    finally:
        if not keep_backup:
            shutil.rmtree(staging)


def export_course(library, course_id, output, *, anki_by_episode=False):
    courses = read_json(Path(library) / "catalog.json")["courses"]
    matches = [c for c in courses if c["id"] == course_id]
    if not matches:
        raise ValueError("课程不存在。")
    if len(matches) != 1:
        raise ValueError("同编号课程不止一份，请核对后再导出。")
    course = matches[0]
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", course_id):
        raise ValueError("课程编号格式无效。")
    if not isinstance(course.get("words"), list) or not course["words"]:
        raise ValueError("课程中没有可导出的词条。")
    # Render both documents before touching an earlier export. In particular,
    # quote a leading hash so a card cannot be interpreted as an Anki comment.
    cards = io.StringIO(newline="")
    cards.write("#separator:Comma\n#html:false\n#notetype:Basic\n#columns:Front,Back\n")
    writer = csv.writer(cards, quoting=csv.QUOTE_ALL)
    notes = ["# " + course["series"] + " · " + course["title"], "", "来源标识：" + course["source"], "", "例句均为原创练习句。", ""]
    for index, w in enumerate(course["words"], 1):
        if not isinstance(w, dict):
            raise ValueError(f"第 {index} 个词条格式无效。")
        for field in ("sentence", "translation", "term", "meaning", "ipa", "tip"):
            try:
                string(w, field)
            except ValueError as exc:
                raise ValueError(f"第 {index} 个词条的 {field} 字段无效。") from exc
        front = w["sentence"]
        if anki_by_episode:
            # Keep Anki's own GUIDs intact. Its normal duplicate check uses the first field.
            front += f'\n[{course_id} / {term_key(w["term"])}]'
        writer.writerow([front, f'{w["translation"]}（{w["term"]}：{w["meaning"]} /{w["ipa"]}/）'])
        notes.extend(["## " + w["term"], f'/{w["ipa"]}/ · {w["meaning"]}', "", w["sentence"], w["translation"], "", w["tip"], ""])
    dest = Path(output)
    write_export_pair(dest, course_id, cards.getvalue(), "\n".join(notes))
    return {"output": str(dest)}


def read_progress(progress_path):
    if Path(progress_path).stat().st_size > 10000000:
        raise ValueError("进度文件超过 10 MB。")
    data = read_json(progress_path)
    if not isinstance(data, dict) or type(data.get("schemaVersion")) is not int or data.get("schemaVersion") != VERSION:
        raise ValueError("学习记录版本无效。")
    records = data.get("records")
    if not isinstance(records, dict) or len(records) > 50000:
        raise ValueError("学习记录列表无效。")
    for i, (key, entry) in enumerate(records.items(), 1):
        course, _, term = key.partition("::")
        if (not course.strip() or not term.strip() or len(key)>600 or not isinstance(entry, dict)
                or entry.get("status") not in ("known", "review")):
            raise ValueError(f"第 {i} 条学习记录无效。")
        for field in ("due", "updatedAt"):
            if field == "updatedAt" and field not in entry:
                continue  # Older review-only exports did not store the last edit time.
            if type(entry.get(field)) is not int or not 0 <= entry[field] <= 8640000000000000:
                raise ValueError(f"第 {i} 条记录的 {field} 无效。")
        if type(entry.get("streak",0)) is not int or not 0 <= entry.get("streak",0) <= 100:
            raise ValueError(f"第 {i} 条记录的 streak 无效。")
    return records


def review_courses(library):
    """Validate progress identities before counting or selecting any entries."""
    catalog = read_json(Path(library) / "catalog.json")
    if not isinstance(catalog, dict) or not isinstance(catalog.get("courses"), list):
        raise ValueError("课程库结构无效。")
    courses = catalog["courses"]
    by_id = set()
    series = {}
    for index, course in enumerate(courses, 1):
        if (not isinstance(course, dict) or not isinstance(course.get("id"), str)
                or not course["id"].strip() or "::" in course["id"]
                or not isinstance(course.get("seriesId"), str) or not course["seriesId"].strip()
                or any(type(course.get(field)) is not int or not 1 <= course[field] <= 999
                       for field in ("season", "episode"))
                or not isinstance(course.get("words"), list) or not course["words"]):
            raise ValueError(f"课程库第 {index} 集的编号、季集或词条列表无效。")
        if course["id"] in by_id:
            raise ValueError(f"课程库第 {index} 集的课程编号重复，无法区分进度。")
        by_id.add(course["id"])
        series.setdefault(course["seriesId"], len(series))
        seen = set()
        for pos, word in enumerate(course["words"], 1):
            key = word.get("key") if isinstance(word, dict) else None
            if not isinstance(key, str) or not key.strip() or len(course["id"]) + 2 + len(key) > 600:
                raise ValueError(f"第 {index} 集第 {pos} 条的进度编号无效。")
            if key in seen:
                raise ValueError(f"第 {index} 集第 {pos} 条的进度编号重复。")
            seen.add(key)
    return sorted(courses, key=lambda c: (series[c["seriesId"]], c["season"], c["episode"]))


def progress_summary(library, progress_path):
    """Count known/due words without exposing any text from the lessons."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).timestamp() * 1000
    records = read_progress(progress_path)
    courses = review_courses(library)
    total = known = due = tracked = 0
    for course in courses:
        for word in course["words"]:
            total += 1
            state = records.get(course["id"]+"::"+word["key"])
            if state is None:
                continue
            tracked += 1
            known += int(state["status"] == "known")
            due += int(state["status"] == "review" or state["due"] <= now)
    return {"courses":len(courses), "entries":total, "known":known, "due":due,
            "unmarked":total-tracked, "outsideLibrary":len(records)-tracked}


def review(library, progress_path, *, course_id=None, limit=None):
    records = read_progress(progress_path)
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).timestamp() * 1000
    queue = []
    courses = review_courses(library)
    if course_id is not None:
        courses = [c for c in courses if c["id"] == course_id]
        if not courses:
            raise ValueError("复习课程不存在。")
    if limit is not None and (type(limit) is not int or limit < 1):
        raise ValueError("复习数量必须为正整数。")
    for c in courses:
        for w in c["words"]:
            state = records.get(c["id"] + "::" + w["key"])
            if state is None or (state["status"] != "review" and state["due"] > now):
                continue
            item = {"course": c["id"], "term": w["term"], "meaning": w["meaning"],
                    "sentence": w["sentence"], "status": state["status"]}
            # Keep the matched due time. A display spelling is not a record ID.
            queue.append((state["status"] != "review", state["due"], item))
    if limit is not None:
        queue.sort(key=lambda entry: entry[:2])
        queue = queue[:limit]
    result = [item for _, _, item in queue]
    return {"dueCount": len(result), "words": result}


def export_review(result, target, library):
    """Write the handoff outside the served library, without replacing another file."""
    path = Path(target)
    if path.suffix.lower() != ".json":
        raise ValueError("请在课程库外选择新的 .json 文件。")
    check_private_output(path, library)
    path.parent.mkdir(parents=True,exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd,"w",encoding="utf8") as out:
            json.dump(result,out,ensure_ascii=False,indent=2)
        os.link(temporary,path)
    finally:
        os.unlink(temporary)
    return {"dueCount":result["dueCount"], "saved":True}


class LocalHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        super().end_headers()


def main():
    # Pipes on Windows may default to a legacy code page. JSON and Chinese
    # diagnostics have the same UTF-8 contract as the files on every platform.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init"); p.add_argument("--library", required=True); p.add_argument("--demo", action="store_true")
    p = sub.add_parser("prepare"); p.add_argument("input"); p.add_argument("--output", required=True); p.add_argument("--source", required=True)
    for name in ("validate", "add"):
        p = sub.add_parser(name); p.add_argument("course"); p.add_argument("--evidence", required=True)
        if name == "add":
            p.add_argument("--library", required=True); p.add_argument("--replace", action="store_true")
            p.add_argument("--dry-run", action="store_true", help="预览课程及跨集复习的变化，不写入课程库")
    p = sub.add_parser("serve"); p.add_argument("--library", required=True); p.add_argument("--port", type=int, default=8765)
    p = sub.add_parser("export"); p.add_argument("course_id"); p.add_argument("--library", required=True); p.add_argument("--output", required=True)
    p.add_argument("--anki-by-episode", action="store_true",
                   help="在卡片正面附上课程编号和词条，避免跨集相同例句合并")
    p = sub.add_parser("review"); p.add_argument("progress"); p.add_argument("--library", required=True)
    p.add_argument("--output", help="将复习包写到课程库外的新文件")
    p.add_argument("--course", help="只复习指定课程编号")
    p.add_argument("--limit", type=int, help="限制练习数量，优先手动标记的待复习词")
    p = sub.add_parser("summary", help="仅统计进度，不输出词条原文")
    p.add_argument("progress")
    p.add_argument("--library", required=True)
    args = parser.parse_args()
    try:
        if args.command == "init": result = init_library(args.library, args.demo)
        elif args.command == "prepare": result = prepare(args.input, args.output, args.source)
        elif args.command == "validate": result = validate(read_json(args.course), read_json(args.evidence))
        elif args.command == "add":
            result = add_course(read_json(args.course), read_json(args.evidence), args.library,
                                args.replace, dry_run=args.dry_run)
        elif args.command == "export": result = export_course(
            args.library, args.course_id, args.output, anki_by_episode=args.anki_by_episode)
        elif args.command == "summary": result = progress_summary(args.library, args.progress)
        elif args.command == "review":
            result = review(args.library, args.progress, course_id=args.course, limit=args.limit)
            if args.output:
                result = export_review(result, args.output, args.library)
        else:
            root = Path(args.library).resolve()
            if not (root / "catalog.json").exists(): raise ValueError("课程库不存在，请先 init。")
            handler = functools.partial(LocalHandler, directory=str(root))
            with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
                print(f"学习网站：http://127.0.0.1:{args.port}/（Ctrl+C 停止）", flush=True)
                server.serve_forever()
            return
        print(json.dumps(result, ensure_ascii=False))
    except (ValueError, KeyError, TypeError, OSError) as e:
        print("错误：" + str(e), file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
