"""가림 함수: 규칙 읽기와 글 가리기.

- 규칙은 규칙/가림규칙.json 에서 읽는다 (코드에 정규식을 박아 넣지 않는다).
- 규칙은 위에서부터 차례로 적용하고, 이미 가린 글자 범위는 다시 건드리지 않는다.
- 가리는 방식: partial(일부 가림) / pseudo(가명) / label(전부 가림).
- 가명 대응표(PseudoBook)는 메모리에만 있고 어디에도 저장하지 않는다.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

MODES = ("partial", "pseudo", "label")
MODE_NAMES = {"partial": "일부 가림", "pseudo": "가명", "label": "전부 가림"}
_MODE_ALIASES = {
    "partial": "partial", "일부": "partial", "일부 가림": "partial", "일부가림": "partial",
    "pseudo": "pseudo", "가명": "pseudo",
    "label": "label", "전부": "label", "전부 가림": "label", "전부가림": "label",
}

# 규칙 파일에 '직급'이 없을 때 쓰는 기본 직급 (이름 열에서 '홍길동 부장'의 직급을 남기는 데 씀)
DEFAULT_TITLES = ["사원", "주임", "대리", "과장", "차장", "부장", "팀장", "실장", "본부장",
                  "이사", "상무", "전무", "사장", "대표", "선임", "책임", "수석", "씨", "님"]

# 항목 종류 → 이름표·가명 앞말
KIND_LABELS = {
    "rrn": "주민등록번호", "phone": "전화번호", "email": "이메일", "card": "카드번호",
    "account": "계좌번호", "passport": "여권번호", "name": "이름", "empno": "사번",
}
# 규칙 이름이나 열 이름에 이 글자가 들어 있으면 그 종류로 본다 (앞에서부터 먼저 맞는 것)
_KIND_HINTS = [
    ("rrn", ("주민", "외국인")),
    ("phone", ("전화", "휴대", "연락처", "핸드폰", "팩스")),
    ("email", ("이메일", "메일", "email", "e-mail")),
    ("card", ("카드",)),
    ("account", ("계좌",)),
    ("passport", ("여권",)),
    ("empno", ("사번", "직원번호", "사원번호")),
    ("name", ("이름", "성명", "담당자", "작성자", "참석자", "신청자", "고객명", "name")),
]


class RuleFileError(Exception):
    """규칙 파일을 쓸 수 없을 때 (없음, JSON 깨짐, 형식 오류). 메시지는 한국어."""


def guess_kind(name: str) -> str:
    low = name.lower()
    for kind, hints in _KIND_HINTS:
        if any(h in low for h in hints):
            return kind
    return "other"


def clean_label(name: str) -> str:
    """'이름(직급 앞)' → '이름' 처럼 괄호 설명을 뗀 이름표."""
    return re.sub(r"\s*\(.*?\)\s*", "", name).strip() or name


@dataclass
class Rule:
    name: str
    pattern: str
    regex: re.Pattern
    kind: str


@dataclass
class RuleSet:
    rules: list[Rule]
    mode: str = "partial"
    exceptions: list[str] = field(default_factory=list)
    titles: list[str] = field(default_factory=lambda: list(DEFAULT_TITLES))
    errors: list[tuple[str, str]] = field(default_factory=list)  # (규칙 이름, 한국어 오류)
    path: str = ""

    @property
    def names(self) -> list[str]:
        return [r.name for r in self.rules]


def normalize_mode(value: str | None) -> str:
    if not value:
        return "partial"
    return _MODE_ALIASES.get(str(value).strip().lower(), _MODE_ALIASES.get(str(value).strip(), "partial"))


def load_rules(path: str | Path) -> RuleSet:
    """규칙 파일을 읽는다. 파일 자체를 못 쓰면 RuleFileError,
    정규식 하나가 잘못됐으면 그 규칙만 빼고 errors 에 적는다."""
    p = Path(path)
    if not p.is_file():
        raise RuleFileError(f"규칙 파일을 찾을 수 없어요: {p}")
    try:
        text = p.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise RuleFileError(f"규칙 파일을 UTF-8로 읽을 수 없어요. 메모장에서 'UTF-8'로 다시 저장해 주세요: {p}")
    except OSError as e:
        raise RuleFileError(f"규칙 파일을 열 수 없어요: {p} ({e.strerror or e})")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise RuleFileError(
            f"규칙 파일 형식(JSON)이 잘못됐어요: {e.lineno}번째 줄 {e.colno}번째 글자 근처를 확인해 주세요.\n"
            f"(쉼표 빠짐·따옴표 짝·역슬래시는 \\\\ 로 두 번 쓰기 등)\n파일: {p}")
    if not isinstance(data, dict) or not isinstance(data.get("patterns"), dict):
        raise RuleFileError(f"규칙 파일에 'patterns' 항목(규칙 이름 → 정규식)이 없어요: {p}")

    rules: list[Rule] = []
    errors: list[tuple[str, str]] = []
    for name, pat in data["patterns"].items():
        if not isinstance(pat, str) or not pat:
            errors.append((name, f"'{name}' 규칙의 정규식이 비어 있거나 글자가 아니에요."))
            continue
        try:
            rx = re.compile(pat)
        except re.error as e:
            errors.append((name, f"'{name}' 규칙의 정규식이 잘못됐어요 ({e.pos}번째 글자 근처: {e.msg})."))
            continue
        rules.append(Rule(name, pat, rx, guess_kind(name)))

    extra = [n.strip() for n in data.get("추가_이름", []) or [] if isinstance(n, str) and n.strip()]
    if extra:
        pat = "(?<![가-힣])(?:" + "|".join(re.escape(n) for n in sorted(set(extra), key=len, reverse=True)) + ")"  # 뒤에는 조사(이·님 등)가 붙을 수 있어 막지 않음
        rules.append(Rule("추가 이름", pat, re.compile(pat), "name"))

    exceptions = [x for x in data.get("예외_접두어", []) or [] if isinstance(x, str) and x]
    titles = [x for x in data.get("직급", []) or [] if isinstance(x, str) and x] or list(DEFAULT_TITLES)
    return RuleSet(rules, normalize_mode(data.get("가림방식")), exceptions, titles, errors, str(p))


# ---------------------------------------------------------------- 일부 가림

def _star_chars(s: str, keep) -> str:
    """keep(i, ch) 가 False 인 글자·숫자만 * 로. 구분자(-, ., 공백)는 그대로."""
    out = []
    idx = 0
    for ch in s:
        if ch.isalnum():
            out.append(ch if keep(idx, ch) else "*")
            idx += 1
        else:
            out.append(ch)
    return "".join(out)


def _count_alnum(s: str) -> int:
    return sum(ch.isalnum() for ch in s)


def _groups(s: str) -> list[str]:
    return re.split(r"([-.\s]+)", s)


def mask_name(s: str) -> str:
    s2 = s.strip()
    n = len(s2)
    if n <= 1:
        return "*"
    if n == 2:
        return s2[0] + "*"
    return s2[0] + "*" * (n - 2) + s2[-1]


def mask_phone(s: str) -> str:
    parts = _groups(s)
    digit_parts = [i for i, p in enumerate(parts) if p and p.isdigit()]
    if len(digit_parts) >= 3:  # 010-1234-5678 → 010-****-5678
        for i in digit_parts[1:-1]:
            parts[i] = "*" * len(parts[i])
        return "".join(parts)
    n = _count_alnum(s)  # 01012345678 → 010****5678
    return _star_chars(s, lambda i, c: i < 3 or i >= n - 4)


def mask_email(s: str) -> str:
    if "@" not in s:
        return mask_other(s)
    local, domain = s.split("@", 1)
    keep = 2 if len(local) > 2 else 1
    return local[:keep] + "***@" + domain


def mask_rrn(s: str) -> str:
    # 생년월일 6자리 + 성별 1자리는 남기고 나머지 숫자를 가림
    return _star_chars(s, lambda i, c: i < 7)


def mask_card(s: str) -> str:
    parts = _groups(s)
    digit_parts = [i for i, p in enumerate(parts) if p and p.isalnum()]
    if len(digit_parts) >= 3:
        for i in digit_parts[1:-1]:
            parts[i] = "*" * len(parts[i])
        return "".join(parts)
    n = _count_alnum(s)
    return _star_chars(s, lambda i, c: i < 4 or i >= n - 4)


def mask_account(s: str) -> str:
    # 123-45-678456 → 123-**-***456 : 첫 묶음과 끝 3자리만 남김
    parts = _groups(s)
    first = next((p for p in parts if p and p.isalnum()), "")
    first_len = len(first) if len([p for p in parts if p and p.isalnum()]) > 1 else 3
    n = _count_alnum(s)
    return _star_chars(s, lambda i, c: i < first_len or i >= n - 3)


def mask_empno(s: str) -> str:
    # K3001 → K**01
    n = _count_alnum(s)
    if n <= 3:
        return _star_chars(s, lambda i, c: i == 0)
    return _star_chars(s, lambda i, c: i == 0 or i >= n - 2)


def mask_passport(s: str) -> str:
    # M12345678 → M*****678
    n = _count_alnum(s)
    return _star_chars(s, lambda i, c: i == 0 or i >= n - 3)


def mask_other(s: str) -> str:
    # 알 수 없는 항목: 앞·뒤 1/4 정도만 남김
    n = _count_alnum(s)
    if n <= 2:
        return _star_chars(s, lambda i, c: False)
    k = max(1, math.floor(n / 4))
    return _star_chars(s, lambda i, c: i < k or i >= n - k)


PARTIAL = {
    "name": mask_name, "phone": mask_phone, "email": mask_email, "rrn": mask_rrn,
    "card": mask_card, "account": mask_account, "empno": mask_empno,
    "passport": mask_passport, "other": mask_other,
}


# ---------------------------------------------------------------- 가명

class PseudoBook:
    """같은 값 → 같은 번호. 한 번 실행하는 동안 메모리에만 있다 (저장하지 않음)."""

    def __init__(self):
        self._books: dict[str, dict[str, int]] = {}

    @staticmethod
    def _key(kind: str, value: str) -> str:
        v = value.strip()
        if kind in ("phone", "rrn", "card", "account"):
            v = re.sub(r"[^0-9A-Za-z]", "", v)
        elif kind in ("email", "passport", "empno"):
            v = v.lower()
        elif kind == "name":
            v = re.sub(r"\s+", "", v)
        return v

    def number(self, group: str, kind: str, value: str) -> int:
        book = self._books.setdefault(group, {})
        key = self._key(kind, value)
        if key not in book:
            book[key] = len(book) + 1
        return book[key]

    def count(self, group: str) -> int:
        return len(self._books.get(group, {}))


# ---------------------------------------------------------------- 가리기

@dataclass
class Hit:
    rule: str       # 규칙 이름 또는 '열 지정(이름)'
    after: str      # 가린 뒤 모습 (원래 값은 담지 않는다)


class Masker:
    """규칙 묶음 + 방식 + 가명 번호표를 들고 글/칸을 가린다."""

    def __init__(self, ruleset: RuleSet, mode: str | None = None,
                 enabled: list[str] | None = None, columns: list[str] | None = None,
                 book: PseudoBook | None = None):
        self.ruleset = ruleset
        self.mode = normalize_mode(mode or ruleset.mode)
        if self.mode not in MODES:
            self.mode = "partial"
        on = set(enabled) if enabled is not None else None
        self.rules = [r for r in ruleset.rules if on is None or r.name in on]
        self.columns = [c.strip() for c in (columns or []) if c and c.strip()]
        self.book = book or PseudoBook()
        t = "|".join(re.escape(x) for x in sorted(ruleset.titles, key=len, reverse=True))
        self._name_title = re.compile(rf"^(?P<name>.+?)(?P<sp>\s*)(?P<title>(?:{t}))$") if t else None

    # 한 조각 가리기 --------------------------------------------------
    def _replace(self, value: str, kind: str, label: str) -> str:
        if self.mode == "label":
            return f"[{label}]"
        if self.mode == "pseudo":
            group = KIND_LABELS.get(kind, label)
            return f"{group}-{self.book.number(group, kind, value):02d}"
        return PARTIAL.get(kind, mask_other)(value)

    def _is_exception(self, text: str) -> bool:
        s = text.lstrip()
        return any(s.startswith(p) for p in self.ruleset.exceptions)

    # 글 가리기 --------------------------------------------------------
    def mask_text(self, text: str) -> tuple[str, list[Hit]]:
        """규칙을 순서대로 적용. 앞 규칙이 가린 범위와 겹치는 뒤 규칙 결과는 버린다."""
        if not isinstance(text, str) or not text or self._is_exception(text):
            return text, []
        taken: list[tuple[int, int, str, str]] = []  # (시작, 끝, 바꿀 글, 규칙)
        for rule in self.rules:
            pos = 0
            while pos <= len(text):
                m = rule.regex.search(text, pos)
                if not m:
                    break
                a, b = m.span()
                if a == b:          # 빈 일치는 무시
                    pos = a + 1
                    continue
                if any(a < e and s < b for s, e, _, _ in taken):
                    pos = a + 1     # 이미 가린 부분과 겹침 → 다음 자리부터 다시 찾기
                    continue
                taken.append((a, b, self._replace(m.group(), rule.kind, clean_label(rule.name)), rule.name))
                pos = b
        if not taken:
            return text, []
        taken.sort()
        out, last, hits = [], 0, []
        for s, e, rep, rule in taken:
            out.append(text[last:s])
            out.append(rep)
            last = e
            hits.append(Hit(rule, rep))
        out.append(text[last:])
        return "".join(out), hits

    # 통째로 가릴 열 ------------------------------------------------------
    def is_whole_column(self, column: str | None) -> bool:
        return column is not None and str(column).strip() in self.columns

    def mask_whole(self, value, column: str) -> tuple[object, list[Hit]]:
        """'통째로 가릴 열'의 칸 하나. 이름 열의 '홍길동 부장' → 이름만 가리고 직급은 남김."""
        if value is None:
            return value, []
        text = str(value)
        if not text.strip() or self._is_exception(text):
            return value, []
        col = str(column).strip()
        kind = guess_kind(col)
        label = KIND_LABELS[kind] if kind in ("name", "empno") else col
        rule = f"열 지정({col})"
        lead = text[: len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()):]
        core = text.strip()
        if kind == "name" and self._name_title:
            m = self._name_title.match(core)
            # 띄어쓰기 없이 붙은 경우('홍길동부장')는 이름이 2글자 이상일 때만 직급으로 본다
            if m and m.group("name").strip() and (m.group("sp") or len(m.group("name").strip()) >= 2):
                rep = self._replace(m.group("name").strip(), kind, label)
                after = f"{lead}{rep}{m.group('sp')}{m.group('title')}{trail}"
                return after, [Hit(rule, after)]
        rep = self._replace(core, kind, label)
        after = f"{lead}{rep}{trail}"
        return after, [Hit(rule, after)]

    def mask_cell(self, value, column: str | None = None) -> tuple[object, list[Hit]]:
        """엑셀 칸 하나: 통째로 가릴 열이면 그 방식, 아니면 글자 칸만 규칙 적용 (숫자 칸은 그대로)."""
        if self.is_whole_column(column):
            return self.mask_whole(value, column)
        if isinstance(value, str):
            return self.mask_text(value)
        return value, []
