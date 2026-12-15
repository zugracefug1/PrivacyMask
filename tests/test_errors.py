"""5단계 시험: 오류가 나도 꺼지지 않고 한국어로 알려주는지."""
import ctypes
import json
import shutil
from contextlib import contextmanager
from pathlib import Path

import pytest

from conftest import FIXED_RULES, copy_data, run_mask


@contextmanager
def locked(path: Path):
    """엑셀이 파일을 열고 있는 것처럼 다른 프로그램이 못 열게 독점 잠금 (Windows)."""
    k32 = ctypes.windll.kernel32
    k32.CreateFileW.restype = ctypes.c_void_p
    h = k32.CreateFileW(str(path), 0x80000000 | 0x40000000, 0, None, 3, 0x80, None)  # 공유 안 함
    assert h not in (None, ctypes.c_void_p(-1).value), "잠금 실패"
    try:
        yield
    finally:
        k32.CloseHandle(ctypes.c_void_p(h))


def write_rules(tmp_path, text):
    p = tmp_path / "규칙.json"
    p.write_text(text, encoding="utf-8")
    return p


# ---------------------------------------------------------------- 규칙 파일
def test_rules_missing(tmp_path):
    inp = copy_data(tmp_path)
    code, log = run_mask(inp, rules=tmp_path / "없는규칙.json")
    assert code == 1 and "규칙 파일을 찾을 수 없어요" in log and "Traceback" not in log


def test_rules_broken_json(tmp_path):
    inp = copy_data(tmp_path)
    bad = FIXED_RULES.read_text(encoding="utf-8").replace('"이메일":', '"이메일"', 1)   # 콜론 빠짐
    code, log = run_mask(inp, rules=write_rules(tmp_path, bad))
    assert code == 1 and "형식(JSON)이 잘못됐어요" in log and "번째 줄" in log


def test_rules_bad_regex_names_rule_and_continues(tmp_path):
    inp = copy_data(tmp_path)
    data = json.loads(FIXED_RULES.read_text(encoding="utf-8"))
    data["patterns"]["카드번호"] = r"(\d{4}-"     # 괄호 짝이 안 맞음
    code, log = run_mask(inp, rules=write_rules(tmp_path, json.dumps(data, ensure_ascii=False)))
    assert code == 0, log
    assert "'카드번호' 규칙의 정규식이 잘못됐어요" in log and "빼고 진행" in log
    html = (tmp_path / "입력_가림결과" / "가림보고서.html").read_text(encoding="utf-8")
    assert "쓰지 못한 규칙" in html


def test_rules_not_utf8(tmp_path):
    p = tmp_path / "ansi.json"
    p.write_bytes('{"patterns": {"이름": "홍길동"}}'.encode("cp949"))
    code, log = run_mask(copy_data(tmp_path), rules=p)
    assert code == 1 and "UTF-8" in log


def test_rules_without_patterns(tmp_path):
    code, log = run_mask(copy_data(tmp_path), rules=write_rules(tmp_path, '{"규칙": []}'))
    assert code == 1 and "'patterns'" in log


# ---------------------------------------------------------------- 엑셀이 열려 있을 때
def test_source_excel_open(tmp_path):
    inp = copy_data(tmp_path)
    with locked(inp / "고객클레임_접수.xlsx"):
        code, log = run_mask(inp)
    assert code == 1
    assert "'고객클레임_접수.xlsx' 파일이 엑셀 등에서 열려 있어 읽을 수 없어요" in log
    out = tmp_path / "입력_가림결과"
    assert (out / "교육비환급_신청_가림.xlsx").is_file()          # 나머지는 계속 처리
    html = (out / "가림보고서.html").read_text(encoding="utf-8")
    assert "실패" in html and "엑셀을 닫고" in html


def test_output_excel_open(tmp_path):
    inp = copy_data(tmp_path)
    assert run_mask(inp)[0] == 0
    target = tmp_path / "입력_가림결과" / "협력사_연락처_가림.xlsx"
    with locked(target):
        code, log = run_mask(inp)
    assert code == 1 and "협력사_연락처_가림.xlsx' 파일이 엑셀 등에서 열려 있어 저장할 수 없어요" in log


# ---------------------------------------------------------------- 결과 폴더 · 입력
def test_output_inside_input_folder(tmp_path):
    inp = copy_data(tmp_path)
    code, log = run_mask(inp, extra=["--out", str(inp / "하위" / "결과")])
    assert code == 1 and "원본을 보호할 수 없어요" in log


def test_output_same_as_input_folder(tmp_path):
    inp = copy_data(tmp_path)
    code, log = run_mask(inp, extra=["--out", str(inp)])
    assert code == 1 and "원본을 보호할 수 없어요" in log


def test_files_output_same_folder(tmp_path):
    inp = copy_data(tmp_path)
    code, log = run_mask(inp / "회의메모.txt", extra=["--out", str(inp)])
    assert code == 1 and "원본 파일과 같은 폴더" in log


def test_missing_input(tmp_path):
    code, log = run_mask(tmp_path / "없는파일.xlsx")
    assert code == 1 and "찾을 수 없어요" in log and "Traceback" not in log


def test_broken_excel(tmp_path):
    d = tmp_path / "깨짐"
    d.mkdir()
    (d / "망가짐.xlsx").write_bytes(b"not a zip")
    shutil.copy(copy_data(tmp_path) / "회의메모.txt", d)
    code, log = run_mask(d)
    assert code == 1 and "손상됐거나 암호" in log
    assert (tmp_path / "깨짐_가림결과" / "회의메모_가림.txt").is_file()


def test_bad_cli_usage(tmp_path):
    code, log = run_mask(copy_data(tmp_path), mode="unknown")
    assert code == 2 and "사용법이 잘못됐어요" in log


# ---------------------------------------------------------------- 화면
@pytest.fixture
def boxes(monkeypatch):
    import gui
    seen = []
    for name in ("showerror", "showwarning", "showinfo"):
        monkeypatch.setattr(gui.messagebox, name, lambda title, msg, **k: seen.append((title, msg)))
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: True)
    return seen


def test_gui_rule_errors_do_not_crash(tmp_path, boxes):
    import tkinter as tk

    import gui
    root = tk.Tk()
    root.withdraw()
    try:
        app = gui.App(root, rules_path=tmp_path / "없음.json")      # 규칙 파일 없음
        assert app.ruleset is None and "찾을 수 없어요" in boxes[-1][1]
        app.set_folder(copy_data(tmp_path))
        app.start()                                                 # 시작 거부, 안 꺼짐
        assert "규칙 파일을 읽지 못했어요" in boxes[-1][1]
        p = write_rules(tmp_path, json.dumps({"patterns": {"휴대전화": r"01\d-\d{4}-\d{4}", "나쁜": "("}}))
        app.rules_path = p
        app.load_rules()                                            # 다시 읽기 → 나쁜 규칙만 빠짐
        assert list(app.rule_vars) == ["휴대전화"] and "'나쁜' 규칙" in boxes[-1][1]
    finally:
        root.destroy()


def test_gui_no_target_and_inside_output(tmp_path, boxes):
    import tkinter as tk

    import gui
    root = tk.Tk()
    root.withdraw()
    try:
        app = gui.App(root, rules_path=FIXED_RULES)
        app.start()
        assert "먼저 골라 주세요" in boxes[-1][1]
        inp = copy_data(tmp_path)
        app.set_folder(inp)
        app.out_dir = str(inp / "결과")
        app.start()
        assert "원본을 보호할 수 없어요" in boxes[-1][1]
    finally:
        root.destroy()
