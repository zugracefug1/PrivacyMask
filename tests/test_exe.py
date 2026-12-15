"""6단계 시험: 빌드된 exe 자체 확인.
PRIVACYMASK_EXE=dist/PrivacyMask.exe 로 실행하면 test_files·test_answer·test_errors 도 exe 로 돈다."""
import json
import shutil
import subprocess
import zipfile  # noqa: F401
from pathlib import Path

import pytest

from conftest import EXE, ROOT, cells, copy_data

pytestmark = pytest.mark.skipif(not EXE, reason="PRIVACYMASK_EXE 가 없어요 (exe 시험은 빌드 뒤에)")


def portable(tmp_path) -> Path:
    """동료 PC처럼: exe + 옆 규칙 폴더만 있는 새 폴더."""
    d = tmp_path / "동료PC"
    d.mkdir()
    shutil.copy(EXE, d / "PrivacyMask.exe")
    shutil.copytree(Path(EXE).parent / "규칙", d / "규칙")
    return d


def run(exe, *args):
    p = subprocess.run([str(exe), "--cli", *map(str, args)], capture_output=True, timeout=120)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def test_exe_name_and_rules_outside():
    assert Path(EXE).name == "PrivacyMask.exe"
    assert (Path(EXE).parent / "규칙" / "가림규칙.json").is_file()
    raw = Path(EXE).read_bytes()
    for secret in ("가림규칙".encode("utf-8"), b"K3001", "권나래".encode("utf-8"), "가림정답".encode("utf-8")):
        assert secret not in raw, secret     # exe 안에 규칙·데이터·정답이 없다


def test_exe_one_file_default_rules(tmp_path):
    d = portable(tmp_path)
    inp = copy_data(tmp_path)
    code, log = run(d / "PrivacyMask.exe", inp / "교육비환급_신청.xlsx", "--columns", "이름,사번")
    assert code == 0, log
    c = cells(inp / "가림결과" / "교육비환급_신청_가림.xlsx")
    assert c["신청!A2"] == "K**01" and c["신청!B2"] == "김*수" and c["신청!E2"] == "937-**-***666"


def test_exe_folder(tmp_path):
    d = portable(tmp_path)
    inp = copy_data(tmp_path)
    code, log = run(d / "PrivacyMask.exe", inp, "--columns", "이름,담당자,사번")
    assert code == 0, log
    assert "가림 212건" in log


def test_exe_rule_change_applies_without_rebuild(tmp_path):
    d = portable(tmp_path)
    rp = d / "규칙" / "가림규칙.json"
    data = json.loads(rp.read_text(encoding="utf-8"))
    data["patterns"]["로트번호"] = r"HR\d{4}-\d{4}"          # 규칙 하나 추가
    rp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    inp = copy_data(tmp_path)
    code, log = run(d / "PrivacyMask.exe", inp / "회의메모.txt", "--mode", "label")
    assert code == 0, log
    assert "[로트번호]" in (inp / "가림결과" / "회의메모_가림.txt").read_text(encoding="utf-8")


def test_exe_missing_rules_folder(tmp_path):
    d = portable(tmp_path)
    shutil.rmtree(d / "규칙")
    code, log = run(d / "PrivacyMask.exe", copy_data(tmp_path))
    assert code == 1 and "규칙 파일을 찾을 수 없어요" in log


def test_exe_gui_starts(tmp_path):
    d = portable(tmp_path)
    p = subprocess.Popen([str(d / "PrivacyMask.exe")])
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            p.wait(timeout=6)          # 6초 동안 꺼지지 않고 창이 떠 있음
    finally:
        p.kill()
