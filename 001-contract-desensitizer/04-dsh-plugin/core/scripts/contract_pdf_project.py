"""Persistent, local PDF review projects. All outward PDFs are rebuilt from pixels."""
from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

import contract_sensitive_detector as D
import contract_review_history as review_history
import contract_review_ext as R
import contract_redaction_policy as Policy
from contract_export_errors import ExportFailure, file_failure

SCALE = 2.0
PDF_BLOCK_VERSION = 11
OCR_COLUMN_GAP = 18.0
LOCKS = {}
# These thresholds describe separate decisions. Equal initial values do not
# make entity confidence, OCR confidence, and geometry interchangeable.
ENTITY_AUTO_SELECT_THRESHOLD = 0.50
ENTITY_REVIEW_THRESHOLD = 0.50
OCR_AUTO_SELECT_THRESHOLD = 0.70
OCR_REVIEW_THRESHOLD = 0.70
OCR_BOX_THRESHOLD = 0.70
OCR_LINE_ACCEPT_THRESHOLD = 0.35
ENTITY_DISPLAY_MIN_CONFIDENCE = 0.30
DEFAULT_TYPE_DEFAULTS = {"AMOUNT": True, "DATE": True,
                         "NUMBER_CANDIDATE": False}


def _default_type_enabled(type_id):
    if type_id in {"SEAL_IMAGE", "PHOTO_IMAGE", "SIGNATURE_IMAGE", "FINGERPRINT_IMAGE", "IDENTITY_IMAGE", "CASE_FRAGMENT_IMAGE"}:
        return False
    return DEFAULT_TYPE_DEFAULTS.get(type_id, True)


def _register_policy_types(project):
    """自定义交易要素类型首次出现时，按项目策略补齐类型默认值，与内置日期一致。"""
    if "type_defaults" not in project:
        return
    policy_id = project.get("policy_id", Policy.PRESERVE_TRANSACTION)
    defaults = project.setdefault("type_defaults", {})
    choices = project.setdefault("type_choices", {})
    for key in ("candidates", "unlocated_candidates"):
        for item in project.get(key, []):
            type_id = item.get("type")
            if not type_id or type_id in defaults or not Policy.is_excluded(type_id, policy_id):
                continue
            defaults[type_id] = False
            if project.get("policy_selection") == Policy.PRESERVE_TRANSACTION:
                choices.setdefault(type_id, False)


def _lock(sid):
    return LOCKS.setdefault(sid, threading.RLock())


def _is_transient_windows_file_lock(exc):
    return os.name == "nt" and getattr(exc, "winerror", None) in (5, 32, 33)


def _atomic(path, data):
    path = Path(path)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                return
            except OSError as exc:
                if not _is_transient_windows_file_lock(exc) or attempt == 4:
                    raise
                time.sleep(0.02 * (2 ** attempt))
    finally:
        tmp.unlink(missing_ok=True)


def paths(root, sid):
    if not re.fullmatch(r"[0-9a-f]{12}", sid):
        raise ValueError("无效项目编号")
    base = Path(root) / sid
    return base, base / "pdf-project.json"


def load(root, sid):
    base, manifest = paths(root, sid)
    for attempt in range(5):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            break
        except OSError as exc:
            if not _is_transient_windows_file_lock(exc) or attempt == 4:
                raise
            time.sleep(0.02 * (2 ** attempt))
    if data.get("sid") != sid or data.get("kind") != "pdf-v1.3":
        raise ValueError("项目数据无效")
    data.setdefault("policy_id", Policy.PRESERVE_TRANSACTION)
    data.setdefault("policy_selection", data["policy_id"])
    data.setdefault("unlocated_candidates", [])
    _normalize_review(data)
    return data


def save(root, sid, project):
    _, manifest = paths(root, sid)
    with _lock(sid):
        _atomic(manifest, project)


def original(root, sid, project=None):
    project = project or load(root, sid)
    path = paths(root, sid)[0] / "private" / "original.pdf"
    if not path.is_file():
        raise FileNotFoundError("原始 PDF 不存在，请重新关联")
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != project["sha256"]:
        raise ValueError("原始 PDF 校验失败，文件可能已被替换")
    return path


def relink(root, sid, content):
    with _lock(sid):
        project = load(root, sid)
        digest = hashlib.sha256(content).hexdigest()
        if digest != project["sha256"]:
            raise ValueError("重新关联失败：所选文件与原件 SHA-256 不一致")
        target = paths(root, sid)[0] / "private" / "original.pdf"
        temp = target.with_suffix(".pdf.tmp")
        temp.write_bytes(content)
        os.replace(temp, target)
        return project


def _count_link_annotations(path):
    """Count PDF /Link annotations without reading or returning their targets."""
    from pypdf import PdfReader
    reader = PdfReader(str(path), strict=False)
    count = 0
    for page in reader.pages:
        for reference in page.get("/Annots", []) or []:
            annotation = reference.get_object()
            if str(annotation.get("/Subtype", "")) == "/Link":
                count += 1
    return count


def create(root, sid, source, filename, profile="contract", case_name="", terms=None,
           policy_id=Policy.PRIVACY_FIRST, policy_selection=None, rules_snapshot=None):
    base, _ = paths(root, sid)
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    private = base / "private"
    private.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        # POSIX：收紧为仅本人可读写。Windows 上 os.chmod 只切只读位、不设 ACL，
        # 为避免「0o700 已生效」的错觉，这里显式跳过；Windows 侧依赖
        # %LOCALAPPDATA% 的默认 ACL（本人 + Administrators），不是本代码保证的。
        os.chmod(base, 0o700)
        os.chmod(private, 0o700)
    target = private / "original.pdf"
    shutil.copyfile(source, target)
    sha = hashlib.sha256(target.read_bytes()).hexdigest()
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(str(target))
    pages = []
    try:
        if len(pdf) < 1:
            raise ValueError("PDF 没有页面")
        for i in range(len(pdf)):
            page = pdf[i]
            try:
                w, h = page.get_size()
                pages.append({"page": i + 1, "width": w, "height": h, "stage": "pending",
                              "reviewed": False, "revision": 0, "error": "", "ocr": "pending",
                              "ocr_supplement": "pending", "block_version": 0,
                              "manual_confirm": False, "dropped_lines": 0,
                              "ocr_line_stats": _empty_ocr_line_stats()})
            finally:
                page.close()
    finally:
        pdf.close()
    # An unreadable optional annotation does not establish that a renderable
    # source is unusable. Keep its count unknown; output validation stays strict.
    from pypdf.errors import PdfReadError
    try:
        link_annotation_count = _count_link_annotations(target)
        link_annotation_status = "complete"
    except (PdfReadError, ValueError, TypeError, AttributeError, KeyError):
        link_annotation_count = None
        link_annotation_status = "unknown"
    project = {"kind": "pdf-v1.3", "sid": sid, "filename": filename,
               "sha256": sha, "profile": profile, "case_name": case_name,
               "policy_id": policy_id, "policy_selection": policy_selection or policy_id,
               "type_defaults": dict(DEFAULT_TYPE_DEFAULTS, **{t: False for t in Policy.excluded_types(policy_id)}),
               "type_choices": {t: False for t in Policy.excluded_types(policy_id)
                                if policy_selection == Policy.PRESERVE_TRANSACTION},
               "link_annotation_count": link_annotation_count,
               "link_annotation_status": link_annotation_status,
               "stage": "processing", "done": 0, "cancel": False, "revision": 0,
               "pages": pages, "candidates": [], "regions": [], "terms": terms or [],
               "numbers": [], "scan_stats": {}, "case_rules_pending": False,
               "output": "", "error": "", "undo": []}
    if rules_snapshot is not None:
        # 保存本次上传使用的规则；重试、加词和服务重启均使用同一快照。
        rules_bytes = rules_snapshot["text"].encode("utf-8")
        (private / "rules.md").write_bytes(rules_bytes)
        project["rules_sha256"] = rules_snapshot["sha256"]
        project["rules_snapshot_sha256"] = hashlib.sha256(rules_bytes).hexdigest()
    save(root, sid, project)
    return project


def _ocr(image_path):
    """Return text lines with per-character coordinates in rendered pixels."""
    if platform.system() == "Darwin":
        helper = Path(__file__).with_name("pdf_vision_ocr")
        if not helper.is_file():
            raise RuntimeError("本机识别组件未安装；请手工框选并逐页核对")
        proc = subprocess.run([str(helper), str(image_path)], capture_output=True,
                              text=True, timeout=90, check=False)
        if proc.returncode:
            raise RuntimeError(proc.stderr.strip() or "本机文字识别失败")
        return json.loads(proc.stdout)
    if platform.system() == "Windows":
        # Windows native OCR is available only when the matching language pack is present.
        from contract_pdf_win_ocr import recognize
        return recognize(str(image_path))
    raise RuntimeError("当前系统没有本机 OCR；可手工框选")


def _render(pdf, page_index, path):
    page = pdf[page_index]
    bitmap = page.render(scale=SCALE, rotation=0)
    image = bitmap.to_pil().convert("RGB")
    image.save(path, "PNG")
    page.close()
    return image


def _empty_ocr_line_stats():
    return {"empty_text": 0, "box_count_mismatch": 0, "invalid_confidence": 0,
            "low_confidence": 0, "confidence_unavailable": 0,
            "incomplete_geometry": 0}


def _ocr_blocks(lines, page_no, width, height, stats=None, *, min_confidence=OCR_LINE_ACCEPT_THRESHOLD):
    blocks = []
    stats = stats if stats is not None else {}
    for key in _empty_ocr_line_stats():
        stats.setdefault(key, 0)
    for line in lines:
        txt = str(line.get("text") or "")
        boxes = line.get("boxes") or []
        if not txt:
            stats["empty_text"] += 1
            continue
        if len(boxes) != len(txt):
            stats["box_count_mismatch"] += 1
            continue
        raw_confidence = line.get("confidence")
        if raw_confidence is None:
            confidence = None
            stats["confidence_unavailable"] += 1
        else:
            try:
                confidence = float(raw_confidence)
            except (TypeError, ValueError):
                confidence = math.nan
            if not math.isfinite(confidence):
                stats["invalid_confidence"] += 1
                continue
            if confidence < min_confidence:
                stats["low_confidence"] += 1
                continue
        word_boxes = []
        incomplete_geometry = False
        for i, b in enumerate(boxes):
            # 空格没有字形框是正常表示，不计入坐标不完整。
            if txt[i].isspace():
                continue
            if not b or len(b) != 4:
                incomplete_geometry = True
                continue
            try:
                x0, y0, x1, y1 = (float(v) for v in b)
            except (TypeError, ValueError):
                incomplete_geometry = True
                continue
            if not all(math.isfinite(v) for v in (x0, y0, x1, y1)) or x1 <= x0 or y1 <= y0:
                incomplete_geometry = True
                continue
            # OCR returns top-left normalized image coordinates.
            word_boxes.append(D.WordBox(i, i + 1, x0 * width, y0 * height,
                                        x1 * width, y1 * height))
        block = D.Block(txt, block_type="page", location=f"第 {page_no} 页 OCR",
                        page=page_no, word_boxes=word_boxes)
        block.ocr_confidence = confidence
        block.ocr_confidences = [confidence] * len(txt)
        block.ocr_geometry = line.get("geometry", "unknown")
        # 逐字符定位标签，与文本索引一一对应；空格处沿用行级标签。
        block.ocr_geometries = [line.get("geometry", "unknown")] * len(txt)
        if incomplete_geometry:
            stats["incomplete_geometry"] += 1
        blocks.append(block)
    return blocks


def _court_signature_ocr_blocks(lines, page_no, width, height):
    """按同一水平行重建落款称谓，不依赖 OCR 返回的列优先顺序。

    只补充明确法院落款；低分与粗几何原样保留，由既有候选处置门禁处理。
    不把无坐标行、跨行片段或其他低分全文送入普通自动识别。
    """
    fragments = []
    for block in _ocr_blocks(lines, page_no, width, height, min_confidence=0.0):
        if block.ocr_confidence is not None and not 0 <= block.ocr_confidence <= 1:
            continue
        by_index = {w.start: w for w in block.word_boxes if w.end == w.start + 1}
        if any(i not in by_index for i, ch in enumerate(block.text) if not ch.isspace()):
            continue
        boxes = list(by_index.values())
        if not boxes or any(not (0 <= w.x0 < w.x1 <= width and
                                0 <= w.top < w.bottom <= height) for w in boxes):
            continue
        bbox = (min(w.x0 for w in boxes), min(w.top for w in boxes),
                max(w.x1 for w in boxes), max(w.bottom for w in boxes))
        fragments.append((bbox, block))
    rows = []
    for bbox, block in sorted(fragments, key=lambda item: (item[0][1], item[0][0])):
        row = next((row for row in rows if min(row[0][3], bbox[3]) - max(row[0][1], bbox[1])
                    >= .6 * min(row[0][3] - row[0][1], bbox[3] - bbox[1])), None)
        if row is None:
            rows.append([bbox, [(bbox, block)]])
        else:
            row[1].append((bbox, block))
    out = []
    for _, fragments in rows:
        parts, boxes, confidences, geoms = [], [], [], []
        pos = 0
        for _, block in sorted(fragments, key=lambda item: item[0][0]):
            if parts:
                parts.append(" ")
                confidences.append(1.0)
                geoms.append("none")
                pos += 1
            parts.append(block.text)
            boxes.extend(D.WordBox(pos + w.start, pos + w.end, w.x0, w.top, w.x1, w.bottom)
                         for w in block.word_boxes)
            confidences.extend(block.ocr_confidences)
            geoms.extend(block.ocr_geometries)
            pos += len(block.text)
        text = "".join(parts)
        if not list(D._iter_court_signature_name_spans(text)):
            continue
        merged = D.Block(text, block_type="page", location=f"第 {page_no} 页 OCR 法院落款",
                         page=page_no, word_boxes=boxes)
        merged.ocr_confidences = confidences
        merged.ocr_geometries = geoms
        merged.ocr_geometry = "character" if all(g in ("character", "none") for g in geoms) else "unknown"
        out.append(merged)
    return out


def _join_ocr_lines(blocks, page_no):
    if not blocks:
        return None
    parts = []
    word_boxes = []
    confidences = []
    geoms = []
    pos = 0
    exact_geometry = True
    for line_index, block in enumerate(blocks):
        if line_index:
            parts.append("\n")
            pos += 1
            confidences.append(1.0)
            geoms.append("none")
        exact_geometry = exact_geometry and getattr(block, "ocr_geometry", None) == "character"
        line_boxes = {box.start: box for box in block.word_boxes
                      if box.end == box.start + 1}
        line_geoms = getattr(block, "ocr_geometries", None)
        line_label = getattr(block, "ocr_geometry", None) or "unknown"
        previous_box = None
        for index, char in enumerate(block.text):
            box = line_boxes.get(index)
            if (box and previous_box and not char.isspace() and
                    not block.text[index - 1].isspace() and
                    box.x0 - previous_box.x1 > OCR_COLUMN_GAP):
                parts.append(D._PDF_CELL_BOUNDARY)
                pos += 1
                confidences.append(1.0)
                geoms.append("none")
            parts.append(char)
            confidence_values = getattr(block, "ocr_confidences", None)
            if confidence_values and index < len(confidence_values):
                confidence = confidence_values[index]
            else:
                confidence = getattr(block, "ocr_confidence", None)
            confidences.append(None if confidence is None else float(confidence))
            # 逐字符定位标签，避免一行粗框拖累同块其他精确行。
            if line_geoms is not None and index < len(line_geoms):
                geoms.append(line_geoms[index] or "unknown")
            else:
                geoms.append(line_label)
            if box:
                word_boxes.append(D.WordBox(pos, pos + 1, box.x0, box.top,
                                            box.x1, box.bottom))
                if not char.isspace():
                    previous_box = box
            pos += 1
    merged = D.Block("".join(parts), block_type="page",
                     location=f"第 {page_no} 页 OCR", page=page_no,
                     word_boxes=word_boxes)
    merged.ocr_confidence = None
    merged.ocr_confidences = confidences
    merged.ocr_geometry = "character" if exact_geometry else "unknown"
    merged.ocr_geometries = geoms if len(geoms) == len(merged.text) else None
    return merged


def _ocr_wrapped_address_blocks(blocks, page_no):
    rows = []
    for block in blocks:
        boxes = [box for box in block.word_boxes if box.end > box.start]
        if not boxes:
            continue
        rows.append({
            "block": block,
            "x0": min(box.x0 for box in boxes),
            "top": min(box.top for box in boxes),
        })

    wrapped = []
    for left in rows:
        prefix = left["block"].text.rstrip()
        if not D.ADDR_WRAP_PREFIX_RE.search(prefix):
            continue
        matches = []
        for right in rows:
            if right["top"] <= left["top"]:
                continue
            if right["top"] - left["top"] > 22.0:
                continue
            x_delta = abs(right["x0"] - left["x0"])
            if x_delta > 18.0 or not D.ADDR_WRAP_SUFFIX_RE.match(right["block"].text.strip()):
                continue
            matches.append((x_delta, right["top"] - left["top"], right["block"]))
        if matches:
            right_block = min(matches, key=lambda item: (item[0], item[1]))[2]
            joined = _join_ocr_lines([left["block"], right_block], page_no)
            if joined:
                joined.location += " 地址换行"
                wrapped.append(joined)
    return wrapped


def _rules_snapshot(root, sid, project):
    if not project.get("rules_sha256"):
        return None  # 旧项目保持原识别结果与内置规则，不追溯套用新规则。
    path = paths(root, sid)[0] / "private" / "rules.md"
    if hashlib.sha256(path.read_bytes()).hexdigest() != project.get("rules_snapshot_sha256"):
        raise ValueError("PDF项目的规则快照已变化，请重新上传并复核")
    return D.build_rules_snapshot(str(path))


def _settings(litigation=False, rules_snapshot=None):
    settings = D.Settings(min_confidence=ENTITY_AUTO_SELECT_THRESHOLD, min_severity="low",
                         retain_low_confidence=True,
                         display_min_confidence=ENTITY_DISPLAY_MIN_CONFIDENCE)
    if rules_snapshot is not None:
        settings.extra_specs = list(rules_snapshot["extra_specs"])
        settings.extra_type_meta.update(rules_snapshot["type_overrides"])
    return R.configure_unified_settings(settings)


def _score_value(item, key, fallback=None):
    value = item.get(key)
    if value is None:
        value = fallback
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _entity_confidence(item):
    if item.get("score_semantics") == "legacy-composite" and item.get("entity_confidence") is None:
        return None
    return _score_value(item, "entity_confidence", item.get("confidence"))


def _ocr_confidence(item):
    if item.get("source") != "ocr":
        return None
    return _score_value(item, "ocr_confidence")


def _block_ocr_confidence(block, start, end):
    values = getattr(block, "ocr_confidences", None)
    matched = [values[index]
               for index in range(start, min(end, len(block.text)))
               if values and index < len(values) and not block.text[index].isspace()]
    if matched:
        if any(value is None for value in matched):
            return None
        try:
            confidence = min(float(value) for value in matched)
        except (TypeError, ValueError):
            return None
        return confidence if math.isfinite(confidence) else None
    return _score_value({"score": getattr(block, "ocr_confidence", None)}, "score")


def _score_review_reasons(item):
    reasons = []
    entity = _entity_confidence(item)
    ocr = _ocr_confidence(item)
    if item.get("score_semantics") == "legacy-composite" and entity is None:
        reasons.append("legacy_composite_score")
    if entity is not None and entity < ENTITY_REVIEW_THRESHOLD:
        reasons.append("low_entity_confidence")
    if ocr is not None and ocr < OCR_REVIEW_THRESHOLD:
        reasons.append("low_ocr_confidence")
    if (ocr is None and item.get("source") == "ocr" and
            item.get("score_semantics") == "split-v1"):
        reasons.append("ocr_confidence_unavailable")
    return reasons


def _candidate_id(item, occ):
    raw = f"{item['type']}|{item['value']}|{occ['page']}|{occ['block_index']}|{occ['local_offset']}"
    return hashlib.sha256(raw.encode()).hexdigest()[:20]


def _precise_text_range(block, start, end):
    # 按当前范围的逐字符定位标签判断，不用整块标记一票否决。
    geoms = getattr(block, "ocr_geometries", None)
    if geoms is None and getattr(block, "ocr_geometry", None) != "character":
        return False
    seen = set()
    for i in range(start, min(end, len(block.text))):
        if block.text[i].isspace():
            continue
        if geoms is not None and (i >= len(geoms) or geoms[i] != "character"):
            return False
        matches = [w for w in block.word_boxes if w.start <= i < w.end]
        if len(matches) != 1 or matches[0].start != i or matches[0].end != i + 1:
            return False
        box = (matches[0].x0, matches[0].top, matches[0].x1, matches[0].bottom)
        if box in seen:
            return False
        seen.add(box)
    return bool(seen)


def _candidate_replaceable(item):
    return item.get("geometry") == "character" and item.get("replaceable") is True


def _candidate_requires_manual_box(item):
    confidence = _ocr_confidence(item)
    return confidence is not None and confidence < OCR_BOX_THRESHOLD


def _candidate_direct_replaceable(item):
    return _candidate_replaceable(item) and not _candidate_requires_manual_box(item)


def _candidate_render_plan(item, page):
    """统一渲染计划：有真实页面框即可绘制，分数只影响处理模式与提示，
有效框不排除出渲染。replace=精确改字；box-replace=按真实框
    擦写代号、放不下则纯遮盖；none=缺少有效坐标，留人工。"""
    if item.get("scope_review_required"):
        return {"mode": "none", "boxes": []}
    boxes = item.get("bboxes") or ([item.get("bbox")] if item.get("bbox") else [])
    if not page or not boxes or any(not _valid_review_box(box, page) for box in boxes):
        return {"mode": "none", "boxes": []}
    if item.get("erase_bboxes") is not None and (
            len(item["erase_bboxes"]) != len(boxes) or
            any(not _valid_review_box(box, page) for box in item["erase_bboxes"])):
        return {"mode": "none", "boxes": []}
    mode = "replace" if _candidate_direct_replaceable(item) else "box-replace"
    return {"mode": mode, "boxes": [list(box) for box in boxes]}


def _page_render_items(project, page_no):
    """同一项目快照下，预览与导出共用的逐页实际应用项。"""
    pages = {x.get("page"): x for x in project.get("pages", [])}
    candidates = [x for x in project.get("candidates", [])
                  if x.get("page") == page_no and
                  _effective_candidate_state(project, x)["selected"] and
                  _candidate_render_plan(x, pages.get(page_no))["mode"] != "none"]
    regions = [x for x in project.get("regions", []) if x.get("page") == page_no]
    return candidates, regions


def _effective_candidate_state(project, item):
    """Return the authoritative disposition for new and legacy PDF projects."""
    if "type_defaults" not in project:
        if (item.get("resolution") == "keep" or
                (item.get("status") == "keep" and not item.get("policy_excluded"))):
            return {"selected": False, "state": "keep", "source": "user"}
        policy_id = project.get("policy_id", Policy.PRESERVE_TRANSACTION)
        excluded = item.get("policy_excluded",
                            Policy.is_excluded(item.get("type"), policy_id))
        if excluded:
            return {"selected": False, "state": "policy-excluded", "source": "policy"}
        return {"selected": bool(item.get("selected")),
                "state": "redact" if item.get("selected") else "optional",
                "source": "legacy"}

    choice = item.get("user_choice")
    if choice == "keep":
        return {"selected": False, "state": "keep", "source": "user"}
    if choice == "redact":
        return {"selected": True, "state": "redact", "source": "user"}
    if item.get("status") == "keep":
        return {"selected": False, "state": "keep", "source": "user"}
    if item.get("resolution") == "manual-covered" or item.get("status") == "manual-covered":
        return {"selected": False, "state": "manual-covered", "source": "manual"}
    defaults = project.get("type_defaults") or {}
    if not defaults.get(item.get("type"), _default_type_enabled(item.get("type"))):
        # A shipped default (or an old return's saved default) is not a user decision.
        if (project.get("type_choices") or {}).get(item.get("type")) is False:
            return {"selected": False, "state": "type-default-keep", "source": "user-type"}
        return {"selected": False, "state": "optional", "source": "unconfirmed-type-default"}
    selected = bool(item.get("machine_selected"))
    return {"selected": selected,
            "state": "redact" if selected else "optional",
            "source": "machine"}


def _migrate_legacy_type_state(project):
    """Upgrade only when a user edits an old project; never on read alone."""
    if "type_defaults" in project:
        return
    policy_id = project.get("policy_id", Policy.PRESERVE_TRANSACTION)
    excluded = {t for t in Policy.excluded_types(policy_id)}
    type_ids = {item.get("type") for key in ("candidates", "unlocated_candidates")
                for item in project.get(key, []) if item.get("type")}
    type_ids.update(DEFAULT_TYPE_DEFAULTS)
    project["type_defaults"] = {
        type_id: (type_id not in excluded and not Policy.is_excluded(type_id, policy_id) and
                  _default_type_enabled(type_id))
        for type_id in type_ids
    }
    pages = {page.get("page"): page for page in project.get("pages", [])}
    policy_excluded_types = Policy.excluded_types(
        project.get("policy_id", Policy.PRESERVE_TRANSACTION))
    for item in project.get("candidates", []):
        resolution = item.get("resolution")
        legacy_policy_keep = (
            resolution == "policy-excluded" or
            (item.get("status") == "keep" and resolution != "keep" and
             (item.get("policy_excluded") or
              item.get("type") in policy_excluded_types or
              Policy.is_excluded(item.get("type"), project.get("policy_id", Policy.PRESERVE_TRANSACTION)))))
        if legacy_policy_keep:
            item["status"] = "pending"
            if resolution == "policy-excluded":
                item.pop("resolution", None)
            resolution = item.get("resolution")
        if resolution in ("keep", "redact"):
            item["user_choice"] = resolution
            item["machine_selected"] = resolution == "redact"
            continue
        plan = _candidate_render_plan(item, pages.get(item.get("page")))
        confidence = _entity_confidence(item)
        item["machine_selected"] = bool(
            item.get("selected") or
            (item.get("type") != "NUMBER_CANDIDATE" and
             confidence is not None and confidence >= ENTITY_AUTO_SELECT_THRESHOLD and
             plan["mode"] != "none"))
    for item in project.get("unlocated_candidates", []):
        if item.get("status") == "keep":
            if (item.get("policy_excluded") or
                    item.get("type") in policy_excluded_types or
                    Policy.is_excluded(item.get("type"),
                                       project.get("policy_id", Policy.PRESERVE_TRANSACTION))):
                item["status"] = "pending"
            else:
                item["user_choice"] = "keep"
        item.pop("resolution", None)


def _auto_disposition(project):
    """机器默认处置：能改字的已默认替换；有真实框但不能直改字的
    （OCR分低于门槛、词/行级粗定位、跨行分段）自动按框替换，代号放不下则遮盖。
    低实体分、编号候选与无坐标命中不自动处理；整体可撤销。"""
    pages = {x.get("page"): x for x in project.get("pages", [])}
    applied = set(project.get("auto_applied_ids") or [])
    snapshot = None
    for item in project.get("candidates", []):
        if item.get("source") == "pixel" or item.get("scope_review_required"):
            continue  # 图像启发式只给候选，不能因为有框就当成用户已确认。
        if item.get("id") in applied:
            continue
        if "type_defaults" in project:
            if (not (project.get("type_defaults") or {}).get(
                    item.get("type"), _default_type_enabled(item.get("type"))) or
                    item.get("user_choice") in ("keep", "redact")):
                continue
            already_selected = bool(item.get("machine_selected"))
        else:
            already_selected = bool(item.get("selected"))
        if (already_selected or item.get("resolution") in ("keep", "manual-covered") or
                ("type_defaults" not in project and item.get("policy_excluded")) or
                item.get("type") == "NUMBER_CANDIDATE"):
            continue
        entity = _entity_confidence(item)
        if entity is None or entity < ENTITY_AUTO_SELECT_THRESHOLD:
            continue
        plan = _candidate_render_plan(item, pages.get(item.get("page")))
        if plan["mode"] != "box-replace":
            continue
        if snapshot is None:
            snapshot = {"candidates": json.loads(json.dumps(project["candidates"])),
                        "regions": json.loads(json.dumps(project["regions"])),
                        "unlocated_candidates": json.loads(json.dumps(
                            project.get("unlocated_candidates", []))),
                        "reviewed": [x["reviewed"] for x in project["pages"]],
                        "coverage_links": json.loads(json.dumps(project.get("coverage_links", []))),
                        "type_defaults": json.loads(json.dumps(project.get("type_defaults"))),
                        "type_choices": json.loads(json.dumps(project.get("type_choices", {}))),
                        "has_type_defaults": "type_defaults" in project}
        reason = ("ocr_low" if _candidate_requires_manual_box(item)
                  else "multiline" if len(plan["boxes"]) > 1 else "coarse_geometry")
        if "type_defaults" in project:
            item["machine_selected"] = True
        else:
            item["selected"] = True
        item["auto_applied"] = reason
        applied.add(item["id"])
    if snapshot is not None:
        project.setdefault("undo", []).append(snapshot)
        project["undo"] = project["undo"][-10:]
    project["auto_applied_ids"] = sorted(applied)
    project["auto_disposition_done"] = True


def _candidate_review_reasons(item):
    reasons = _score_review_reasons(item)
    if item.get("scope_review_required"):
        reasons.append("scope_overlaps_body")
    if _candidate_requires_manual_box(item):
        reasons.append("manual_box_required")
    failure = item.get("failure_reason")
    if failure:
        geometry_reason = {
            "page-unknown": "missing_geometry",
            "missing-bbox": "missing_geometry",
            "missing-character-geometry": "missing_geometry",
            "invalid-page-bbox": "invalid_geometry",
        }.get(failure)
        if geometry_reason:
            reasons.append(geometry_reason)
    elif not _candidate_replaceable(item):
        boxes = item.get("bboxes") or ([item.get("bbox")] if item.get("bbox") else [])
        if not boxes or item.get("geometry") == "character":
            reasons.append("missing_geometry")
        else:
            reasons.append("coarse_geometry")
    return list(dict.fromkeys(reasons))


def _local_geometry(block, start, end):
    """当前出现范围的局部定位标签；旧缓存无逐字符标签时回退整块标记。"""
    geoms = getattr(block, "ocr_geometries", None)
    block_label = getattr(block, "ocr_geometry", None) or "unknown"
    if not geoms:
        return block_label
    labels = [geoms[i] for i in range(start, min(end, len(block.text), len(geoms)))
              if not block.text[i].isspace()]
    if not labels:
        return block_label
    if all(label == "character" for label in labels):
        return "character"
    for preferred in ("word", "line"):
        if all(label in (preferred, "none") for label in labels):
            return preferred
    return "unknown"


def _range_bboxes(block, start, end, fallback, replaceable):
    # 无论能否精确改字，都优先采用范围内真实字符/词框去重后按行保留；
    # 只有确实没有真实框时才回退到整体 fallback，不伪造字符级精度。
    boxes = [box for box in block.word_boxes
             if box.end > start and box.start < end and
             box.start < len(block.text) and not block.text[box.start].isspace()]
    deduped, seen_coords = [], set()
    for box in boxes:
        key = (round(box.x0, 3), round(box.top, 3), round(box.x1, 3), round(box.bottom, 3))
        if key in seen_coords:
            continue
        seen_coords.add(key)
        deduped.append(box)
    boxes = deduped
    if not boxes:
        return [list(fallback)] if fallback else []
    heights = sorted(box.bottom - box.top for box in boxes)
    tolerance = max(1.5, heights[len(heights) // 2] * 0.55)
    rows = []
    for box in sorted(boxes, key=lambda item: ((item.top + item.bottom) / 2, item.x0)):
        center = (box.top + box.bottom) / 2
        row = next((group for group in rows
                    if abs(center - group["center"]) <= tolerance), None)
        if row is None:
            row = {"center": center, "boxes": []}
            rows.append(row)
        row["boxes"].append(box)
        row["center"] = sum((item.top + item.bottom) / 2 for item in row["boxes"]) / len(row["boxes"])
    return [[min(box.x0 for box in row["boxes"]),
             min(box.top for box in row["boxes"]),
             max(box.x1 for box in row["boxes"]),
             max(box.bottom for box in row["boxes"])]
            for row in rows]


def _range_erase_bboxes(block, start, end, boxes, page_size, pad=3):
    """Keep available erase padding, but never expand into neighbouring text."""
    width, height = page_size
    selected = [b for b in block.word_boxes if b.end > start and b.start < end
                and block.text[b.start:b.end].strip()]
    unsafe = any((b.start < start and block.text[b.start:start].strip()) or
                 (b.end > end and block.text[end:b.end].strip()) for b in selected)
    neighbours = [b for b in block.word_boxes if (b.end <= start or b.start >= end)
                  and block.text[b.start:b.end].strip()]
    masks = []
    for x0, y0, x1, y1 in boxes:
        left, top, right, bottom = max(0, x0 - pad), max(0, y0 - pad), min(width, x1 + pad), min(height, y1 + pad)
        for other in neighbours:
            same_row = min(y1, other.bottom) - max(y0, other.top) > 0.01
            same_column = min(x1, other.x1) - max(x0, other.x0) > 0.01
            if same_row:
                if other.x1 <= x0 + 0.01:
                    left = max(left, other.x1)
                elif other.x0 >= x1 - 0.01:
                    right = min(right, other.x0)
                else:
                    unsafe = True
            if same_column:
                if other.bottom <= y0 + 0.01:
                    top = max(top, other.bottom)
                elif other.top >= y1 - 0.01:
                    bottom = min(bottom, other.top)
                elif not same_row:
                    unsafe = True
        masks.append([left, top, right, bottom])
    return masks, bool(unsafe)


def _candidate_value_key(value, type_id=None):
    value = str(value or "")
    if type_id in ("AMOUNT", "MONEY"):
        value = value.translate(str.maketrans({"，": ",", "．": "."}))
    return re.sub(r"\s+", "", value).casefold()


def _boxes_overlap(left, right):
    for a in left or []:
        for b in right or []:
            intersection = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(
                0.0, min(a[3], b[3]) - max(a[1], b[1]))
            smaller = min((a[2] - a[0]) * (a[3] - a[1]),
                          (b[2] - b[0]) * (b[3] - b[1]))
            if smaller > 0 and intersection / smaller >= 0.45:
                return True
    return False


def _unlocated_reason(doc, occurrence, limits):
    page_no = occurrence.get("page")
    if page_no is None:
        return "page-unknown"
    bbox = occurrence.get("bbox")
    if not bbox:
        return "missing-bbox"
    if (len(bbox) != 4 or
            not all(isinstance(v, (int, float)) and math.isfinite(v) for v in bbox) or
            not (0 <= bbox[0] < bbox[2] and 0 <= bbox[1] < bbox[3])):
        return "invalid-page-bbox"
    size = limits.get(page_no) if limits else None
    if limits and (size is None or
                   not (0 <= bbox[0] < bbox[2] <= size[0] and
                        0 <= bbox[1] < bbox[3] <= size[1])):
        return "invalid-page-bbox"
    block_index = occurrence.get("block_index")
    if not isinstance(block_index, int) or not 0 <= block_index < len(doc.blocks):
        return "missing-character-geometry"
    block = doc.blocks[block_index]
    start, end = occurrence.get("local_offset") or (0, 0)
    if any(not any(w.start <= i < w.end for w in block.word_boxes)
           for i in range(max(0, start), min(end, len(block.text)))
           if not block.text[i].isspace()):
        return "missing-character-geometry"
    return ""


def _occurrence_identity(type_id, occurrence):
    block_index = occurrence.get("block_index")
    local_offset = occurrence.get("local_offset")
    if (isinstance(block_index, int) and isinstance(local_offset, (list, tuple)) and
            len(local_offset) == 2 and all(isinstance(value, int) for value in local_offset)):
        return type_id, occurrence.get("page"), block_index, local_offset[0], local_offset[1]
    return None


def _unlocated_candidate(doc, item, occurrence, identity, index, reason, numberer,
                         policy_excluded=False):
    block_index = occurrence.get("block_index")
    block = (doc.blocks[block_index] if isinstance(block_index, int) and
             0 <= block_index < len(doc.blocks) else None)
    start, end = occurrence.get("local_offset") or (0, 0)
    if block is not None:
        start = max(0, min(len(block.text), start))
        end = max(start, min(len(block.text), end))
        value = (occurrence.get("text") or block.text[start:end] or item["value"])
        context = block.text[max(0, start - 70):min(len(block.text), end + 70)]
        source = "ocr" if "OCR" in block.location else "text"
        ocr_confidence = _block_ocr_confidence(block, start, end) if source == "ocr" else None
    else:
        value = occurrence.get("text") or item["value"]
        context = occurrence.get("context") or ""
        source = "text"
        ocr_confidence = None
    location_key = repr(identity) if identity is not None else "%s|%s|%s|%s" % (
        item["type"], occurrence.get("page"), occurrence.get("local_offset"), index)
    candidate = {
        "id": hashlib.sha256(location_key.encode("utf-8")).hexdigest()[:20],
        "page": occurrence.get("page"), "type": item["type"],
        "label": item["label"], "value": value,
        "placeholder": numberer.placeholder(item["type"], item["value"], item["label"]),
        "confidence": float(item["confidence"]),
        "entity_confidence": float(item["confidence"]),
        "ocr_confidence": ocr_confidence, "score_semantics": "split-v1",
        "requires_manual_box": (ocr_confidence is not None and
                                 ocr_confidence < OCR_BOX_THRESHOLD),
        "source": source,
        "block_index": block_index, "local_offset": list(occurrence.get("local_offset") or []),
        "context": context, "failure_reason": reason,
        "status": "keep" if policy_excluded else "pending",
        "policy_excluded": policy_excluded,
        "resolution": "policy-excluded" if policy_excluded else "",
    }
    candidate["review_reasons"] = _candidate_review_reasons(candidate)
    return candidate


def _suggestions(doc, profile, terms, stored_numbers=None, pages=None,
                 policy_id=Policy.PRIVACY_FIRST, include_stats=False, rules_snapshot=None):
    settings = _settings(profile == "litigation", rules_snapshot)
    engine = D.DetectorEngine(settings)
    candidates = engine.scan_document(doc)
    scan_stats = dict(engine.last_scan_stats)
    R.classify_unified_candidates(candidates)
    if terms:
        candidates = R.add_exact_terms(doc, candidates, terms)
    report = D.build_report(doc, candidates, settings)
    numbers, overrides = R.assign_case_numbers(report, stored_numbers or [])
    numberer = D.EntityNumberer(report["items"], overrides)
    out = []
    unlocated_by_location = {}
    unlocated_without_location = []
    located_occurrences = set()
    limits = {p["page"]: (p["width"], p["height"]) for p in (pages or [])}
    for item in report["items"]:
        for occurrence_index, occ in enumerate(item["occurrences"]):
            identity = _occurrence_identity(item["type"], occ)
            bbox = occ.get("bbox")
            reason = _unlocated_reason(doc, occ, limits)
            if reason:
                if identity is None or identity not in located_occurrences:
                    candidate = _unlocated_candidate(
                        doc, item, occ, identity, occurrence_index, reason, numberer,
                        Policy.is_excluded(item["type"], policy_id))
                    if identity is None:
                        unlocated_without_location.append(candidate)
                    else:
                        unlocated_by_location.setdefault(identity, candidate)
                continue
            block = doc.blocks[occ["block_index"]]
            start, end = occ["local_offset"]
            is_ocr = "OCR" in block.location
            geometry = _local_geometry(block, start, end)
            replaceable = _precise_text_range(block, start, end)
            block_confidence = (_block_ocr_confidence(block, start, end)
                                if is_ocr else None)
            value = (occ.get("text") or item["value"]).replace("\r\n", " ").replace("\n", " ")
            if item["type"] == "PERSON_NAME" and not re.search(r"[A-Za-z]", item["value"]):
                value = re.sub(r"\s+", "", item["value"])
            elif item["type"] == "CASE_NUMBER" and R.classify_case_number(item["value"]) == "CASE_NUMBER":
                # 换行与同行的同一案号共用明细值；位置仍取各段真实文字坐标。
                value = re.sub(r"\s+", "", item["value"])
            bboxes = _range_bboxes(block, start, end, bbox, replaceable)
            erase_bboxes, scope_review = _range_erase_bboxes(
                block, start, end, bboxes, limits[occ["page"]])
            entity_confidence = float(item["confidence"])
            ocr_confidence = block_confidence if is_ocr else None
            excluded = Policy.is_excluded(item["type"], policy_id)
            auto_selected = (not excluded and not scope_review and
                             item["type"] != "NUMBER_CANDIDATE" and replaceable and
                             entity_confidence >= ENTITY_AUTO_SELECT_THRESHOLD and
                             (not is_ocr or (ocr_confidence is not None and
                                             ocr_confidence >= OCR_AUTO_SELECT_THRESHOLD)))
            if excluded:
                selection_reason = "policy-excluded"
            elif item["type"] == "NUMBER_CANDIDATE":
                selection_reason = "number-candidate"
            elif not replaceable:
                selection_reason = "unreplaceable-geometry"
            elif entity_confidence < ENTITY_AUTO_SELECT_THRESHOLD:
                selection_reason = "entity-confidence-below-auto-select-threshold"
            elif is_ocr and ocr_confidence is None:
                selection_reason = "ocr-confidence-unavailable"
            elif is_ocr and ocr_confidence < OCR_AUTO_SELECT_THRESHOLD:
                selection_reason = "ocr-confidence-below-box-threshold"
            else:
                selection_reason = "selected-by-default"
            candidate = {"id": _candidate_id(item, occ), "page": occ["page"],
                        "type": item["type"], "label": item["label"],
                        "value": value,
                        "placeholder": numberer.placeholder(item["type"], item["value"], item["label"]),
                        "bbox": bbox, "bboxes": bboxes, "replaceable": replaceable,
                        "erase_bboxes": erase_bboxes, "scope_review_required": scope_review,
                        "selected": auto_selected,
                        "machine_selected": auto_selected,
                        "policy_excluded": excluded,
                        "source": "ocr" if is_ocr else "text",
                        "confidence": entity_confidence,
                        "entity_confidence": entity_confidence,
                        "ocr_confidence": ocr_confidence,
                        "score_semantics": "split-v1",
                        "requires_manual_box": _candidate_requires_manual_box({
                            "source": "ocr" if is_ocr else "text",
                            "ocr_confidence": ocr_confidence}),
                        "selection_reason": selection_reason,
                        "geometry": geometry}
            candidate["review_reasons"] = _candidate_review_reasons(candidate)
            # 文字层页面的 OCR 补扫会把同一处再读一遍，且可能读错字（Zoo → Z00），
            # 只比值会留下两个叠在一起的框；同页同类型且位置重合即视为同一处，保留文字层结果。
            duplicate_index = next((
                index for index, existing in enumerate(out)
                if existing["page"] == candidate["page"] and
                existing["type"] == candidate["type"] and
                (_candidate_value_key(existing["value"], existing["type"]) ==
                 _candidate_value_key(candidate["value"], candidate["type"]) or
                 existing["source"] != candidate["source"]) and
                _boxes_overlap(existing.get("bboxes", [existing.get("bbox")]),
                               candidate.get("bboxes", [candidate.get("bbox")]))
            ), None)
            if duplicate_index is None:
                out.append(candidate)
            elif out[duplicate_index]["source"] == "ocr" and candidate["source"] == "text":
                out[duplicate_index] = candidate
            if identity is not None:
                located_occurrences.add(identity)
                unlocated_by_location.pop(identity, None)
    unlocated = list(unlocated_by_location.values()) + unlocated_without_location
    for page in pages or []:
        out.extend(json.loads(json.dumps(page.get("pixel_candidates", []))))
    import contract_pixel_regions as Pixels
    out.extend(Pixels.cross_page_cases(pages or [], D.LITIGATION_CASE_PATTERN))
    if include_stats:
        return out, numbers, unlocated, scan_stats
    return out, numbers, unlocated


def _serialize_blocks(blocks):
    return [{"text": b.text, "block_type": b.block_type, "location": b.location,
             "page": b.page, "ocr_confidence": getattr(b, "ocr_confidence", None),
             "ocr_confidences": getattr(b, "ocr_confidences", None),
             "ocr_geometry": getattr(b, "ocr_geometry", None),
             "ocr_geometries": getattr(b, "ocr_geometries", None),
             "word_boxes": [[w.start, w.end, w.x0, w.top, w.x1, w.bottom]
                            for w in b.word_boxes]} for b in blocks]


def _deserialize_blocks(raw):
    out = []
    for x in raw:
        block = D.Block(x["text"], x["block_type"], x["location"], x["page"],
                        [D.WordBox(*w) for w in x["word_boxes"]])
        if x.get("ocr_confidence") is not None:
            block.ocr_confidence = x["ocr_confidence"]
        if x.get("ocr_confidences") is not None:
            block.ocr_confidences = x["ocr_confidences"]
        if x.get("ocr_geometry") is not None:
            block.ocr_geometry = x["ocr_geometry"]
        # 旧缓存（v6 及以前）没有逐字符标签：保留旧精度标签，不推断为精确。
        geoms = x.get("ocr_geometries")
        if isinstance(geoms, list) and len(geoms) == len(x["text"]):
            block.ocr_geometries = geoms
        out.append(block)
    return out


def _blocks_file(root, sid, page_no):
    folder = paths(root, sid)[0] / "private" / "text"
    folder.mkdir(exist_ok=True)
    return folder / f"{page_no:04d}.json"


def ocr_lines(root, sid, page_no):
    """Local review of every cached OCR row, including rows rejected by detection."""
    with _lock(sid):
        project = load(root, sid)
        if not isinstance(page_no, int) or not 1 <= page_no <= len(project["pages"]):
            raise ValueError("页码无效")
        page = project["pages"][page_no - 1]
        result = {"page": page_no, "available": False, "checked": bool(page.get("ocr_checked")),
                  "lines": [], "stage": page["stage"]}
        if page["stage"] != "ready":
            return result
        path = paths(root, sid)[0] / "private" / "text" / f"{page_no:04d}.ocr.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))["lines"]
            if not isinstance(raw, list):
                raise ValueError("invalid OCR rows")
        except FileNotFoundError:
            return result
        except (OSError, ValueError, KeyError) as exc:
            raise ValueError("逐行识别数据不可用，请重试本页识别") from exc
        for index, line in enumerate(raw):
            if not isinstance(line, dict):
                line = {"text": str(line)}
            text = str(line.get("text") or "")
            confidence = line.get("confidence")
            try:
                confidence = float(confidence)
                if not math.isfinite(confidence) or not 0 <= confidence <= 1:
                    confidence = None
            except (ValueError, TypeError):
                confidence = None
            boxes = line.get("boxes") or []
            valid = []
            for box in boxes if isinstance(boxes, list) else []:
                if not isinstance(box, (list, tuple)) or len(box) != 4:
                    continue
                try:
                    x0, y0, x1, y1 = [float(v) for v in box]
                except (ValueError, TypeError):
                    continue
                if all(math.isfinite(v) for v in (x0,y0,x1,y1)) and 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1:
                    valid.append((x0,y0,x1,y1))
            bbox = ([min(b[0] for b in valid)*page["width"], min(b[1] for b in valid)*page["height"],
                     max(b[2] for b in valid)*page["width"], max(b[3] for b in valid)*page["height"]] if valid else None)
            issues = []
            if confidence is None:
                issues.append("未提供有效 OCR 分值")
            elif confidence < OCR_REVIEW_THRESHOLD:
                issues.append("OCR 分值较低，请核对原页")
            if confidence is not None and confidence < OCR_LINE_ACCEPT_THRESHOLD:
                issues.append("低分原行，请同时检查候选清单与原页")
            nonspace = sum(not c.isspace() for c in text)
            if not isinstance(boxes, list) or len(boxes) != len(text) or len(valid) < nonspace:
                issues.append("坐标不完整，可能未纳入自动识别")
            geometry = str(line.get("geometry") or "unknown")
            if geometry == "line":
                issues.append("仅有行级定位，请核对遮盖范围")
            elif geometry != "character":
                issues.append("定位精度未标注，请核对遮盖范围")
            result["lines"].append({"index": index + 1, "text": text, "confidence": confidence,
                                    "bbox": bbox, "issues": issues})
        result["available"] = True
        return result


def _job_active(is_current, cancel):
    if cancel is not None and cancel.is_set():
        return False
    return True if is_current is None else bool(is_current())


def process(root, sid, generation=None, is_current=None, cancel=None):
    """Background page rendering/OCR; checkpoints survive restart/cancel/failure."""
    with _lock(sid):
        project = load(root, sid)
        project["cancel"] = False
        project["stage"] = "processing"
        project["error"] = ""
        save(root, sid, project)
    pdf = None
    try:
        if not _job_active(is_current, cancel):
            with _lock(sid):
                if is_current is None or is_current():
                    project = load(root, sid)
                    project["stage"] = "cancelled"
                    save(root, sid, project)
            return
        source = original(root, sid)
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(str(source))
        pdf.init_forms()
        base = paths(root, sid)[0]
        previews = base / "private" / "pages"
        previews.mkdir(exist_ok=True)
        try:
            extracted = D.extract_pdf(str(source))
        except RuntimeError:
            # PDFium has opened this source. If text parsing cannot recover,
            # require image recognition/manual review under the existing gates.
            extracted = D.Document(source=str(source), file_type="pdf", blocks=[],
                                   sha256=project["sha256"])
            with _lock(sid):
                latest = load(root, sid)
                latest["text_parse_fallback"] = True
                save(root, sid, latest)
        by_page = {}
        for block in extracted.blocks:
            by_page.setdefault(block.page, []).append(block)
        blocks = []
        for i in range(len(pdf)):
            with _lock(sid):
                project = load(root, sid)
                if project["cancel"] or not _job_active(is_current, cancel):
                    project["stage"] = "cancelled"
                    save(root, sid, project)
                    return
            page_no = i + 1
            img_path = previews / f"{page_no:04d}.png"
            cache = _blocks_file(root, sid, page_no)
            page_line_stats = _empty_ocr_line_stats()
            if (project["pages"][i]["stage"] == "ready" and
                    project["pages"][i].get("block_version") == PDF_BLOCK_VERSION and
                    img_path.is_file() and cache.is_file()):
                blocks.extend(_deserialize_blocks(json.loads(cache.read_text(encoding="utf-8"))))
                continue
            image = _render(pdf, i, img_path)
            text_blocks = by_page.get(page_no, [])
            # OCR supplements digital text pages because their text order can differ from visible layout.
            page_state = project["pages"][i]
            reliable = (not page_state.get("force_ocr") and
                        any(b.word_boxes and len(b.text.strip()) >= 10 for b in text_blocks))
            lines = []
            if reliable:
                page_blocks = list(text_blocks)
                page_state["ocr"] = "text-layer"
                page_state["error"] = ""
                try:
                    lines = _ocr(img_path)
                    ocr_blocks = _ocr_blocks(lines, page_no, image.width / SCALE,
                                             image.height / SCALE, page_line_stats)
                    merged = _join_ocr_lines(ocr_blocks, page_no)
                    if merged and merged.text.strip():
                        page_blocks.append(merged)
                        page_state["ocr_supplement"] = "complete"
                    else:
                        page_state["ocr_supplement"] = "empty"
                    page_blocks.extend(_ocr_wrapped_address_blocks(ocr_blocks, page_no))
                    page_state["ocr_line_stats"] = page_line_stats
                    page_state["dropped_lines"] = sum(page_line_stats[key] for key in
                        ("empty_text", "box_count_mismatch", "invalid_confidence", "low_confidence"))
                    page_state["supplement_error"] = ""
                except Exception as exc:
                    page_state["ocr_supplement"] = "failed"
                    page_state["supplement_error"] = str(exc)[:240]
                    page_state["dropped_lines"] = 0
                    page_state["ocr_line_stats"] = page_line_stats
            else:
                try:
                    lines = _ocr(img_path)
                    ocr_blocks = _ocr_blocks(lines, page_no, image.width / SCALE,
                                             image.height / SCALE, page_line_stats)
                    merged = _join_ocr_lines(ocr_blocks, page_no)
                    page_blocks = [merged] if merged and merged.text.strip() else []
                    page_blocks.extend(_ocr_wrapped_address_blocks(ocr_blocks, page_no))
                    page_state["ocr_line_stats"] = page_line_stats
                    page_state["dropped_lines"] = sum(page_line_stats[key] for key in
                        ("empty_text", "box_count_mismatch", "invalid_confidence", "low_confidence"))
                    page_state["ocr"] = "complete" if page_blocks else "empty"
                    page_state["ocr_supplement"] = "not-needed"
                    page_state["error"] = ""
                except Exception as exc:
                    page_blocks = []
                    page_state["ocr"] = "failed"
                    page_state["ocr_supplement"] = "not-needed"
                    page_state["error"] = str(exc)[:240]
                    page_state["dropped_lines"] = 0
                    page_state["ocr_line_stats"] = page_line_stats
            # 落款可能被 OCR 按列返回，且低分姓名不能直接丢弃。
            page_blocks.extend(_court_signature_ocr_blocks(
                lines, page_no, image.width / SCALE, image.height / SCALE))
            # 诊断只保存在本机会话私有目录，供逐位置核查，不写入通用日志。
            try:
                import contract_pixel_regions as Pixels
                page_state["pixel_candidates"] = Pixels.detect(
                    img_path, lines, page_no, image.width / SCALE, image.height / SCALE)
                page_state["pixel_case_edges"] = Pixels.case_edges(
                    lines, image.width / SCALE, image.height / SCALE)
                page_state["pixel_detection"] = "complete"
                page_state["pixel_error"] = ""
                if page_state.get("ocr") == "failed" or page_state.get("ocr_supplement") == "failed":
                    page_state["pixel_detection"] = "partial"
                    page_state["pixel_error"] = "文字识别失败，签名标签与身份证识别未完成"
            except Exception as exc:
                page_state["pixel_candidates"] = []
                page_state["pixel_case_edges"] = {}
                page_state["pixel_detection"] = "failed"
                page_state["pixel_error"] = str(exc)[:240]
            _atomic(cache.with_suffix(".ocr.json"), {"lines": lines})
            page_state["ocr_retried_lines"] = sum(bool(x.get("retry_status")) for x in lines)
            page_state["ocr_improved_lines"] = sum(x.get("retry_status") == "improved" for x in lines)
            blocks.extend(page_blocks)
            _atomic(cache, _serialize_blocks(page_blocks))
            page_state["block_version"] = PDF_BLOCK_VERSION
            # 重新处理一页即视为「此前的人工确认作废」，须重新确认。
            page_state["manual_confirm"] = False
            page_state["ocr_checked"] = False
            page_state["stage"] = "ready"
            with _lock(sid):
                if not _job_active(is_current, cancel):
                    if is_current is None or is_current():
                        latest = load(root, sid)
                        latest["stage"] = "cancelled"
                        save(root, sid, latest)
                    return
                latest = load(root, sid)
                latest["pages"][i] = page_state
                latest["done"] = sum(x["stage"] == "ready" for x in latest["pages"])
                save(root, sid, latest)
        pdf.close()
        pdf = None
        doc = D.Document(source=str(source), file_type="pdf", blocks=blocks,
                         sha256=project["sha256"])
        with _lock(sid):
            if not _job_active(is_current, cancel):
                if is_current is None or is_current():
                    project = load(root, sid)
                    project["stage"] = "cancelled"
                    save(root, sid, project)
                return
            project = load(root, sid)
            candidates, numbers, unlocated, scan_stats = _suggestions(
                doc, project["profile"], project["terms"], project.get("numbers"),
                project["pages"], project.get("policy_id", Policy.PRESERVE_TRANSACTION),
                include_stats=True, rules_snapshot=_rules_snapshot(root, sid, project))
            _preserve_review_decisions(candidates, unlocated, project)
            project["candidates"], project["numbers"], project["unlocated_candidates"] = candidates, numbers, unlocated
            _register_policy_types(project)
            _auto_disposition(project)
            project["scan_stats"] = scan_stats
            project["english_dominant"] = D.is_english_dominant(doc.text)
            project["stage"] = "review"
            save(root, sid, project)
    except Exception as exc:
        if not _job_active(is_current, cancel):
            with _lock(sid):
                if is_current is None or is_current():
                    project = load(root, sid)
                    project["stage"] = "cancelled"
                    save(root, sid, project)
            return
        with _lock(sid):
            project = load(root, sid)
            project["stage"] = "failed"
            project["error"] = str(exc)[:300]
            save(root, sid, project)
    finally:
        if pdf is not None:
            pdf.close()


def public(project):
    """API view is local-only, but avoid exposing private paths."""
    result = {k: v for k, v in project.items() if k not in ("sha256", "numbers", "undo")}
    result["review_evaluation"] = evaluate_review(project)
    return result


def _invalidate_output(root, sid, project):
    # A changed review must not leave an outdated outward copy in History.
    (paths(root, sid)[0] / "out" / "脱敏文书-001.pdf").unlink(missing_ok=True)
    project["output"] = ""
    if project["stage"] == "exported":
        project["stage"] = "review"


def _preserve_review_decisions(candidates, unlocated, prior):
    """仅对身份未变的出现位置保留操作决定；重识别页应先移除旧候选。"""
    old = {x["id"]: x for x in prior.get("candidates", [])}
    def position_key(item):
        boxes = item.get("bboxes") or ([item["bbox"]] if item.get("bbox") else [])
        return (item.get("page"), item.get("type"), item.get("source"),
                _candidate_value_key(item.get("value"), item.get("type")),
                tuple(tuple(round(v, 3) for v in box) for box in boxes))
    positions = {}
    for previous in old.values():
        if previous.get("bbox") or previous.get("bboxes"):
            positions.setdefault(position_key(previous), []).append(previous)
    for item in candidates:
        previous = old.get(item["id"])
        if (previous is not None and (item.get("bbox") or item.get("bboxes")) and
                position_key(previous) != position_key(item)):
            previous = None
        if previous is None:
            matches = positions.get(position_key(item), [])
            if len(matches) == 1:
                previous = matches[0]
        if previous is not None and previous.get("user_choice") in ("keep", "redact"):
            item["user_choice"] = previous["user_choice"]
            if item["user_choice"] == "keep":
                item["selected"] = False
            else:
                item["selected"] = True
        elif (previous is not None and "type_defaults" not in prior and
              previous.get("resolution") in ("keep", "redact")):
            if previous["resolution"] == "keep":
                item["selected"] = False
                item["resolution"] = "keep"
            else:
                # 选中状态对 box-replace 同样有效，重扫后按原样保留。
                item["selected"] = True
                item["resolution"] = "redact"
    old_unlocated = {x["id"]: x for x in prior.get("unlocated_candidates", [])}
    for item in unlocated:
        previous = old_unlocated.get(item["id"], {})
        for key in ("status", "region_id", "user_choice"):
            if key in previous:
                item[key] = previous[key]


def add_term(root, sid, term):
    scope = term.get("scope", "document") if isinstance(term, dict) else "document"
    term = dict(R.validate_term(term), scope=scope)
    with _lock(sid):
        p = load(root, sid)
        if p["stage"] not in ("review", "exported"):
            raise ValueError("请等待页面处理完成")
        terms = [x for x in p["terms"] if x["id"] != term["id"]] + [term]
        if len(terms) > 100:
            raise ValueError("每份文书最多 100 个自选字段")
        doc = _cached_document(root, sid, p)
        new, numbers, unlocated, scan_stats = _suggestions(
            doc, p["profile"], terms, p.get("numbers"), p["pages"], p.get("policy_id"),
            include_stats=True, rules_snapshot=_rules_snapshot(root, sid, p))
        _preserve_review_decisions(new, unlocated, p)
        p["terms"] = terms
        p["candidates"] = new
        _register_policy_types(p)
        p["unlocated_candidates"] = unlocated
        p["numbers"] = numbers
        p["scan_stats"] = scan_stats
        _auto_disposition(p)
        for page in p["pages"]:
            page["reviewed"] = False
            page["revision"] += 1
        p["revision"] += 1
        _normalize_review(p)
        _invalidate_output(root, sid, p)
        save(root, sid, p)
        return public(p)


def _cached_document(root, sid, project):
    blocks = []
    for page in project["pages"]:
        cache = _blocks_file(root, sid, page["page"])
        blocks.extend(_deserialize_blocks(json.loads(cache.read_text(encoding="utf-8"))))
    return D.Document(source=str(original(root, sid, project)), file_type="pdf",
                      blocks=blocks, sha256=project["sha256"])


def sync_case(root, sid, terms, numbers):
    with _lock(sid):
        p = load(root, sid)
        if p["stage"] not in ("review", "exported"):
            return p
        doc = _cached_document(root, sid, p)
        merged = [dict(x, scope="case") for x in terms]
        merged += [x for x in p["terms"] if x.get("scope") != "case"]
        candidates, rows, unlocated, scan_stats = _suggestions(
            doc, p["profile"], merged, numbers, p["pages"], p.get("policy_id"),
            include_stats=True, rules_snapshot=_rules_snapshot(root, sid, p))
        _preserve_review_decisions(candidates, unlocated, p)
        changed = (p["terms"] != merged or p["candidates"] != candidates or
                   p.get("unlocated_candidates", []) != unlocated)
        p["terms"] = merged
        p["candidates"] = candidates
        _register_policy_types(p)
        p["unlocated_candidates"] = unlocated
        p["numbers"] = rows
        p["scan_stats"] = scan_stats
        _auto_disposition(p)
        p["case_rules_pending"] = False
        if changed:
            for page in p["pages"]:
                page["reviewed"] = False
                page["revision"] += 1
            p["revision"] += 1
            _invalidate_output(root, sid, p)
        save(root, sid, p)
        return p


def mark_case_pending(root, case_name, except_sid):
    for candidate in Path(root).iterdir():
        sid = candidate.name
        if sid == except_sid or not re.fullmatch(r"[0-9a-f]{12}", sid):
            continue
        if not (candidate / "pdf-project.json").is_file():
            continue
        with _lock(sid):
            try:
                p = load(root, sid)
                if p["case_name"] == case_name:
                    p["case_rules_pending"] = True
                    save(root, sid, p)
            except Exception:
                continue


def control(root, sid, action):
    with _lock(sid):
        p = load(root, sid)
        if action == "cancel" and p["stage"] == "processing":
            p["cancel"] = True
        elif action == "retry" and p["stage"] in ("failed", "cancelled"):
            p["cancel"] = False
            p["stage"] = "processing"
            p["error"] = ""
        else:
            raise ValueError("当前状态不能执行此操作")
        save(root, sid, p)
        return public(p)


def update(root, sid, req):
    with _lock(sid):
        p = load(root, sid)
        # 仅扫描运行中禁止编辑；失败/取消后仍可调整已就绪页。
        if p["stage"] == "processing":
            raise ValueError("请等待页面处理完成")
        if req.get("revision") != p["revision"]:
            raise ValueError("页面已更新，请刷新后再操作")
        action = req.get("action")
        project_actions = {"type-default-toggle", "type-default-reset", "all-keep", "same-value-choice"}
        page_no = req.get("page")
        if action in project_actions:
            page = None
        else:
            if not isinstance(page_no, int) or not 1 <= page_no <= len(p["pages"]):
                raise ValueError("页码无效")
            page = p["pages"][page_no - 1]
        snapshot = None
        if action == "ocr-review":
            if page is None or page["stage"] != "ready" or not isinstance(req.get("checked"), bool):
                raise ValueError("OCR 核对状态无效，请等待本页识别完成")
            page["ocr_checked"] = req["checked"]
            # Review metadata does not change content, candidate decisions or export gates.
            save(root, sid, p)
            return public(p)
        if action in ("same-value-choice", "candidate", "type-toggle", "type-default-toggle",
                      "type-default-reset", "all-keep", "region-add", "region-update",
                      "region-delete", "unlocated-keep", "coverage-bind", "region-from-candidates", "candidates-keep"):
            snapshot = {"candidates": json.loads(json.dumps(p["candidates"])),
                        "regions": json.loads(json.dumps(p["regions"])),
                        "unlocated_candidates": json.loads(json.dumps(
                            p.get("unlocated_candidates", []))),
                        "reviewed": [x["reviewed"] for x in p["pages"]],
                        "coverage_links": json.loads(json.dumps(p.get("coverage_links", []))),
                        "type_defaults": json.loads(json.dumps(p.get("type_defaults"))),
                        "type_choices": json.loads(json.dumps(p.get("type_choices", {}))),
                        "has_type_defaults": "type_defaults" in p}
        if action in project_actions or action in ("candidate", "type-toggle"):
            _migrate_legacy_type_state(p)
        if action == "undo":
            history = p.get("undo", [])
            if not history:
                raise ValueError("没有可撤销的更改")
            prior = history.pop()
            p["candidates"] = prior["candidates"]
            p["regions"] = prior["regions"]
            p["coverage_links"] = prior.get("coverage_links", [])
            p["unlocated_candidates"] = prior.get("unlocated_candidates", [])
            p["type_choices"] = prior.get("type_choices", {})
            if prior.get("has_type_defaults", "type_defaults" in prior):
                p["type_defaults"] = prior.get("type_defaults") or {}
            else:
                p.pop("type_defaults", None)
            for state, reviewed in zip(p["pages"], prior["reviewed"]):
                state["reviewed"] = reviewed
        elif action == "type-default-toggle":
            type_id = req.get("type")
            enabled = req.get("enabled")
            valid_types = {item.get("type") for item in
                           p.get("candidates", []) + p.get("unlocated_candidates", [])}
            valid_types.update(DEFAULT_TYPE_DEFAULTS)
            if type_id not in valid_types or not isinstance(enabled, bool):
                raise ValueError("项目类型默认设置无效")
            p.setdefault("type_defaults", {})[type_id] = enabled
            p.setdefault("type_choices", {})[type_id] = enabled
        elif action == "type-default-reset":
            type_id = req.get("type")
            valid_types = {item.get("type") for item in
                           p.get("candidates", []) + p.get("unlocated_candidates", [])}
            valid_types.update(DEFAULT_TYPE_DEFAULTS)
            if type_id not in valid_types:
                raise ValueError("项目类型无效")
            p.setdefault("type_defaults", {})[type_id] = _default_type_enabled(type_id)
            p.setdefault("type_choices", {}).pop(type_id, None)
            for item in p.get("candidates", []) + p.get("unlocated_candidates", []):
                if item.get("type") == type_id:
                    item.pop("user_choice", None)
                    if item.get("status") == "keep":
                        item["status"] = "pending"
        elif action == "all-keep":
            type_ids = {item.get("type") for key in
                        ("candidates", "unlocated_candidates")
                        for item in p.get(key, []) if item.get("type")}
            type_ids.update(DEFAULT_TYPE_DEFAULTS)
            p["type_defaults"] = {type_id: False for type_id in type_ids}
            p["type_choices"] = {type_id: False for type_id in type_ids}
            for item in p.get("candidates", []) + p.get("unlocated_candidates", []):
                if item.get("user_choice") == "redact":
                    item.pop("user_choice", None)
        elif action == "review":
            page["reviewed"] = True
            # 识别失败的页必须由用户显式勾选「我已检查该页预览，确认无未处理的敏感信息」才放行导出。
            if req.get("manual_confirm") is True:
                page["manual_confirm"] = True
            elif req.get("manual_confirm") is False:
                page["manual_confirm"] = False
        elif action == "same-value-choice":
            type_id, value, selected = req.get("type"), req.get("value"), req.get("selected")
            if not isinstance(type_id, str) or not isinstance(value, str) or not isinstance(selected, bool):
                raise ValueError("同值选择无效")
            states = {(row["candidate_ref"]["collection"], row["candidate_ref"]["id"]): row["state"]
                      for row in evaluate_review(p)["states"]}
            matches = [(collection, item) for collection in ("candidates", "unlocated_candidates")
                       for item in p.get(collection, []) if item.get("type") == type_id and item.get("value") == value]
            if not matches:
                raise ValueError("未找到该类型下的相同文本")
            if any(states.get((collection, item["id"])) in ("covered", "manual-covered")
                   for collection, item in matches):
                raise ValueError("该文本还有手工遮盖，请先在原页处理遮盖区域")
            if selected and any(collection == "unlocated_candidates" or
                    _candidate_render_plan(item, p["pages"][item["page"] - 1])["mode"] == "none"
                    for collection, item in matches):
                raise ValueError("部分位置无法自动处理，请逐处定位并框选")
            for collection, item in matches:
                item.update(user_choice="redact" if selected else "keep")
                if collection == "candidates":
                    item.update(selected=selected, resolution="redact" if selected else "keep")
                else:
                    item["status"] = "keep"
                item.pop("auto_applied", None)
                if isinstance(item.get("page"), int):
                    p["pages"][item["page"] - 1]["reviewed"] = False
        elif action == "candidate":
            item = next((x for x in p["candidates"] if x["id"] == req.get("id") and x["page"] == page_no), None)
            if item is None or not isinstance(req.get("selected"), bool):
                raise ValueError("替换项无效")
            if req["selected"] and _candidate_render_plan(item, page)["mode"] == "none":
                raise ValueError("该项缺少有效坐标，请在原页框选遮盖或选择保留")
            item["user_choice"] = "redact" if req["selected"] else "keep"
            item["selected"] = req["selected"]
            item["resolution"] = "redact" if req["selected"] else "keep"
            item.pop("auto_applied", None)
            page["reviewed"] = False
        elif action == "type-toggle":
            label = req.get("label")
            items = [x for x in p["candidates"] if x["page"] == page_no and x["label"] == label]
            if not items or not isinstance(label, str) or not isinstance(req.get("selected"), bool):
                raise ValueError("类型开关无效")
            # 逐项按渲染能力应用；缺有效坐标的项保持未选，不整组拒绝。
            pages_by_no = {x.get("page"): x for x in p["pages"]}
            for item in items:
                if req["selected"] and _candidate_render_plan(item, pages_by_no.get(page_no))["mode"] == "none":
                    continue
                item["user_choice"] = "redact" if req["selected"] else "keep"
                item["selected"] = req["selected"]
                if req["selected"]:
                    item["resolution"] = "redact"
                else:
                    item.pop("resolution", None)
                item.pop("auto_applied", None)
            page["reviewed"] = False
        elif action == "coverage-bind":
            bind_coverage(p, req.get("candidate_refs"), req.get("region_ids"), page_no, req.get("coverage_confirmed"))
            page["reviewed"] = False
        elif action == "candidates-keep":
            refs = req.get("candidate_refs")
            if not isinstance(refs, list) or not refs or len(refs) > 500:
                raise ValueError("请选择需要保留原文的位置")
            items = [(ref, _review_candidate(p, ref)) for ref in refs]
            if any(item.get("page") not in (None, page_no) for _, item in items):
                raise ValueError("请仅选择当前页的位置")
            for ref, item in items:
                if ref["collection"] == "candidates":
                    item.update(selected=False, user_choice="keep", resolution="keep")
                else:
                    item.update(status="keep", user_choice="keep")
                p["coverage_links"] = [link for link in p.get("coverage_links", []) if link["candidate_ref"] != ref]
            page["reviewed"] = False
        elif action == "region-from-candidates":
            refs = req.get("candidate_refs")
            if not isinstance(refs, list) or not refs or len(refs) > 500:
                raise ValueError("请选择本页需要遮盖的候选")
            prepared, seen = [], set()
            for ref in refs:
                item = _review_candidate(p, ref)
                if item.get("page") != page_no:
                    raise ValueError("请仅选择本页已有坐标的候选")
                boxes = item.get("bboxes") or ([item["bbox"]] if item.get("bbox") else [])
                if not boxes or any(not _valid_review_box(b, page) for b in boxes):
                    raise ValueError("候选坐标缺失或越界，请手工定位")
                for box in boxes:
                    if tuple(box) not in seen:
                        prepared.append({"id": uuid.uuid4().hex[:16], "page": page_no, "bbox": list(box),
                                         "requires_confirmation": True, "candidate_ref": dict(ref)})
                        seen.add(tuple(box))
            p["regions"].extend(prepared)
            # 一键遮盖即绑定覆盖关系，无需二次确认按钮。
            region_ids = [r["id"] for r in prepared]
            if region_ids:
                bind_coverage(p, refs, region_ids, page_no, True)
            page["reviewed"] = False
        elif action == "unlocated-keep":
            item = next((x for x in p.get("unlocated_candidates", [])
                         if x["id"] == req.get("id")), None)
            if item is None or item.get("status", "pending") != "pending":
                raise ValueError("待定位项无效或已处理")
            item["status"] = "keep"
            item["user_choice"] = "keep"
            page["reviewed"] = False
        elif action in ("region-add", "region-update"):
            box = req.get("bbox")
            if not isinstance(box, list) or len(box) != 4 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in box):
                raise ValueError("遮盖坐标无效")
            x0, y0, x1, y1 = box
            if not (0 <= x0 < x1 <= page["width"] and 0 <= y0 < y1 <= page["height"]):
                raise ValueError("遮盖区域超出页面")
            if action == "region-add":
                region = {"id": uuid.uuid4().hex[:16], "page": page_no, "bbox": box}
                resolves_id = req.get("resolves_id")
                if resolves_id:
                    candidate = next((x for x in p.get("unlocated_candidates", [])
                                      if x["id"] == resolves_id), None)
                    if (candidate is None or candidate.get("status", "pending") != "pending" or
                            (candidate.get("page") is not None and
                             candidate["page"] != page_no)):
                        raise ValueError("待定位项无效，请刷新后重试")
                    region["resolves_id"] = candidate["id"]
                    candidate["status"] = "manual-covered"
                    candidate["region_id"] = region["id"]
                p["regions"].append(region)
                if req.get("candidate_ref"):
                    bind_coverage(p, [req["candidate_ref"]], [region["id"]], page_no, True)
                if resolves_id:
                    bind_coverage(p, [{"collection": "unlocated_candidates", "id": resolves_id}],
                                  [region["id"]], page_no, True)
            else:
                item = next((x for x in p["regions"] if x["id"] == req.get("id") and x["page"] == page_no), None)
                if item is None:
                    raise ValueError("遮盖区域不存在")
                item["bbox"] = box
                if item.get("resolves_id"):
                    resolves_id = item["resolves_id"]
                    candidate = next((x for x in p.get("unlocated_candidates", [])
                                      if x["id"] == resolves_id), None)
                    if candidate and candidate.get("status") == "manual-covered":
                        candidate["status"] = "pending"
                        candidate.pop("region_id", None)
                    p["coverage_links"] = [link for link in p.get("coverage_links", [])
                                           if link.get("candidate_ref") != {
                                               "collection": "unlocated_candidates", "id": resolves_id}]
            page["reviewed"] = False
        elif action == "region-delete":
            before = len(p["regions"])
            deleted = [x for x in p["regions"]
                       if x["id"] == req.get("id") and x["page"] == page_no]
            p["regions"] = [x for x in p["regions"] if not (x["id"] == req.get("id") and x["page"] == page_no)]
            if before == len(p["regions"]):
                raise ValueError("遮盖区域不存在")
            for region in deleted:
                resolves_id = region.get("resolves_id")
                if resolves_id:
                    candidate = next((x for x in p.get("unlocated_candidates", [])
                                      if x["id"] == resolves_id), None)
                    if candidate:
                        candidate["status"] = "pending"
                        candidate.pop("region_id", None)
            page["reviewed"] = False
        elif action == "retry-page":
            page["stage"] = "pending"
            page["ocr"] = "pending"
            page["ocr_supplement"] = "pending"
            page["force_ocr"] = True
            page["error"] = ""
            page["reviewed"] = False
            _blocks_file(root, sid, page_no).unlink(missing_ok=True)
            p["candidates"] = [x for x in p["candidates"] if x["page"] != page_no]
            p["unlocated_candidates"] = [x for x in p.get("unlocated_candidates", [])
                                         if x.get("page") not in (None, page_no)]
            p["undo"] = []
            p["stage"] = "processing"
            p["done"] = sum(x["stage"] == "ready" for x in p["pages"])
        else:
            raise ValueError("不支持的操作")
        if snapshot is not None:
            p.setdefault("undo", []).append(snapshot)
            p["undo"] = p["undo"][-10:]
        if page is None:
            for state in p["pages"]:
                state["content_revision"] = state.get("content_revision", 0) + 1
                state["reviewed"] = False
                state["revision"] += 1
        elif action not in ("review", "undo"):
            page["content_revision"] = page.get("content_revision", 0) + 1
        if action == "review":
            page["reviewed_content_revision"] = page.get("content_revision", 0)
        if page is not None:
            page["revision"] += 1
        p["revision"] += 1
        _normalize_review(p)
        _invalidate_output(root, sid, p)
        save(root, sid, p)
        return public(p)


def _clean_box(box, width, height, pad=3):
    x0, y0, x1, y1 = box
    return (max(0, int((x0 - pad) * SCALE)), max(0, int((y0 - pad) * SCALE)),
            min(width, int(math.ceil((x1 + pad) * SCALE))),
            min(height, int(math.ceil((y1 + pad) * SCALE))))


def _font(size=22):
    from PIL import ImageFont
    options = ["/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/STHeiti Light.ttc",
               str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/msyh.ttc"),
               str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/simsun.ttc"),
               "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"]
    for path in options:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    raise RuntimeError("没有可用的中文字体，无法安全绘制代号")


def _layout_placeholder(draw, label, box):
    """最小八点字号；短框缩为类型字母和编号，仍放不下则只遮盖。"""
    x0, y0, x1, y1 = box
    width, height = max(0, x1 - x0 - 4), max(0, y1 - y0 - 2)
    match = re.fullmatch(r"\[([^#]+)#(\d+)\]", label)
    choices = [label]
    if match:
        aliases = {"组织机构名称": "机构", "自然人姓名": "姓名", "身份证号": "证件",
                   "联系电话": "电话", "电子邮箱": "邮箱", "银行账号": "账号"}
        choices.append(f"[{aliases.get(match.group(1), match.group(1)[:2])}#{match.group(2)}]")
        codes = {"组织机构名称": "O", "自然人姓名": "P", "电子邮箱": "E",
                 "联系电话": "T", "国际电话号码": "T", "银行账号": "B"}
        if match.group(1) in codes:
            choices.append(f"{codes[match.group(1)]}{match.group(2)}")
    for candidate in dict.fromkeys(choices):
        for size in range(min(22, int(height)), 15, -1):
            font = _font(size)
            bounds = draw.textbbox((0, 0), candidate, font=font)
            if bounds[2] - bounds[0] <= width and bounds[3] - bounds[1] <= height:
                return candidate, font, (x0 + 2 - bounds[0], y0 + 1 - bounds[1])
    return None


def _redact_image(image, candidates, regions):
    from PIL import Image, ImageDraw
    draw = ImageDraw.Draw(image)
    # Erase all selected text before drawing any replacement. Overlapping hits stay erased.
    replacements, image_boxes = [], []
    for item in candidates:
        if item.get("scope_review_required"):
            continue
        source_boxes = item.get("bboxes") or [item["bbox"]]
        if item.get("erase_bboxes") is not None:
            # Character bounds are half-open; PIL rectangles include their end pixel.
            boxes = [(max(0, math.ceil(b[0] * SCALE)), max(0, math.ceil(b[1] * SCALE)),
                      min(image.width - 1, math.ceil(b[2] * SCALE) - 1),
                      min(image.height - 1, math.ceil(b[3] * SCALE) - 1))
                     for b in item["erase_bboxes"]]
        else:
            boxes = [_clean_box(box, image.width, image.height) for box in source_boxes]
        if item.get("source") == "pixel":
            image_boxes.extend(boxes)
            continue
        for box in boxes:
            draw.rectangle(box, fill="white")
        if boxes:
            replacements.append((max(boxes, key=lambda box: (box[2] - box[0]) *
                                     (box[3] - box[1])), item))
    for box, item in replacements:
        x0, y0, x1, y1 = box
        layout = _layout_placeholder(draw, item["placeholder"], box)
        if layout:
            label, font, position = layout
            draw.text(position, label, fill="black", font=font)
        else:
            draw.rectangle(box, fill="black")
    for box in image_boxes:
        draw.rectangle(box, fill="black")
    for item in regions:
        draw.rectangle(_clean_box(item["bbox"], image.width, image.height, pad=0), fill="black")
    return image


def preview_image(root, sid, page_no):
    """Render the same replacement routine as export over the stored page pixels."""
    from PIL import Image
    import io
    p = load(root, sid)
    if not 1 <= page_no <= len(p["pages"]):
        raise ValueError("页码无效")
    page = paths(root, sid)[0] / "private" / "pages" / f"{page_no:04d}.png"
    with Image.open(page) as source:
        image = source.convert("RGB")
    render_candidates, render_regions = _page_render_items(p, page_no)
    _redact_image(image, render_candidates, render_regions)
    data = io.BytesIO()
    image.save(data, "PNG")
    return data.getvalue()


def _valid_review_box(box, page):
    return (isinstance(box, (list, tuple)) and len(box) == 4 and
            all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in box) and
            0 <= box[0] < box[2] <= page.get("width", 0) and
            0 <= box[1] < box[3] <= page.get("height", 0))


def rectangle_union_covers(target, regions, render_geometry):
    """按实际绘制像素求矩形并集，不以总外接框冒充完整覆盖。"""
    if not _valid_review_box(target, render_geometry):
        return False
    width, height = round(render_geometry["width"] * SCALE), round(render_geometry["height"] * SCALE)
    def pixels(box):
        x0, y0, x1, y1 = _clean_box(box, width, height, pad=0)
        return x0, y0, min(width, x1 + 1), min(height, y1 + 1)
    tx0, ty0, tx1, ty1 = pixels(target)
    rects = []
    for box in regions:
        if _valid_review_box(box, render_geometry):
            x0, y0, x1, y1 = pixels(box)
            rects.append((max(x0, tx0), max(y0, ty0), min(x1, tx1), min(y1, ty1)))
    rects = [r for r in rects if r[0] < r[2] and r[1] < r[3]]
    cuts = sorted({tx0, tx1} | {r[i] for r in rects for i in (0, 2)})
    for left, right in zip(cuts, cuts[1:]):
        top = ty0
        for y0, y1 in sorted((r[1], r[3]) for r in rects if r[0] <= left and r[2] >= right):
            if y0 > top:
                return False
            top = max(top, y1)
        if top < ty1:
            return False
    return bool(rects)


def _coverage_hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def _candidate_snapshot(item):
    return _coverage_hash({k: item.get(k) for k in
                           ("id", "type", "page", "value", "bbox", "bboxes", "source", "geometry")})


def _review_candidate(project, ref):
    if not isinstance(ref, dict) or ref.get("collection") not in ("candidates", "unlocated_candidates"):
        raise ValueError("候选引用无效")
    item = next((x for x in project.get(ref["collection"], []) if x.get("id") == ref.get("id")), None)
    if item is None:
        raise ValueError("候选已变化，请刷新")
    return item


def _link_valid(project, link):
    try:
        item = _review_candidate(project, link["candidate_ref"])
        page = next(x for x in project.get("pages", []) if x.get("page") == link.get("page"))
        regions = [next(x for x in project.get("regions", []) if x.get("id") == rid) for rid in link["region_ids"]]
        if (not regions or link.get("mode") not in ("manual", "auto") or item.get("page") not in (None, page["page"]) or
                any(r.get("page") != page["page"] or not _valid_review_box(r.get("bbox"), page) for r in regions) or
                link.get("candidate_snapshot_sha256") != _candidate_snapshot(item) or
                link.get("region_geometry_sha256") != _coverage_hash([(r["id"], r["bbox"]) for r in regions])):
            return False
        if link["mode"] == "auto":
            boxes = item.get("bboxes") or ([item["bbox"]] if item.get("bbox") else [])
            return bool(boxes) and all(rectangle_union_covers(b, [r["bbox"] for r in regions], page) for b in boxes)
        return True
    except (KeyError, TypeError, ValueError, StopIteration):
        return False


def bind_coverage(project, candidate_refs, region_ids, page, confirmed):
    if confirmed is not True or not isinstance(candidate_refs, list) or not candidate_refs or not region_ids:
        raise ValueError("请查看预览并确认所选区域已完整遮盖对应敏感文字")
    state = next((x for x in project["pages"] if x["page"] == page), None)
    regions = [next((x for x in project["regions"] if x["id"] == rid), None) for rid in region_ids]
    if state is None or any(r is None or r["page"] != page or not _valid_review_box(r.get("bbox"), state) for r in regions):
        raise ValueError("请选择当前页有效的已有遮盖框")
    prepared = []
    for ref in candidate_refs:
        item = _review_candidate(project, ref)
        if item.get("page") not in (None, page):
            raise ValueError("不能关联其他页的敏感位置")
        prepared.append((item, {"candidate_ref": dict(ref), "page": page, "region_ids": list(region_ids),
            "mode": "manual", "candidate_snapshot_sha256": _candidate_snapshot(item),
            "region_geometry_sha256": _coverage_hash([(r["id"], r["bbox"]) for r in regions]),
            "confirmed_revision": project["revision"], "validator_version": 1}))
    for item, link in prepared:
        project["coverage_links"] = [old for old in project.get("coverage_links", [])
                                      if old.get("candidate_ref") != link["candidate_ref"]] + [link]
        if link["candidate_ref"]["collection"] == "candidates":
            item.update(selected=False, resolution="manual-covered")
        else:
            item.update(status="manual-covered")
    project["review_schema"] = 2


def _normalize_review(project):
    project.setdefault("coverage_links", [])
    for collection in ("candidates", "unlocated_candidates"):
        for item in project.get(collection, []):
            if item.get("entity_confidence") is not None:
                item["confidence"] = item["entity_confidence"]
                item["score_semantics"] = "split-v1"
            elif (item.get("score_semantics") != "legacy-composite" and
                  item.get("source") != "ocr"):
                item["entity_confidence"] = item.get("confidence")
                item["score_semantics"] = "split-v1"
            else:
                item["score_semantics"] = "legacy-composite"
            if (item.get("score_semantics") == "split-v1" and
                    item.get("selection_reason") ==
                    "ocr-confidence-below-auto-select-threshold" and
                    item.get("resolution") not in ("keep", "redact", "manual-covered")):
                entity = _entity_confidence(item)
                ocr = _ocr_confidence(item)
                excluded = (item.get("type") == "NUMBER_CANDIDATE" or
                            ("type_defaults" not in project and
                             item.get("policy_excluded")))
                selected = (not excluded and _candidate_replaceable(item) and
                            entity is not None and entity >= ENTITY_AUTO_SELECT_THRESHOLD and
                            (item.get("source") != "ocr" or
                             (ocr is not None and ocr >= OCR_AUTO_SELECT_THRESHOLD)))
                item["selected"] = selected
                if selected:
                    item["selection_reason"] = "selected-by-default"
                elif entity is not None and entity < ENTITY_AUTO_SELECT_THRESHOLD:
                    item["selection_reason"] = "entity-confidence-below-auto-select-threshold"
            item["requires_manual_box"] = _candidate_requires_manual_box(item)
            item["review_reasons"] = _candidate_review_reasons(item)
    if project.get("review_schema") == 2:
        valid = [link for link in project["coverage_links"] if _link_valid(project, link)]
        project["coverage_links"] = valid
        linked = {(x["candidate_ref"]["collection"], x["candidate_ref"]["id"]) for x in valid}
        for collection in ("candidates", "unlocated_candidates"):
            for item in project.get(collection, []):
                if (collection, item.get("id")) not in linked:
                    if collection == "unlocated_candidates" and item.get("status") == "manual-covered":
                        item["status"] = "pending"
                        item.pop("region_id", None)
                    if collection == "candidates" and item.get("resolution") == "manual-covered":
                        item.pop("resolution", None)
        return
    for item in project.get("unlocated_candidates", []):
        if item.get("status") != "manual-covered":
            continue
        region = next((r for r in project.get("regions", []) if r.get("id") == item.get("region_id") and
                       r.get("resolves_id") == item.get("id")), None)
        if region:
            try:
                bind_coverage(project, [{"collection": "unlocated_candidates", "id": item["id"]}],
                              [region["id"]], region["page"], True)
            except ValueError:
                pass
    project["review_schema"] = 2


def evaluate_review(project):
    """同一快照下统一求值。未完成处置属于硬门槛，red_flags供一次确认使用。"""
    pages = {x.get("page"): x for x in project.get("pages", [])}
    valid_links = [x for x in project.get("coverage_links", []) if _link_valid(project, x)]
    linked = {(x["candidate_ref"]["collection"], x["candidate_ref"]["id"]) for x in valid_links}
    confirmed_regions = {rid for x in valid_links for rid in x["region_ids"]}
    states, pending = [], []
    for collection in ("candidates", "unlocated_candidates"):
        for item in project.get(collection, []):
            effective = _effective_candidate_state(project, item)
            reason = _candidate_review_reasons(item)
            plan_mode = "none"
            if collection == "candidates":
                plan_mode = _candidate_render_plan(item, pages.get(item.get("page")))["mode"]
            if effective["state"] == "keep":
                status = "keep"
            elif effective["state"] == "policy-excluded":
                status = "policy-excluded"
            elif (collection, item.get("id")) in linked:
                status = "manual-covered"
            elif effective["state"] == "type-default-keep":
                status = "type-default-keep"
            elif collection == "candidates" and effective["selected"] and plan_mode != "none":
                # 选中且按真实框可绘制即为已处置；box-replace 同样是机器完成。
                status = "redact" if plan_mode == "replace" else "redact-box"
            else:
                boxes = item.get("bboxes") or ([item["bbox"]] if item.get("bbox") else [])
                page = pages.get(item.get("page"))
                regions = [r["bbox"] for r in project.get("regions", []) if r.get("page") == item.get("page") and
                           (not r.get("requires_confirmation") or r["id"] in confirmed_regions)]
                covered = bool(boxes and page) and all(rectangle_union_covers(b, regions, page) for b in boxes)
                if collection == "candidates" and covered:
                    status = "covered"
                elif collection == "candidates" and boxes and page and \
                        all(_valid_review_box(b, page) for b in boxes):
                    # 保留optional状态供页面展示操作，但未明确处置前仍属于待处理。
                    status = "optional"
                    pending.append(item)
                else:
                    status = "pending"
                    if not boxes:
                        reason.append("missing_geometry")
                    elif page is None or any(not _valid_review_box(b, page) for b in boxes):
                        reason.append("invalid_geometry")
                    pending.append(item)
            states.append({"candidate_ref": {"collection": collection, "id": item.get("id")},
                           "page": item.get("page"), "state": status,
                           "state_source": effective["source"],
                           "render_mode": plan_mode if status in ("redact", "redact-box") else None,
                           "can_auto_redact": collection == "candidates" and plan_mode != "none",
                           "auto_applied": item.get("auto_applied") or None,
                           "reason_codes": list(dict.fromkeys(reason))})
    unreviewed = [x.get("page") for x in project.get("pages", []) if not x.get("reviewed")]
    red = []
    if project.get("stage") == "processing":
        red.append({"code": "PDF_STAGE_PROCESSING", "action": "扫描仍在进行，请等待完成后再导出"})
    failed_pages = [x.get("page") for x in project.get("pages", [])
                    if x.get("ocr") == "failed" and not x.get("manual_confirm")]
    if failed_pages:
        red.append({"code": "PDF_OCR_FAILED", "pages": failed_pages,
                    "action": "第 %s 页识别失败，未识别内容将按原文导出" %
                    "、".join(str(n) for n in failed_pages)})
    if project.get("stage") in ("failed", "cancelled"):
        red.append({"code": "PDF_SCAN_STOPPED",
                    "action": "扫描已停止，未完成识别的页面将按原文导出"})
    hard_issues = []
    pixel_failed = [x.get("page") for x in project.get("pages", [])
                    if x.get("pixel_detection") in ("failed", "partial") and not (
                        x.get("manual_confirm") and x.get("reviewed") and
                        x.get("reviewed_content_revision") == x.get("content_revision", 0))]
    if pixel_failed:
        hard_issues.append({"code": "PDF_IMAGE_DETECTION_FAILED", "pages": pixel_failed,
                            "action": "第 %s 页图像检测失败，请重试，或人工补框并明确确认本页已检查" %
                            "、".join(str(n) for n in pixel_failed)})
    if pending:
        _pages = sorted({x.get("page") for x in pending if x.get("page") is not None})
        _note = ("（第" + "、".join(str(n) for n in _pages) + "页）" if _pages else "")
        hard_issues.append({"code": "PDF_DISPOSITION_REQUIRED", "count": len(pending),
                            "pages": _pages,
                            "action": "有 %d 处敏感内容尚未处理%s，处理或明确保留后才能导出" %
                            (len(pending), _note)})
    applied_any = (any(_effective_candidate_state(project, x)["selected"] and
                       _candidate_render_plan(x, pages.get(x.get("page")))["mode"] != "none"
                       for x in project.get("candidates", [])) or project.get("regions"))
    has_findings = bool(project.get("candidates") or project.get("unlocated_candidates"))
    if has_findings and not applied_any:
        red.append({"code": "PDF_ZERO_APPLIED",
                    "action": "本次未应用任何替换或遮盖，导出稿将与原文基本一致"})
    return {"states": states, "pending": pending, "unreviewed": unreviewed,
            "reviewed_pages": len(pages) - len(unreviewed), "total_pages": len(pages),
            "pending_occurrences": len(pending), "revision": project.get("revision"),
            "hard_issues": hard_issues, "soft_ack_required": False,
            "red_flags": red,
            "can_export": project.get("stage") != "processing" and not hard_issues,
            "ready_for_export": project.get("stage") != "processing" and not hard_issues,
            "next_actions": [x["action"] for x in hard_issues + red]}


def _pending_sensitive(project):
    return evaluate_review(project)["pending"]


def _ocr_line_summary(page):
    stats = page.get("ocr_line_stats")
    if not isinstance(stats, dict):
        count = int(page.get("dropped_lines") or 0)
        return ("OCR行未纳入原因未记录（旧项目%d行），请人工检查" % count) if count else ""
    labels = (("empty_text", "文字为空"),
              ("box_count_mismatch", "字符与坐标框数量不符"),
              ("invalid_confidence", "OCR分数无效"),
              ("confidence_unavailable", "OCR分未提供"),
              ("low_confidence", "OCR分低于%.2f" % OCR_LINE_ACCEPT_THRESHOLD))
    rejected = ["%s：%d行" % (label, int(stats.get(key) or 0))
                for key, label in labels if int(stats.get(key) or 0) > 0]
    incomplete = int(stats.get("incomplete_geometry") or 0)
    if incomplete:
        rejected.append("坐标不完整：%d行" % incomplete)
    return "、".join(rejected)


def export_report(root, sid):
    with _lock(sid):
        return _export_report_project(load(root, sid))


def _export_report_project(p):
    """导出前检查。返回 {'hard': [], 'red': [...], 'soft': [...]}（中文条目）。

    硬拦（hard）：未处置候选及技术性错误；扫描运行中由 export() 直接拒绝。
    红档（red）：建议处理后导出；存在红档时导出前一次确认（拍板项1）。
    软提示（soft）：非阻断状态区摘要；导出区不出现坐标/几何诊断与低分提醒（要求4）。
    """
    hard, red, soft = [], [], []
    evaluation = evaluate_review(p)
    hard.extend(issue["action"] for issue in evaluation.get("hard_issues", []))
    red.extend(flag["action"] for flag in evaluation["red_flags"]
               if flag["code"] != "PDF_STAGE_PROCESSING")
    soft.append(
        "自动识别无法穷尽文书中的全部敏感字段，识别结果也可能存在偏差；未识别到的内容将按原文保留。外发前请人工核对导出的文件。")
    soft.append(
        "PDF中的批注及批注人名称可能作为页面内容保留；工具不能单独扫描并脱敏批注人信息，请逐页核对。")
    link_count = int(p.get("link_annotation_count") or 0)
    if p.get("link_annotation_status") == "unknown":
        soft.append("原件链接批注无法完整检查，数量未知；导出仍从页面图像重建并检查可点击链接。请核对页面上的可见信息。")
    if p.get("text_parse_fallback"):
        soft.append("原件文字层解析失败，已改用页面图像识别；请逐页核对文字与手工遮盖。")
    if link_count:
        soft.append("本次导出将移除 %d 个可点击链接；页面印出的可见网址仍须脱敏或遮盖。" % link_count)
    empty = [x["page"] for x in p["pages"] if x.get("ocr") == "empty"]
    if empty:
        soft.append("第 %s 页未识别到文字，请确认确无敏感信息"
                    % "、".join(str(n) for n in empty))
    supplement_incomplete = [x for x in p["pages"]
                             if x.get("ocr_supplement") in ("failed", "empty")]
    if supplement_incomplete:
        page_labels = "、".join(str(x["page"]) for x in supplement_incomplete)
        soft.append("第 %s 页未取得补充OCR结果，请人工检查" % page_labels)
    states = evaluation.get("states") or []
    type_default_kept = sum(1 for row in states if row.get("state") == "type-default-keep")
    user_kept = sum(1 for row in states if row.get("state") == "keep")
    policy_kept = sum(1 for row in states if row.get("state") == "policy-excluded")
    if type_default_kept:
        soft.append("按用户明确选择的项目类型保留 %d 条候选；单处人工选择另行统计" % type_default_kept)
    if user_kept:
        soft.append("用户手动选择保留 %d 条候选" % user_kept)
    if policy_kept:
        soft.append("旧项目策略兼容保留 %d 条候选" % policy_kept)
    if p.get("regions"):
        soft.append("当前保留 %d 处手工遮盖区域；关闭类型或执行“全部不脱敏”不会删除这些区域" %
                    len(p["regions"]))
    below_display = int((p.get("scan_stats") or {}).get("below_display_floor") or 0)
    if below_display:
        by_page = (p.get("scan_stats") or {}).get("below_display_floor_by_page") or []
        page_labels = ["第%d页%d条" % (int(row["page"]), int(row.get("count") or 0))
                       for row in by_page if row.get("page") is not None and
                       int(row.get("count") or 0) > 0]
        location_summary = "、".join(page_labels)
        suffix = "（%s）" % location_summary if location_summary else ""
        soft.append("另有 %d 条低置信命中未列入候选清单%s，请检查对应页面" %
                    (below_display, suffix))
    state_count = lambda state: sum(1 for row in states if row.get("state") == state)
    replaced = state_count("redact")
    boxed = state_count("redact-box")
    covered = state_count("covered") + state_count("manual-covered")
    preserved = (state_count("keep") + state_count("type-default-keep") +
                 state_count("policy-excluded"))
    applied_states = {"redact", "redact-box", "covered", "manual-covered"}
    auto_processed = sum(1 for row in states
                         if row.get("auto_applied") and
                         row.get("state") in {"redact", "redact-box"})
    soft.append("本次处置：替换 %d 处、按框处理 %d 处、人工遮盖 %d 处；机器自动处理 %d 处；另有 %d 处候选保留原文。"
                % (replaced, boxed, covered, auto_processed, preserved))
    soft.append("导出为像素稿，不含文本层与映射文件，不能用工具还原")
    return {"hard": hard, "hard_issues": evaluation.get("hard_issues", []), "red": red, "soft": soft}


class PdfDispositionRequired(ExportFailure):
    """A review decision is required before the PDF can be generated."""

    def __init__(self, issue):
        image_failed = issue["code"] == "PDF_IMAGE_DETECTION_FAILED"
        message = ("有页面的图像检测未完成或部分失败。" if image_failed
                   else f"有 {issue['count']} 处敏感内容尚未处理。")
        super().__init__("PDF_DISPOSITION_REQUIRED", message, issue["action"],
                         stage="检查 PDF 复核状态", location={"pages": issue.get("pages", [])})


def export(root, sid, revision=None, confirmed=False):
    with _lock(sid):
        p = load(root, sid)
        _rules_snapshot(root, sid, p)
        # 扫描运行中和存在未处置项时均不导出；失败/取消仍按当前快照走红档确认。
        if p["stage"] == "processing":
            raise ExportFailure("PDF_STAGE_PROCESSING", "PDF 仍在扫描。",
                                "等待页数进度完成，逐页复核后再导出。", stage="检查 PDF 复核状态")
        _report = _export_report_project(p)
        if _report["hard"]:
            raise PdfDispositionRequired(_report["hard_issues"][0])
        if _report["red"] and not confirmed:
            # 红档一次确认（拍板项1）：识别失败页 / 未定位命中 / 扫描停止 / 零处置。
            return {"needs_confirm": True, "red": _report["red"], "notes": _report["soft"]}
        pages_by_no = {x.get("page"): x for x in p["pages"]}
        render_candidates = [x for x in p["candidates"]
                             if _effective_candidate_state(p, x)["selected"] and
                             _candidate_render_plan(x, pages_by_no.get(x.get("page")))["mode"] != "none"]
        try:
            source = original(root, sid, p)
        except (FileNotFoundError, ValueError) as exc:
            raise ExportFailure("PDF_ORIGINAL_UNAVAILABLE", "当前项目无法验证原始 PDF。",
                                "点击「重新关联原件」，选择本项目最初上传的 PDF；无法找到时请重新上传可用原件。",
                                stage="读取原始 PDF") from exc
        except OSError as exc:
            raise file_failure(exc, stage="读取原始 PDF") from exc

        import pypdfium2 as pdfium
        try:
            pdf = pdfium.PdfDocument(str(source))
        except Exception as exc:
            raise ExportFailure("PDF_RENDER_OPEN_FAILED", "原始 PDF 无法进入页面渲染。",
                                "先用 PDF 阅读器确认原件能正常打开；若文书加密或损坏，请取得可读取的副本后重新上传。",
                                stage="重建 PDF 页面") from exc
        images = []
        try:
            pdf.init_forms()
            for i in range(len(pdf)):
                try:
                    page = pdf[i]
                    try:
                        img = page.render(scale=SCALE).to_pil().convert("RGB")
                    finally:
                        page.close()
                    images.append(_redact_image(img,
                        [x for x in render_candidates if x["page"] == i + 1],
                        [x for x in p["regions"] if x["page"] == i + 1]))
                except Exception as exc:
                    font_missing = "没有可用的中文字体" in str(exc)
                    reason = "本机缺少可用于绘制代号的中文字体。" if font_missing else "该页无法按当前复核结果重建。"
                    advice = ("检查本机是否可用中文字体，或改用手工遮盖后重新导出。" if font_missing else
                              "定位该页核对原页与遮盖，再重试本页识别；仍失败时请保留原件及页码反馈。")
                    raise ExportFailure("PDF_RENDER_PAGE_FAILED", reason, advice,
                                        stage="重建 PDF 页面", location={"pages": [i + 1]}) from exc
        finally:
            pdf.close()
        if not images:
            raise ExportFailure("PDF_EMPTY_OUTPUT", "没有可生成的页面。",
                                "在 PDF 阅读器核对原件页数，再重新上传。", stage="重建 PDF 页面")

        outdir = paths(root, sid)[0] / "out"
        name = "脱敏文书-001.pdf"
        temp = outdir / "output.tmp.pdf"
        try:
            try:
                outdir.mkdir(exist_ok=True)
                images[0].save(temp, "PDF", save_all=True, append_images=images[1:],
                               resolution=72 * SCALE, title="脱敏文书", author="")
            except OSError as exc:
                raise file_failure(exc, saving=True, stage="保存重建 PDF") from exc
            try:
                links = _count_link_annotations(temp)
            except Exception as exc:
                raise ExportFailure("PDF_LINK_CHECK_FAILED", "生成稿的可点击链接无法校验。",
                                    "重新导出；仍失败时，保留原件并反馈本提示。", stage="校验生成稿") from exc
            if links:
                raise ExportFailure("PDF_LINKS_REMAIN", "PDF 重建后仍检测到可点击链接。",
                                    "保留原件，反馈当前提示以核查页面重建。", stage="校验生成稿")
            try:
                os.replace(temp, outdir / name)
            except OSError as exc:
                raise file_failure(exc, saving=True, stage="保存重建 PDF") from exc
        finally:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
        p["output"] = name
        exported_revision = p["revision"]
        p["last_export"] = {"revision": exported_revision, "pages": len(p["pages"])}
        if p["stage"] in ("review", "exported"):
            p["stage"] = "exported"
        try:
            save(root, sid, p)
            review_history.append(root, sid, review_history.pdf(p, evaluate_review(p)), outdir / name)
        except (OSError, ValueError) as exc:
            raise ExportFailure("PDF_EXPORT_HISTORY_WRITE_FAILED", "PDF 已生成，项目状态或当次选项未能完整保存。",
                                "从历史项目尝试下载生成稿。确认项目目录可写后再重试。",
                                stage="保存 PDF 项目记录") from exc
        return {"name": name, "exported_revision": exported_revision, "notes": _report["soft"]}
