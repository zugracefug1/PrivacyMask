"""PrivacyMask 시작점: --cli 가 있으면 명령줄 모드, 없으면 화면."""
import os
import sys


def _attach_console():
    """--windowed exe 는 sys.stdout 이 없다. 부모의 표준 출력(파이프) 또는 콘솔에 붙인다."""
    if sys.stdout is not None and sys.stderr is not None:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
        return
    stream = None
    try:
        import ctypes
        import msvcrt
        k32 = ctypes.windll.kernel32
        h = k32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE (파이프·파일로 넘긴 경우)
        if h not in (0, -1, None) and k32.GetFileType(h) in (1, 3):  # 파일·파이프
            fd = msvcrt.open_osfhandle(h, os.O_WRONLY)
            stream = open(fd, "w", encoding="utf-8", errors="replace", buffering=1, closefd=False)
        elif k32.AttachConsole(-1):  # 명령 프롬프트에서 실행한 경우
            stream = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
    except Exception:
        stream = None
    if stream is None:
        stream = open(os.devnull, "w", encoding="utf-8")
    sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--cli":
        _attach_console()
        from cli import run
        try:
            code = run(sys.argv[2:])
        except SystemExit as e:
            code = int(e.code or 0)
        except Exception as e:  # 꺼지더라도 한국어로
            print(f"✖ 알 수 없는 오류로 멈췄어요: {type(e).__name__}: {e}")
            code = 1
        sys.stdout.flush()
        return code
    from gui import start
    start()
    return 0


if __name__ == "__main__":
    sys.exit(main())
