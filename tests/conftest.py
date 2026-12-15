"""공통 시험 도구. 데이터/는 읽기만 하고, 늘 임시 폴더에 복사해서 처리한다.
환경변수 PRIVACYMASK_EXE 가 있으면 파이썬 대신 그 exe 의 명령줄 모드로 처리한다 (6단계 exe 시험)."""
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

DATA = ROOT / "데이터"
DEFAULT_RULES = ROOT / "tests" / "fixtures" / "가림규칙_기본.json"   # 처음 받은 기본 규칙 (문제 포함)
FIXED_RULES = ROOT / "규칙" / "가림규칙.json"                         # 3단계에서 고친 규칙
COLUMNS = "이름,담당자,사번"
EXE = os.environ.get("PRIVACYMASK_EXE")


def hashes(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def copy_data(tmp: Path) -> Path:
    dst = tmp / "입력"
    shutil.copytree(DATA, dst, ignore=shutil.ignore_patterns("가림결과"))
    return dst


def run_mask(target, rules=FIXED_RULES, mode="partial", columns=COLUMNS, extra=()):
    """명령줄 모드로 처리. (종료코드, 출력) 을 돌려준다."""
    targets = [str(t) for t in (target if isinstance(target, (list, tuple)) else [target])]
    args = [*targets, "--rules", str(rules), "--mode", mode, "--columns", columns, *extra]
    if EXE:
        p = subprocess.run([EXE, "--cli", *args], capture_output=True, timeout=120)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    import contextlib
    import io
    from cli import run
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            code = run(args)
        except SystemExit as e:
            code = e.code
    return code, buf.getvalue()


def cells(xlsx: Path) -> dict:
    wb = load_workbook(xlsx)
    return {f"{ws.title}!{c.coordinate}": c.value for ws in wb.worksheets for row in ws.iter_rows() for c in row}


@pytest.fixture(scope="session", autouse=True)
def data_untouched():
    """시험 전체가 끝난 뒤 데이터/ 폴더가 한 글자도 안 바뀌었는지 확인."""
    before = hashes(DATA)
    yield
    assert hashes(DATA) == before, "데이터/ 폴더가 바뀌었어요!"
