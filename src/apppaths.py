"""exe·스크립트 위치 찾기. 규칙 폴더는 exe 옆에 둔다 (onefile 임시 폴더가 아님)."""
import sys
from pathlib import Path


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent   # src/ 의 위 = 프로젝트 폴더


def default_rules_path() -> Path:
    return app_dir() / "규칙" / "가림규칙.json"
