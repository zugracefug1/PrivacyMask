"""1단계 시험: 가림 함수 (규칙 읽기, 글 가리기).
기본 규칙 파일(규칙/가림규칙.json)을 그대로 읽어서 시험한다. 정답/ 폴더는 3단계 시험에서만 읽는다."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from masker import (Masker, PseudoBook, RuleFileError, load_rules,  # noqa: E402
                    mask_account, mask_card, mask_email, mask_empno, mask_name,
                    mask_passport, mask_phone, mask_rrn)

RULES = ROOT / "규칙" / "가림규칙.json"


@pytest.fixture(scope="module")
def rs():
    return load_rules(RULES)


# ---- 요청서의 일부 가림 예시 7개 + 여권 -------------------------------------
@pytest.mark.parametrize("fn,src,want", [
    (mask_name, "홍길동", "홍*동"),
    (mask_phone, "010-1234-5678", "010-****-5678"),
    (mask_email, "hong53@example.com", "ho***@example.com"),
    (mask_rrn, "900101-1234567", "900101-1******"),
    (mask_card, "4123-5640-2617-5678", "4123-****-****-5678"),
    (mask_account, "123-45-678456", "123-**-***456"),
    (mask_empno, "K3001", "K**01"),
    (mask_passport, "M12345678", "M*****678"),
    # 그 밖의 모양
    (mask_name, "황보람", "황*람"), (mask_name, "남궁민수", "남**수"), (mask_name, "김철", "김*"),
    (mask_phone, "02-326-6083", "02-***-6083"), (mask_phone, "01012345678", "010****5678"),
    (mask_rrn, "9001011234567", "9001011******"),
])
def test_partial_examples(fn, src, want):
    assert fn(src) == want


# ---- 규칙 읽기 -----------------------------------------------------------
def test_load_rules_order_and_kinds(rs):
    assert rs.names[0] == "주민등록번호" and rs.names[-1] == "이름(직급 앞)"
    kinds = {r.name: r.kind for r in rs.rules}
    assert kinds["외국인·주민번호(붙여쓰기)"] == "rrn"
    assert kinds["일반전화"] == "phone" and kinds["이름(직급 앞)"] == "name"
    assert rs.mode == "partial" and rs.exceptions == ["#가상"] and not rs.errors


def test_missing_rule_file(tmp_path):
    with pytest.raises(RuleFileError, match="찾을 수 없어요"):
        load_rules(tmp_path / "없음.json")


def test_broken_json(tmp_path):
    p = tmp_path / "깨짐.json"
    p.write_text('{"patterns": {"a": "1",}', encoding="utf-8")
    with pytest.raises(RuleFileError, match="줄"):
        load_rules(p)


def test_bad_regex_names_the_rule(tmp_path):
    p = tmp_path / "r.json"
    p.write_text(json.dumps({"patterns": {"좋은규칙": r"\d{3}", "나쁜규칙": r"(\d"}}, ensure_ascii=False), encoding="utf-8")
    r = load_rules(p)
    assert r.names == ["좋은규칙"]
    assert r.errors and r.errors[0][0] == "나쁜규칙" and "나쁜규칙" in r.errors[0][1]


# ---- 글 가리기 (기본 규칙) ---------------------------------------------------
def test_memo_line_partial(rs):
    m = Masker(rs)
    out, hits = m.mask_text("담당 박민수 과장 (010-1696-8971) 에게 회신 요청")
    assert out == "담당 박*수 과장 (010-****-8971) 에게 회신 요청"
    assert [h.rule for h in hits] == ["이름(직급 앞)", "휴대전화"]  # 위치 순서


def test_several_in_one_cell(rs):
    out, hits = Masker(rs).mask_text("회신은 010-3803-8727로 요청. 사진은 kang69@example.com로 보냄")
    assert out == "회신은 010-****-8727로 요청. 사진은 ka***@example.com로 보냄"
    assert len(hits) == 2


def test_order_and_no_overlap(rs):
    # 휴대전화(앞 규칙)가 먼저 가린 범위는 계좌번호(뒤 규칙)가 다시 잡지 않는다
    out, hits = Masker(rs).mask_text("010-1696-8971")
    assert out == "010-****-8971" and [h.rule for h in hits] == ["휴대전화"]


def test_rule_toggle(rs):
    out, hits = Masker(rs, enabled=["이메일"]).mask_text("010-1696-8971 a1@b.com")
    assert out == "010-1696-8971 a***@b.com"  # 휴대전화 꺼짐, 이메일만
    assert [h.rule for h in hits] == ["이메일"]


def test_exception_prefix(rs):
    text = "#가상 홍길동 부장 010-1234-5678"
    assert Masker(rs).mask_text(text) == (text, [])


def test_numbers_untouched(rs):
    assert Masker(rs).mask_cell(6523000, "클레임 금액") == (6523000, [])


def test_label_mode(rs):
    out, _ = Masker(rs, mode="label").mask_text("홍길동 부장 010-1234-5678")
    assert out == "[이름] 부장 [휴대전화]"


def test_original_not_in_hits(rs):
    _, hits = Masker(rs).mask_text("900101-1234567 hong53@example.com")
    for h in hits:
        assert "1234567" not in h.after and "hong53" not in h.after


# ---- 가명 ----------------------------------------------------------------
def test_pseudo_same_value_same_number(rs):
    book = PseudoBook()
    m = Masker(rs, mode="pseudo", columns=["이름", "담당자", "사번"], book=book)
    a, _ = m.mask_text("참석: 홍길동 부장, 김철수 과장")
    b, _ = m.mask_cell("김철수", "이름")          # 다른 열(직급 없음)
    c, _ = m.mask_cell("홍길동 대리", "담당자")    # 또 다른 열, 직급 남김
    d, _ = m.mask_cell("K3001", "사번")
    e, _ = m.mask_cell("K3001", "사번")
    assert a == "참석: 이름-01 부장, 이름-02 과장"
    assert b == "이름-02" and c == "이름-01 대리"
    assert d == e == "사번-01"


def test_pseudo_phone_formats_link(rs):
    m = Masker(rs, mode="pseudo")
    x, _ = m.mask_text("010-1234-5678")
    y, _ = m.mask_text("01012345678")
    assert x == y == "전화번호-01"


# ---- 통째로 가릴 열 ------------------------------------------------------------
def test_whole_column_name_with_title(rs):
    m = Masker(rs, columns=["담당자", "이름", "사번"])
    assert m.mask_cell("권나래 부장", "담당자")[0] == "권*래 부장"
    assert m.mask_cell("권나래", "담당자")[0] == "권*래"
    assert m.mask_cell("김철수", " 이름 ")[0] == "김*수"
    assert m.mask_cell("K3001", "사번")[0] == "K**01"
    assert m.mask_cell(None, "이름") == (None, [])
    assert m.mask_cell("권나래", "담당자")[1][0].rule == "열 지정(담당자)"


def test_whole_column_label(rs):
    m = Masker(rs, mode="label", columns=["담당자", "사번"])
    assert m.mask_cell("홍길동 부장", "담당자")[0] == "[이름] 부장"
    assert m.mask_cell("K3001", "사번")[0] == "[사번]"


def test_extra_names(tmp_path):
    p = tmp_path / "r.json"
    p.write_text(json.dumps({"patterns": {}, "추가_이름": ["윤도현"]}, ensure_ascii=False), encoding="utf-8")
    out, _ = Masker(load_rules(p)).mask_text("윤도현이 보냄, 윤도현님")
    assert out == "윤*현이 보냄, 윤*현님"
