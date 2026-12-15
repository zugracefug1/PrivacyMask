"""3단계 시험: 정답/가림정답.md 와 비교.
정답 파일은 이 시험 코드만 읽는다 (프로그램 src/ 는 읽지 않는다).

- 기본 규칙(처음 받은 규칙): 정답이 적어 둔 '맞게 가림'·'오탐'·'놓침'이 그대로 재현되는지 → 기본 규칙의 문제 확인
- 고친 규칙 + 가릴 열(이름·담당자·사번): 정답 212건을 모두 가리고, 오탐 0 · 놓침 0
"""
import re
from collections import Counter
from pathlib import Path

import pytest

from conftest import COLUMNS, DEFAULT_RULES, FIXED_RULES, ROOT, cells, copy_data, run_mask

ANSWER = ROOT / "정답" / "가림정답.md"
OUT = "입력_가림결과"


def parse_answer():
    sections, cur = {}, None
    for line in ANSWER.read_text(encoding="utf-8").splitlines():
        m = re.match(r"##\s*(\d+)\.", line)
        if m:
            cur = int(m.group(1))
            sections[cur] = []
            continue
        if cur and line.startswith("|") and not re.match(r"^\|[\s\-|]+\|$", line):
            sections[cur].append([c.strip() for c in line.strip().strip("|").split("|")])
    for k in sections:            # 첫 줄은 머리글
        sections[k] = sections[k][1:]
    return sections


A = parse_answer() if ANSWER.exists() else None
pytestmark = pytest.mark.skipif(A is None, reason="정답/가림정답.md 가 없어요")


def total(name):
    return next(int(r[1]) for r in A[1] if r[0].startswith(name))


def hits_from_report(html: str) -> list[tuple[str, str, str, str]]:
    """보고서 위치별 목록 → (파일, 시트, 셀, 규칙)."""
    part = html.split("위치별 목록", 1)[1]
    rows = re.findall(r"<tr><td>(.*?)</td><td>(.*?)</td><td>(.*?)</td><td>(.*?)</td><td>.*?</td></tr>", part)
    return rows


def loc(file, sheet, cell):
    return f"{sheet}!{cell}" if sheet else cell


@pytest.fixture(scope="module")
def default_run(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("기본")
    inp = copy_data(tmp)
    code, log = run_mask(inp, rules=DEFAULT_RULES, columns="")
    assert code == 0, log
    return inp, tmp / OUT


@pytest.fixture(scope="module")
def fixed_run(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("고침")
    inp = copy_data(tmp)
    code, log = run_mask(inp, rules=FIXED_RULES, columns=COLUMNS)
    assert code == 0, log
    return inp, tmp / OUT


# ---------------------------------------------------------- 기본 규칙: 문제 재현

def test_default_rules_counts_match_answer(default_run):
    _, out = default_run
    hits = hits_from_report((out / "가림보고서.html").read_text(encoding="utf-8"))
    got = Counter((f, r) for f, _, _, r in hits)
    want = Counter({(f, r): int(n) for f, r, n in A[2]})
    for f, w, r, *_ in A[3]:               # 오탐도 기본 규칙은 가린다
        want[(f, r)] += 1
    assert got == want
    assert len(hits) == total("기본 규칙이 맞게 가림") + total("기본 규칙이 **잘못 가림")


def test_default_rules_false_positives_are_order_numbers(default_run):
    _, out = default_run
    hits = {(f, loc(f, s, c)): r for f, s, c, r in hits_from_report((out / "가림보고서.html").read_text(encoding="utf-8"))}
    for f, where, rule, value, col in A[3]:
        assert hits.get((f, where)) == rule, (f, where)


def test_default_rules_miss_name_and_empno_columns(default_run):
    _, out = default_run
    for f, where, kind, value, col in A[4]:
        c = cells(out / f.replace(".xlsx", "_가림.xlsx"))
        assert c[where] == value, (f, where)   # 기본 규칙만으로는 못 가림


# ---------------------------------------------------------- 고친 규칙 + 가릴 열: 목표 달성

def test_fixed_total_is_answer_total(fixed_run):
    _, out = fixed_run
    hits = hits_from_report((out / "가림보고서.html").read_text(encoding="utf-8"))
    assert len(hits) == total("가려야 할 개인정보") == 212


def test_fixed_no_false_positive(fixed_run):
    inp, out = fixed_run
    for f, where, rule, value, col in A[3]:
        if f.endswith(".xlsx"):
            assert cells(out / f.replace(".xlsx", "_가림.xlsx"))[where] == value, (f, where)
        else:
            n = int(re.match(r"(\d+)", where).group(1))
            line = (out / f.replace(".txt", "_가림.txt")).read_text(encoding="utf-8").splitlines()[n - 1]
            assert value in line, (f, where, line)


def test_fixed_no_miss(fixed_run):
    _, out = fixed_run
    for f, where, kind, value, col in A[4]:
        got = cells(out / f.replace(".xlsx", "_가림.xlsx"))[where]
        assert got != value and value not in str(got), (f, where, got)


def test_fixed_rule_counts(fixed_run):
    """맞게 가린 규칙별 건수는 그대로. 고객클레임 '담당자' 열 이름은 이제 '열 지정(담당자)'로 셈."""
    _, out = fixed_run
    hits = hits_from_report((out / "가림보고서.html").read_text(encoding="utf-8"))
    got = Counter((f, r) for f, _, _, r in hits)
    want = Counter({(f, r): int(n) for f, r, n in A[2]})
    want[("고객클레임_접수.xlsx", "열 지정(담당자)")] = want.pop(("고객클레임_접수.xlsx", "이름(직급 앞)"))
    for f, where, kind, value, col in A[4]:
        want[(f, f"열 지정({col})")] += 1
    assert got == want


def test_fixed_traps_untouched(fixed_run):
    """가리면 안 되는 값(날짜·금액·로트·접수번호·주문번호)."""
    inp, out = fixed_run
    memo = (out / "회의메모_가림.txt").read_text(encoding="utf-8")
    for v in ("2026-12-18", "1,250,000원", "HR2611-0415", "2026-1214-5521", "12/19 10:00"):
        assert v in memo, v
    a = cells(inp / "고객클레임_접수.xlsx")
    b = cells(out / "고객클레임_접수_가림.xlsx")
    for k in a:
        col = k.split("!")[1].rstrip("0123456789")
        if col in ("A", "B", "C", "G", "H"):     # 접수번호·접수일·고객사·주문번호·금액
            assert a[k] == b[k], k
    e1, e2 = cells(inp / "교육비환급_신청.xlsx"), cells(out / "교육비환급_신청_가림.xlsx")
    for k in e1:
        if k.split("!")[1][0] in "CGHI":          # 부서·교육명·교육비·로트
            assert e1[k] == e2[k], k
