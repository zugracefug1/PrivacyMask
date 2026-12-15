"""파일 처리: 입력 모으기, 결과 폴더 정하기(원본 보호), 엑셀·텍스트·CSV 가리기.

원본 파일은 읽기만 한다. 가린 사본은 '원래이름_가림.확장자'로 새로 저장한다.
- 파일을 골랐으면: 그 파일 옆 '가림결과/'
- 폴더를 골랐으면: 그 폴더 바깥 '<폴더이름>_가림결과/'
"""
from __future__ import annotations

import csv
import io
import os
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from masker import Masker

SUPPORTED = {".xlsx": "엑셀", ".txt": "텍스트", ".csv": "CSV"}
RESULT_DIR = "가림결과"
SUFFIX = "_가림"
REPORT_NAME = "가림보고서.html"


class InputError(Exception):
    """입력·결과 폴더 문제 (한국어 메시지)."""


@dataclass
class Located:
    file: str        # 화면·보고서에 보일 파일 이름(폴더 기준 상대 경로)
    sheet: str       # 시트 이름 (텍스트는 "")
    cell: str        # A2 / 6행
    rule: str
    after: str       # 가린 뒤 모습 (원래 값은 없음)


@dataclass
class FileResult:
    src: Path
    name: str
    status: str = "ok"          # ok / skip / fail
    message: str = ""
    out: Path | None = None
    hits: list[Located] = field(default_factory=list)


@dataclass
class Job:
    items: list[tuple[Path, str, Path | None]]   # (원본, 보일 이름, 저장할 경로 또는 None=건너뜀)
    skipped: list[FileResult]
    out_dirs: list[Path]
    source_desc: str
    folder: Path | None = None


def _is_inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _out_name(p: Path) -> str:
    return f"{p.stem}{SUFFIX}{p.suffix}"


def _skip_reason(p: Path) -> str | None:
    if p.name.startswith("~$"):
        return "엑셀 임시 파일(~$)이라 건너뜀"
    if p.stem.endswith(SUFFIX):
        return "이미 가린 결과 파일이라 건너뜀"
    if p.suffix.lower() not in SUPPORTED:
        return f"지원하지 않는 형식({p.suffix or '확장자 없음'})이라 건너뜀"
    return None


def plan_job(files: list[str | Path] | None = None, folder: str | Path | None = None,
             out_dir: str | Path | None = None) -> Job:
    """무엇을 어디에 저장할지 정한다. 문제가 있으면 InputError."""
    items, skipped, out_dirs = [], [], []
    if folder:
        root = Path(folder)
        if not root.is_dir():
            raise InputError(f"폴더를 찾을 수 없어요: {root}")
        out = Path(out_dir) if out_dir else root.resolve().parent / f"{root.resolve().name}_{RESULT_DIR}"
        if _is_inside(out, root):
            raise InputError("결과 폴더가 입력 폴더 안에 있으면 원본을 보호할 수 없어요.\n"
                             f"입력 폴더 바깥을 골라 주세요.\n입력: {root}\n결과: {out}")
        out_dirs.append(out)
        for dirpath, dirnames, filenames in os.walk(root):
            # 예전 결과 폴더는 들어가지 않는다
            dirnames[:] = sorted(d for d in dirnames if d != RESULT_DIR and not d.endswith("_" + RESULT_DIR))
            for fn in sorted(filenames):
                p = Path(dirpath) / fn
                rel = p.relative_to(root).as_posix()
                why = _skip_reason(p)
                if why:
                    skipped.append(FileResult(p, rel, "skip", why))
                else:
                    items.append((p, rel, out / Path(rel).parent / _out_name(p)))
        desc = f"폴더: {root}"
        if not items and not skipped:
            raise InputError(f"폴더 안에 파일이 없어요: {root}")
        return Job(items, skipped, out_dirs, desc, root)

    if not files:
        raise InputError("가릴 파일이나 폴더를 먼저 골라 주세요.")
    for f in files:
        p = Path(f)
        if not p.is_file():
            skipped.append(FileResult(p, p.name, "fail", "파일을 찾을 수 없어요"))
            continue
        why = _skip_reason(p)
        if why:
            skipped.append(FileResult(p, p.name, "skip", why))
            continue
        out = Path(out_dir) if out_dir else p.parent / RESULT_DIR
        if out.resolve() == p.parent.resolve():
            raise InputError("결과 폴더가 원본 파일과 같은 폴더면 안 돼요. 다른 폴더를 골라 주세요.")
        if out not in out_dirs:
            out_dirs.append(out)
        items.append((p, p.name, out / _out_name(p)))
    if not items and not skipped:
        raise InputError("가릴 파일이 없어요.")
    if not out_dirs:  # 전부 건너뛴 경우에도 보고서는 남긴다
        out_dirs.append(Path(out_dir) if out_dir else Path(files[0]).parent / RESULT_DIR)
    return Job(items, skipped, out_dirs, "파일: " + ", ".join(Path(f).name for f in files))


# ---------------------------------------------------------------- 엑셀

def _locked_msg(name: str, action: str) -> str:
    return f"'{name}' 파일이 엑셀 등에서 열려 있어 {action} 수 없어요. 엑셀을 닫고 다시 해 주세요."


def mask_xlsx(src: Path, dst: Path, name: str, masker: Masker) -> list[Located]:
    wb = load_workbook(src)  # 원본은 읽기만
    hits: list[Located] = []
    for ws in wb.worksheets:
        headers: dict[int, str] = {}
        for c in next(ws.iter_rows(min_row=1, max_row=1), ()):
            if c.value is not None:
                headers[c.column] = str(c.value).strip()
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if v is None or c.data_type == "f":   # 빈 칸·수식은 건드리지 않음
                    continue
                col = headers.get(c.column) if c.row > 1 else None   # 첫 줄(열 이름)은 통째로 가리지 않음
                new, hs = masker.mask_cell(v, col)
                if hs:
                    c.value = new
                    hits += [Located(name, ws.title, c.coordinate, h.rule, h.after) for h in hs]
    dst.parent.mkdir(parents=True, exist_ok=True)
    wb.save(dst)
    return hits


# ---------------------------------------------------------------- 텍스트·CSV

def _decode(raw: bytes) -> tuple[str, str]:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8"), "utf-8-sig"
    for enc in ("utf-8", "cp949"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            pass
    raise ValueError("글자 인코딩을 알 수 없어요 (UTF-8·CP949가 아님)")


def mask_txt(src: Path, dst: Path, name: str, masker: Masker) -> list[Located]:
    text, enc = _decode(src.read_bytes())
    hits, out = [], []
    for i, line in enumerate(text.splitlines(keepends=True), start=1):
        body = line.rstrip("\r\n")
        end = line[len(body):]
        new, hs = masker.mask_text(body)
        out.append(new + end)
        hits += [Located(name, "", f"{i}행", h.rule, h.after) for h in hs]
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes("".join(out).encode(enc))
    return hits


def mask_csv(src: Path, dst: Path, name: str, masker: Masker) -> list[Located]:
    text, enc = _decode(src.read_bytes())
    newline = "\r\n" if "\r\n" in text else "\n"
    rows = list(csv.reader(io.StringIO(text, newline="")))
    headers = [h.strip() for h in rows[0]] if rows else []
    hits = []
    for r, row in enumerate(rows, start=1):
        for ci, v in enumerate(row):
            col = headers[ci] if r > 1 and ci < len(headers) else None
            new, hs = masker.mask_cell(v, col)
            if hs:
                row[ci] = new
                cell = f"{get_column_letter(ci + 1)}{r}"
                hits += [Located(name, "", cell, h.rule, h.after) for h in hs]
    buf = io.StringIO(newline="")
    csv.writer(buf, lineterminator=newline).writerows(rows)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(buf.getvalue().encode(enc))
    return hits


HANDLERS = {".xlsx": mask_xlsx, ".txt": mask_txt, ".csv": mask_csv}


def process_file(src: Path, dst: Path, name: str, masker: Masker) -> FileResult:
    """파일 하나. 어떤 오류도 밖으로 던지지 않고 FileResult(fail)로 돌려준다."""
    res = FileResult(src, name)
    if dst.resolve() == src.resolve():
        res.status, res.message = "fail", "원본과 같은 경로에는 저장하지 않아요"
        return res
    try:
        res.hits = HANDLERS[src.suffix.lower()](src, dst, name, masker)
        res.out = dst
        res.message = f"{len(res.hits)}건 가림"
    except PermissionError as e:
        res.status = "fail"
        locked = Path(e.filename).resolve() if getattr(e, "filename", None) else None
        if locked is not None and locked == dst.resolve():
            res.message = _locked_msg(f"{RESULT_DIR}의 {dst.name}", "저장할")
        else:
            res.message = _locked_msg(name, "읽을")
    except (zipfile.BadZipFile, KeyError) as e:
        res.status, res.message = "fail", "엑셀 파일이 손상됐거나 암호가 걸려 있어 읽을 수 없어요"
    except ValueError as e:
        res.status, res.message = "fail", f"읽을 수 없어요: {e}"
    except OSError as e:
        res.status, res.message = "fail", f"파일을 읽거나 저장할 수 없어요: {e.strerror or e}"
    except Exception as e:  # 마지막 그물: 프로그램이 꺼지지 않게
        res.status, res.message = "fail", f"처리 중 알 수 없는 오류: {type(e).__name__}: {e}"
    return res


@dataclass
class Summary:
    started: datetime
    source_desc: str
    mode: str
    rules: list[str]
    columns: list[str]
    results: list[FileResult]
    out_dirs: list[Path]
    rule_errors: list[tuple[str, str]]
    reports: list[Path] = field(default_factory=list)

    @property
    def total_hits(self) -> int:
        return sum(len(r.hits) for r in self.results)

    def by_status(self, status: str) -> list[FileResult]:
        return [r for r in self.results if r.status == status]


def run_job(job: Job, masker: Masker, progress=None) -> Summary:
    """모든 파일을 처리하고 결과 폴더마다 가림보고서.html을 쓴다."""
    from report import write_report

    say = progress or (lambda msg: None)
    results: list[FileResult] = []
    n = len(job.items)
    for i, (src, name, dst) in enumerate(job.items, start=1):
        say(f"({i}/{n}) {name} 가리는 중…")
        r = process_file(src, dst, name, masker)
        say(f"({i}/{n}) {name}: {'✔ ' + r.message if r.status == 'ok' else '✖ ' + r.message}")
        results.append(r)
    results += job.skipped
    for s in job.skipped:
        say(f"건너뜀: {s.name} — {s.message}")
    summary = Summary(datetime.now(), job.source_desc, masker.mode, [r.name for r in masker.rules],
                      masker.columns, results, job.out_dirs, masker.ruleset.errors)
    for d in job.out_dirs:
        try:
            summary.reports.append(write_report(summary, d))
        except OSError as e:
            say(f"✖ 보고서를 저장할 수 없어요: {d / REPORT_NAME} ({e.strerror or e})")
    say(f"끝! 가림 {summary.total_hits}건 · 완료 {len(summary.by_status('ok'))}개 · "
        f"건너뜀 {len(summary.by_status('skip'))}개 · 실패 {len(summary.by_status('fail'))}개")
    return summary
