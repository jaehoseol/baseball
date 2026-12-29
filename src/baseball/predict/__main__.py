"""python -m baseball.predict SITUATION.toml --warehouse data/warehouse --models models/2026"""

from __future__ import annotations

import argparse
import json
import unicodedata
from pathlib import Path

from baseball.model.matchup import load_matchup_model
from baseball.predict.score import score
from baseball.predict.situation import Situation, read_situation
from baseball.predict.snapshot import Snapshot, prepare


def _pad(text: str, width: int, left: bool = False) -> str:
    """Korean letters take two places."""
    fill = " " * max(width - sum(1 + (unicodedata.east_asian_width(c) in "WF") for c in text), 0)
    return text + fill if left else fill + text


def show(s: Situation, r: dict) -> str:
    half = "초" if s.half == "top" else "말"
    when = {"mid_inning": f"{s.outs}사", "inning_start": "시작 전", "before_own_batting": "수비 전, 자기 팀 공격 차례"}[s.moment]
    bases = "·".join(str(b) for b in sorted(s.runners))
    lead = f"{s.lead}점 앞섬" if s.lead > 0 else f"{-s.lead}점 뒤짐" if s.lead < 0 else "동점"
    current = r["current"]
    best = r["alternatives"][0] if r["alternatives"] else None
    if not r["allowed"]:
        summary = "규칙상 지금은 바꿀 수 없습니다 (최소 세 타자). PC Score 없음"
    elif best is None:
        summary = "비교할 투수가 없습니다. PC Score 없음"
    else:
        summary = f"PC Score {r['pc_score']:+.2f}%p ({best['name']})"
    lines = [
        summary,
        f"{s.date} {s.visitor} {s.score_visitor} - {s.home} {s.score_home}, {s.inning}회{half} {when}, "
        f"{f'주자 {bases}루' if bases else '주자 없음'}. {s.fielding} 수비, {lead}",
        f"현재 투수 {current['name']}: 이닝 끝까지 예상 실점 {current['runs']:.2f}, 이길 확률 {current['win']:.1f}%",
    ]
    if best:
        width = max(max(len(a["name"]) for a in r["alternatives"]), 8) + 2
        heads = ("예상 실점", "이번 이닝", "뒤 이닝", "다음 며칠", "합계")
        lines += ["", _pad("바꿀 투수", width, True) + "".join(_pad(h, 11) for h in heads)]
        for a in r["alternatives"]:
            values = [f"{a['runs']:.2f}", *(f"{a[k]:+.2f}" for k in ("now", "later", "next_days", "total"))]
            lines.append(_pad(a["name"], width, True) + "".join(_pad(v, 11) for v in values))
        lines.append("예상 실점은 점, 나머지는 이길 확률의 변화(%p). 이번 이닝 + 뒤 이닝 + 다음 며칠 = 합계")
    lines.append("")
    if r["need_rest"]:
        lines.append(f"최근에 많이 던져 뺀 투수: {', '.join(r['need_rest'])}")
    lines += [f"주의: {w}" for w in r["warnings"]]
    v = r["versions"]
    lines.append(f"규칙: {', '.join(r['rules']) or '없음'} | 모델 {v['model']} | 기록 {v['last_game']} 까지")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m baseball.predict", description="PC Score for one situation.")
    ap.add_argument("situation", type=Path, help="a TOML file, see docs/templates/situation")
    ap.add_argument("--warehouse", type=Path, default=Path("data/warehouse"))
    ap.add_argument("--models", type=Path, default=Path("models/2026"))
    ap.add_argument("--snapshots", type=Path, default=Path("data/snapshots"), help="where the prepared data of a day is kept")
    ap.add_argument("--json", action="store_true", help="print all values instead of a table")
    args = ap.parse_args()
    trained = json.loads((args.models / "matchup" / "meta.json").read_text())["last_season"]
    try:
        s = read_situation(args.situation)
        snapshot = Snapshot.read(prepare(args.warehouse, s.date, trained, args.snapshots))
        r = score(s, snapshot, load_matchup_model(args.models / "matchup"), trained)
    except (ValueError, OSError) as e:
        raise SystemExit(f"{args.situation}: {e}") from None
    print(json.dumps(r, ensure_ascii=False, indent=1) if args.json else show(s, r))


if __name__ == "__main__":
    main()
