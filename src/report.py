"""가림보고서.html — 파일·규칙별 건수와 위치별 목록. 원래 값은 적지 않는다."""
from __future__ import annotations

from collections import Counter
from html import escape
from pathlib import Path

from masker import MODE_NAMES

REPORT_NAME = "가림보고서.html"

CSS = """
body{font-family:"Malgun Gothic","Apple SD Gothic Neo",sans-serif;margin:0;color:#3b3a33;
 background:linear-gradient(180deg,#dcefe9 0,#f7f3e3 260px,#f7f3e3 100%)}
.wrap{max-width:1000px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:26px;color:#2f4a3a;margin:0 0 4px}
h2{font-size:18px;color:#3f6e45;margin:0 0 10px}
.card{background:#fffdf5;border:2px solid #e4dcc3;border-radius:18px;padding:18px 22px;margin:16px 0;
 box-shadow:0 5px 0 #e9e1c8}
.meta{color:#6d6a5c}
.tiles{display:flex;gap:12px;flex-wrap:wrap;margin-top:12px}
.tile{background:#fbf6e6;border:1px solid #e4dcc3;border-radius:14px;padding:8px 16px;min-width:120px}
.tile b{display:block;font-size:24px;color:#3f6e45}
.note{background:#eef6e6;border-left:5px solid #8fbf6a;border-radius:10px;padding:10px 14px;font-size:14px}
.warn{background:#fbeee9;border-left-color:#c8553d}
table{border-collapse:collapse;width:100%;font-size:14px}
th,td{border-bottom:1px solid #e4dcc3;padding:6px 8px;text-align:left;vertical-align:top}
th{color:#3f6e45;background:#f4efdc;position:sticky;top:0}
td.n{text-align:right}
.ok{color:#3f6e45}.fail{color:#c8553d;font-weight:bold}.skip{color:#9a6a12}
"""


def build_html(summary) -> str:
    ok = summary.by_status("ok")
    fail = summary.by_status("fail")
    skip = summary.by_status("skip")
    e = escape
    out = [f"<!DOCTYPE html><html lang='ko'><head><meta charset='utf-8'><title>가림 보고서</title>"
           f"<style>{CSS}</style></head><body><div class='wrap'>"]
    out.append("<h1>🌿 개인정보 가림 보고서</h1>")
    out.append(f"<div class='meta'>{summary.started:%Y-%m-%d %H:%M} · {e(summary.source_desc)}</div>")
    out.append("<div class='card'><div class='tiles'>"
               f"<div class='tile'>가린 곳<b>{summary.total_hits}</b></div>"
               f"<div class='tile'>처리한 파일<b>{len(ok)}</b></div>"
               f"<div class='tile'>건너뛴 파일<b>{len(skip)}</b></div>"
               f"<div class='tile'>실패한 파일<b>{len(fail)}</b></div></div>")
    out.append(f"<p>가리는 방식: <b>{e(MODE_NAMES.get(summary.mode, summary.mode))}</b><br>"
               f"켠 규칙: {e(', '.join(summary.rules) or '없음')}<br>"
               f"통째로 가린 열: {e(', '.join(summary.columns) or '없음')}<br>"
               f"결과 폴더: {e(' / '.join(str(d) for d in summary.out_dirs))}</p>")
    out.append("<div class='note'>이 보고서에는 <b>원래 값을 적지 않아요.</b> 원본 파일은 바뀌지 않았어요. "
               "규칙은 놓치거나 너무 많이 가릴 수 있으니, 가린 결과를 사람이 한 번 훑어보고 써 주세요."
               + (" 가명 번호(이름-01 등)의 대응표는 어디에도 저장하지 않았어요." if summary.mode == "pseudo" else "")
               + "</div>")
    if summary.rule_errors:
        out.append("<div class='note warn'><b>쓰지 못한 규칙</b><br>"
                   + "<br>".join(e(msg) for _, msg in summary.rule_errors) + "</div>")
    out.append("</div>")

    # 파일·규칙별 건수
    cnt = Counter((h.file, h.rule) for r in ok for h in r.hits)
    out.append("<div class='card'><h2>파일·규칙별 건수</h2><table><tr><th>파일</th><th>규칙</th><th>건수</th></tr>")
    for (f, rule), n in sorted(cnt.items()):
        out.append(f"<tr><td>{e(f)}</td><td>{e(rule)}</td><td class='n'>{n}</td></tr>")
    if not cnt:
        out.append("<tr><td colspan='3'>가린 곳이 없어요</td></tr>")
    out.append("</table></div>")

    # 파일별 처리 결과
    out.append("<div class='card'><h2>파일별 결과</h2><table><tr><th>파일</th><th>결과</th><th>내용</th><th>저장한 사본</th></tr>")
    names = {"ok": "완료", "fail": "실패", "skip": "건너뜀"}
    for r in summary.results:
        out.append(f"<tr><td>{e(r.name)}</td><td class='{r.status}'>{names[r.status]}</td>"
                   f"<td>{e(r.message)}</td><td>{e(r.out.name) if r.out else ''}</td></tr>")
    out.append("</table></div>")

    # 위치별 목록
    out.append("<div class='card'><h2>위치별 목록</h2><table><tr><th>파일</th><th>시트</th><th>셀·줄</th>"
               "<th>규칙</th><th>가린 뒤 모습</th></tr>")
    for r in ok:
        for h in r.hits:
            out.append(f"<tr><td>{e(h.file)}</td><td>{e(h.sheet)}</td><td>{e(h.cell)}</td>"
                       f"<td>{e(h.rule)}</td><td>{e(h.after)}</td></tr>")
    out.append("</table></div></div></body></html>")
    return "\n".join(out)


def write_report(summary, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / REPORT_NAME
    p.write_text(build_html(summary), encoding="utf-8")
    return p
