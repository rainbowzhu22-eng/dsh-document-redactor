"""Local export-choice snapshots. Read without re-detecting or reopening originals."""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import uuid

_LOCK = threading.RLock()
_SID = re.compile(r"[0-9a-f]{12}")
PRIVATE_CLEARED = ".review-private-cleared"


def session(root, sid):
    base = Path(root).resolve()
    if not isinstance(sid, str) or not _SID.fullmatch(sid):
        raise ValueError("记录编号无效")
    target = (base / sid).resolve()
    if target.parent != base or (base / sid).is_symlink() or not target.is_dir():
        raise ValueError("记录不存在或已删除")
    return target


def load(root, sid):
    base = session(root, sid)
    path = base / "private" / "review-history.json"
    if not path.exists():
        return {"schema": 1, "exports": [], "cleared": (base / PRIVATE_CLEARED).exists()}
    if path.resolve().parent != (base / "private").resolve() or (base / "private").is_symlink():
        raise ValueError("选项记录路径无效")
    data = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("schema") != 1 or
            not isinstance(data.get("exports"), list) or
            not all(isinstance(x, dict) for x in data["exports"])):
        raise ValueError("选项记录格式无法读取")
    return data


def append(root, sid, snapshot, output):
    """Append only a completed export, preserving earlier choices atomically."""
    with _LOCK:
        base = session(root, sid)
        data = load(root, sid)
        output = Path(output)
        if output.resolve().parent != (base / "out").resolve():
            raise ValueError("导出记录路径无效")
        digest = snapshot.get("output_sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            digest = hashlib.sha256(output.read_bytes()).hexdigest()
        entry = dict(snapshot, id=uuid.uuid4().hex,
                     when=datetime.now().astimezone().isoformat(timespec="seconds"),
                     output_name=output.name,
                     output_sha256=digest)
        data["exports"].append(entry)
        data.pop("cleared", None)
        private = base / "private"
        private.mkdir(mode=0o700, exist_ok=True)
        if private.is_symlink():
            raise ValueError("选项记录路径无效")
        temp = private / (".review-history-" + uuid.uuid4().hex + ".tmp")
        try:
            fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as dest:
                json.dump(data, dest, ensure_ascii=False, indent=2)
                dest.write("\n")
            # A failure must happen before committing the new history, so callers
            # can safely discard their new output without leaving a dangling entry.
            (base / PRIVATE_CLEARED).unlink(missing_ok=True)
            os.replace(temp, private / "review-history.json")
        finally:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
        return entry


def document(info, request, result):
    enabled = set(request.get("enabled_types", [x["type"] for x in info["report"]["items"]]))
    selected = request.get("items")
    keys = None if selected is None else {
        (row["type"], *row["offset"]) for row in selected}
    actual = set()
    if result.get("mapping"):
        mapping = json.loads(Path(result["mapping"]).read_text(encoding="utf-8"))
        actual = {(x["type"], x.get("start"), x.get("end")) for x in mapping.get("items", [])}
    choices, types = [], {}
    for item in info["report"]["items"]:
        type_id = item["type"]
        types[type_id] = {"id": type_id, "label": item["label"], "enabled": type_id in enabled}
        for occurrence in item["occurrences"]:
            key = (type_id, *occurrence["offset"])
            chosen = type_id in enabled if keys is None else key in keys
            kind = str((occurrence.get("target") or {}).get("kind") or "")
            mode = request.get("comment_mode", "redact_preserve")
            removed = (kind.startswith("comment_") and mode == "remove_all") or (
                kind == "external_relationship_target" and
                request.get("external_relationship_action", "remove") == "remove")
            if kind.startswith("comment_") and mode == "preserve_unredacted":
                chosen = False
            if removed:
                chosen = False
            outcome = ("内容已移除" if removed else "已替换" if key in actual else
                       "已选但未替换" if chosen else "保留原文")
            choices.append({"type": type_id, "label": item["label"],
                            "value": occurrence.get("text") or item["value"],
                            "location": occurrence.get("location") or "位置未记录",
                            "selected": chosen, "result": outcome})
    return {"filename": info["filename"], "format": Path(info["filename"]).suffix.lower(),
            "output_sha256": hashlib.sha256(Path(result["output"]).read_bytes()).hexdigest(),
            "source_sha256": info["doc"].sha256,
            "types": list(types.values()), "choices": choices,
            "options": {"policy": info.get("policy_id"),
                        "comment_mode": request.get("comment_mode", "redact_preserve"),
                        "revision_mode": request.get("revision_mode", "redact_preserve"),
                        "external_relationship_action": request.get("external_relationship_action", "remove")},
            "custom_terms": info.get("case_data", {}).get("terms", []) + info.get("local_terms", []),
            "outcome": {"applied": result.get("applied", 0), "skipped": result.get("skipped", 0)}}


def pdf(project, evaluation):
    collections = {"candidates": project.get("candidates", []),
                   "unlocated_candidates": project.get("unlocated_candidates", [])}
    choices, types = [], {}
    for row in evaluation["states"]:
        ref = row["candidate_ref"]
        item = next((x for x in collections[ref["collection"]] if x["id"] == ref["id"]), {})
        type_id = item.get("type") or item.get("label", "UNKNOWN")
        label = item.get("label", type_id)
        types[type_id] = {"id": type_id, "label": label,
                          "enabled": project.get("type_defaults", {}).get(type_id)}
        state = row["state"]
        processed = state in {"redact", "redact-box", "covered", "manual-covered"}
        names = {"redact": "已替换", "redact-box": "按框遮盖", "covered": "手工遮盖",
                 "manual-covered": "手工遮盖", "keep": "保留原文", "type-default-keep": "按类型保留原文",
                 "policy-excluded": "按策略保留原文", "optional": "未处理", "pending": "未处理"}
        choices.append({"type": type_id, "label": label, "value": item.get("value", ""),
                        "location": "第%s页" % (item.get("page") or "未知"),
                        "selected": processed, "result": names.get(state, state)})
    for region in project.get("regions", []):
        choices.append({"type": "MANUAL_REGION", "label": "手工遮盖", "value": "手工框选区域",
                        "location": "第%s页" % region["page"], "selected": True, "result": "已遮盖"})
    return {"filename": project["filename"], "format": ".pdf", "types": list(types.values()),
            "choices": choices, "custom_terms": project.get("terms", []),
            "options": {"policy": project.get("policy_id"), "pdf_revision": project.get("revision")},
            "outcome": {"applied": sum(x["selected"] for x in choices), "skipped": 0}}


def excel(info, request, amount_plan=None):
    edits = request.get("edits", {})
    amounts = {tuple(row) for key in ("inputs", "formulas")
               for row in (amount_plan or {}).get(key, [])}
    choices = []
    for field in info["xlsx_review"]["fields"]:
        readonly = field.get("readonly") is True
        # Formula display rows have coordinates, but intentionally no edit ID.
        field_id = None if readonly else str(field["id"])
        address = field.get("cell", field.get("address", ""))
        amount = (field["sheet"], address) in amounts
        chosen = (field_id in edits and edits[field_id] != field["text"]) or amount
        choices.append({"type": "XLSX_FORMULA" if readonly else "XLSX_FIELD",
                        "label": "Excel公式" if readonly else "Excel内容", "value": field["text"],
                        "location": field["sheet"] + "!" + address,
                        "selected": chosen, "replacement": "已脱敏金额" if amount else edits.get(field_id, ""),
                        "result": ("已脱敏金额，保留公式" if readonly and amount else
                                   "保留公式，打开后重算" if readonly else
                                   "已修改" if chosen else "保留原文")})
    return {"filename": info["filename"], "format": ".xlsx", "types": [], "choices": choices,
            "custom_terms": [], "options": {"policy": info["xlsx_review"]["policy"],
                "amount_targets": request.get("amount_targets", []),
                "amount_locations": [list(row) for row in sorted(amounts)],
                "amount_mode": request.get("amount_targets") is not None},
            "outcome": {"applied": sum(x["selected"] for x in choices), "skipped": 0}}
