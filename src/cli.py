"""명령줄 모드: 화면 없이 같은 처리.

PrivacyMask.exe --cli <파일|폴더> [파일 ...] [--mode partial|pseudo|label]
                [--columns "이름,담당자,사번"] [--off "규칙1,규칙2"] [--rules 규칙파일] [--out 결과폴더]
종료코드: 0 = 모두 완료, 1 = 실패한 파일이 있거나 시작할 수 없음, 2 = 사용법 오류
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from apppaths import default_rules_path
from files import InputError, plan_job, run_job
from masker import MODE_NAMES, Masker, RuleFileError, load_rules


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # 영어 대신 한국어로
        self.print_usage(sys.stdout)
        print(f"사용법이 잘못됐어요: {message}")
        raise SystemExit(2)


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="PrivacyMask.exe --cli", description="개인정보 가림 (명령줄 모드)", add_help=True)
    p.add_argument("inputs", nargs="+", help="가릴 파일(여러 개 가능) 또는 폴더 하나")
    p.add_argument("--mode", choices=["partial", "pseudo", "label"], help="partial=일부 가림(기본) pseudo=가명 label=전부 가림")
    p.add_argument("--columns", default="", help='통째로 가릴 열, 쉼표로 (예: "이름,담당자,사번")')
    p.add_argument("--off", default="", help="끌 규칙 이름, 쉼표로")
    p.add_argument("--rules", help="규칙 파일 (기본: exe 옆 규칙/가림규칙.json)")
    p.add_argument("--out", help="결과 폴더 (기본: 파일 옆 가림결과/ 또는 <폴더>_가림결과/)")
    return p


def split_list(text: str) -> list[str]:
    return [x.strip() for x in (text or "").replace("，", ",").split(",") if x.strip()]


def run(argv: list[str]) -> int:
    a = build_parser().parse_args(argv)
    try:
        rs = load_rules(a.rules or default_rules_path())
    except RuleFileError as e:
        print(f"✖ {e}")
        return 1
    for _, msg in rs.errors:
        print(f"⚠ {msg} → 이 규칙은 빼고 진행해요.")
    off = set(split_list(a.off))
    unknown = off - set(rs.names)
    if unknown:
        print(f"⚠ 없는 규칙 이름이라 무시해요: {', '.join(sorted(unknown))}")
    masker = Masker(rs, mode=a.mode, enabled=[n for n in rs.names if n not in off], columns=split_list(a.columns))

    paths = [Path(x) for x in a.inputs]
    dirs = [p for p in paths if p.is_dir()]
    try:
        if dirs:
            if len(paths) > 1:
                print("✖ 폴더는 하나만, 파일과 섞지 않고 넣어 주세요.")
                return 2
            job = plan_job(folder=dirs[0], out_dir=a.out)
        else:
            job = plan_job(files=paths, out_dir=a.out)
    except InputError as e:
        print(f"✖ {e}")
        return 1

    print(f"방식: {MODE_NAMES[masker.mode]} · 규칙 {len(masker.rules)}개 · 통째로 가릴 열: {', '.join(masker.columns) or '없음'}")
    summary = run_job(job, masker, progress=print)
    for rp in summary.reports:
        print(f"보고서: {rp}")
    return 1 if summary.by_status("fail") else 0
