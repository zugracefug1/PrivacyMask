"""4단계 시험: 화면을 띄워 실제로 가리기 (버튼 대신 함수 호출)."""
import time

import pytest

from conftest import FIXED_RULES, copy_data

tk = pytest.importorskip("tkinter")


def _wait(root, app, sec=30):
    t = time.time()
    while app.summary is None and time.time() - t < sec:
        root.update()
        time.sleep(0.02)


@pytest.fixture
def ui():
    import gui
    root = tk.Tk()
    root.withdraw()
    app = gui.App(root, rules_path=FIXED_RULES)
    yield root, app
    root.destroy()


def test_gui_folder_run(ui, tmp_path):
    root, app = ui
    assert list(app.rule_vars) == ["주민등록번호", "외국인·주민번호(붙여쓰기)", "휴대전화", "일반전화", "이메일",
                                   "카드번호", "계좌번호", "여권번호", "이름(직급 앞)"]
    assert app.mode_var.get() == "partial"
    app.set_folder(copy_data(tmp_path))
    app.start()
    _wait(root, app)
    assert app.summary.total_hits == 212
    assert str(app.report_btn["state"]) == "normal"
    assert (tmp_path / "입력_가림결과" / "가림보고서.html").is_file()


def test_gui_files_rule_off_and_label(ui, tmp_path):
    root, app = ui
    inp = copy_data(tmp_path)
    app.set_files([inp / "회의메모.txt"])
    app.rule_vars["휴대전화"].set(False)
    app.mode_var.set("label")
    app.columns_var.set("")
    app.start()
    _wait(root, app)
    memo = (inp / "가림결과" / "회의메모_가림.txt").read_text(encoding="utf-8")
    assert "(010-1696-8971)" in memo and "[이름] 부장" in memo
