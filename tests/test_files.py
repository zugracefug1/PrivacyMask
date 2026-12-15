"""2단계 시험: 파일 처리·결과 폴더·원본 보호·보고서."""
import re
from pathlib import Path

from openpyxl import Workbook

from conftest import cells, copy_data, hashes, run_mask

OUT = "입력_가림결과"


def test_folder_mode_makes_copies_and_keeps_originals(tmp_path):
    inp = copy_data(tmp_path)
    before = hashes(inp)
    code, log = run_mask(inp)
    assert code == 0, log
    out = tmp_path / OUT
    names = sorted(p.name for p in out.iterdir())
    assert names == ["가림보고서.html", "고객클레임_접수_가림.xlsx", "교육비환급_신청_가림.xlsx",
                     "협력사_연락처_가림.xlsx", "회의메모_가림.txt"]
    assert hashes(inp) == before            # 원본 그대로
    assert not (inp / "가림결과").exists()   # 입력 폴더 안에 아무것도 안 만듦


def test_file_mode_saves_next_to_file(tmp_path):
    inp = copy_data(tmp_path)
    f1, f2 = inp / "회의메모.txt", inp / "교육비환급_신청.xlsx"
    code, log = run_mask([f1, f2])
    assert code == 0, log
    assert (inp / "가림결과" / "회의메모_가림.txt").is_file()
    assert (inp / "가림결과" / "교육비환급_신청_가림.xlsx").is_file()
    assert (inp / "가림결과" / "가림보고서.html").is_file()


def test_partial_values_in_excel(tmp_path):
    inp = copy_data(tmp_path)
    run_mask(inp)
    c = cells(tmp_path / OUT / "교육비환급_신청_가림.xlsx")
    assert c["신청!A2"] == "K**01" and c["신청!B2"] == "김*수"
    assert c["신청!D2"] == "880407-2******" and c["신청!E2"] == "937-**-***666"
    assert c["신청!F2"] == "4900-****-****-3644"
    assert c["신청!H2"] == 350000 and c["신청!I2"] == "HR2611-0395"   # 숫자·코드는 그대로
    assert c["신청!A1"] == "사번"                                       # 열 이름 그대로
    k = cells(tmp_path / OUT / "고객클레임_접수_가림.xlsx")
    assert k["접수!D2"] == "권*래 부장" and k["접수!E2"] == "010-****-6230" and k["접수!F2"] == "kw***@example.com"


def test_label_mode(tmp_path):
    inp = copy_data(tmp_path)
    run_mask(inp, mode="label")
    k = cells(tmp_path / OUT / "고객클레임_접수_가림.xlsx")
    assert k["접수!D2"] == "[이름] 부장" and k["접수!E2"] == "[휴대전화]"
    memo = (tmp_path / OUT / "회의메모_가림.txt").read_text(encoding="utf-8")
    assert "참석: [이름] 부장, [이름] 과장, [이름] 대리" in memo


def test_pseudo_same_person_same_number_across_files(tmp_path):
    inp = copy_data(tmp_path)
    run_mask(inp, mode="pseudo")
    edu = cells(tmp_path / OUT / "교육비환급_신청_가림.xlsx")
    sup = cells(tmp_path / OUT / "협력사_연락처_가림.xlsx")
    memo = (tmp_path / OUT / "회의메모_가림.txt").read_text(encoding="utf-8")
    # 이영희: 교육비 B3, 협력사 B6, 회의메모 '이영희 대리' → 모두 같은 번호
    n = edu["신청!B3"]
    assert re.fullmatch(r"이름-\d\d", n)
    assert sup["연락처!B6"] == n and f"{n} 대리" in memo
    assert edu["신청!A2"] == "사번-01"
    # 서로 다른 사람은 다른 번호
    assert edu["신청!B2"] != edu["신청!B3"]
    # 대응표 파일이 없다
    assert not [p for p in (tmp_path / OUT).iterdir() if p.suffix not in (".xlsx", ".txt", ".html")]


def test_report_has_no_original_values(tmp_path):
    inp = copy_data(tmp_path)
    for mode in ("partial", "pseudo", "label"):
        run_mask(inp, mode=mode)
        html = (tmp_path / OUT / "가림보고서.html").read_text(encoding="utf-8")
        leaked = []
        for name in ("고객클레임_접수", "교육비환급_신청", "협력사_연락처"):
            a = cells(inp / f"{name}.xlsx")
            b = cells(tmp_path / OUT / f"{name}_가림.xlsx")
            for k, v in a.items():
                if v != b[k] and isinstance(v, str):
                    kept = set(re.findall(r"[\w.@+-]+", str(b[k])))
                    leaked += [t for t in re.findall(r"[\w.@+-]+", v) if len(t) >= 2 and t not in kept and t in html]
        assert not leaked, (mode, leaked[:5])
        assert "원래 값을 적지 않아요" in html


def test_refuse_output_inside_input(tmp_path):
    inp = copy_data(tmp_path)
    code, log = run_mask(inp, extra=["--out", str(inp / "결과")])
    assert code == 1 and "원본을 보호할 수 없어요" in log
    assert not (inp / "결과").exists()


def test_unsupported_and_temp_files_skipped_and_reported(tmp_path):
    inp = copy_data(tmp_path)
    (inp / "안내.docx").write_bytes(b"x")
    (inp / "~$고객클레임_접수.xlsx").write_bytes(b"x")
    (inp / "가림결과").mkdir()
    (inp / "가림결과" / "예전_가림.xlsx").write_bytes(b"x")
    code, log = run_mask(inp)
    assert code == 0, log
    html = (tmp_path / OUT / "가림보고서.html").read_text(encoding="utf-8")
    assert "안내.docx" in html and "지원하지 않는 형식" in html
    assert "~$고객클레임_접수.xlsx" in html
    assert "예전_가림" not in html and not (tmp_path / OUT / "가림결과").exists()


def test_cp949_text_and_csv(tmp_path):
    d = tmp_path / "기타"
    d.mkdir()
    (d / "옛메모.txt").write_bytes("담당 홍길동 과장 010-1234-5678\r\n".encode("cp949"))
    (d / "명단.csv").write_text("이름,연락처,비고\n김철수,010-2222-3333,김철수 대리 확인\n", encoding="utf-8-sig")
    code, log = run_mask(d, columns="이름")
    assert code == 0, log
    out = tmp_path / "기타_가림결과"
    assert (out / "옛메모_가림.txt").read_bytes().decode("cp949") == "담당 홍*동 과장 010-****-5678\r\n"
    assert (out / "명단_가림.csv").read_text(encoding="utf-8-sig") == \
        "이름,연락처,비고\n김*수,010-****-3333,김*수 대리 확인\n"


def test_numeric_and_formula_cells(tmp_path):
    d = tmp_path / "수식"
    d.mkdir()
    wb = Workbook()
    ws = wb.active
    ws.append(["사번", "금액", "합계"])
    ws.append([3001, 1000, "=B2*2"])
    wb.save(d / "표.xlsx")
    code, _ = run_mask(d, columns="사번")
    assert code == 0
    c = cells(tmp_path / "수식_가림결과" / "표_가림.xlsx")
    assert c["Sheet!A2"] == "3*01" and c["Sheet!B2"] == 1000 and c["Sheet!C2"] == "=B2*2"

