# 두 CSV를 다시 세어 결과와 규칙별 차이를 적는다. 실행: python docs/시연20번_12월30일/다시세기.py
import csv
from math import comb
from pathlib import Path
from statistics import median

here = Path(__file__).parent
read = lambda name: list(csv.DictReader((here / name).open(encoding="utf-8-sig")))
tries, alerts = read("번호별_결과.csv"), read("알림_전체.csv")
DROP, TIP = "잔 위에서 무언가 놓는 듯한 손동작이 보였어요", "손끝이 잔 입구에 다가왔어요"


def between(k, n):
    """실제 비율이 있을 95% 범위(Clopper-Pearson)"""
    def solve(over):  # 비율을 올리며 over가 참이 되는 곳
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if over(mid) else (mid, hi)
        return lo
    chance = lambda p, ks: sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in ks)
    low = 0 if k == 0 else solve(lambda p: chance(p, range(k, n + 1)) > 0.025)
    high = 1 if k == n else solve(lambda p: chance(p, range(0, k + 1)) < 0.025)
    return f"{low:.0%}~{high:.0%}"


put = [t for t in tries if t["한 동작"] == "넣기"]
passed = [t for t in tries if t["한 동작"] != "넣기"]
delivered = [t for t in put if t["등급"] in {"L1", "L2"}]
red = [t for t in put if t["등급"] == "L2"]
wrong = [t for t in passed if t["등급"] == "L2"]
seconds = [float(t["휴대폰 화면까지(초)"]) for t in delivered if t["휴대폰 화면까지(초)"]]

# 번호별 시험표는 동작당 한 행이다. 같은 동작에서 발생한 추가 알림은 중복 집계하지 않는다.
print(f"투입 시 의심 알림 전달(L1 또는 L2): {len(delivered)}/{len(put)}회 "
      f"({len(delivered) / len(put):.0%}, 95% 신뢰구간 {between(len(delivered), len(put))})")
print(f"  확인 요청(L1) {len(delivered) - len(red)}회, 투입 동작 감지(L2) {len(red)}회, "
      f"알림 없음 {len(put) - len(delivered)}회")
if seconds:
    print(f"휴대폰 알림 시간: 5초 이내 {sum(s <= 5 for s in seconds)}/{len(put)}회, "
          f"중앙값 {median(seconds):.1f}초, 범위 {min(seconds):.2f}~{max(seconds):.2f}초")
if len(seconds) < len(delivered):
    print(f"  표시 시간 미기록 {len(delivered) - len(seconds)}회")

print(f"\n투입 중 L2로 분류된 비율: {len(red)}/{len(put)}회 "
      f"({len(red) / len(put):.0%}, 95% 신뢰구간 {between(len(red), len(put))})")
for speed in ("보통", "빠르게"):
    part = [t for t in put if t["빠르기"] == speed]
    print(f"  {speed}: {len(part)}번 중 L2 {sum(t['등급'] == 'L2' for t in part)}")
print(f"손만 지나가기 {len(passed)}번: L2 {len(wrong)}, 알림 없음 {sum(not t['등급'] for t in passed)}"
      f" (L2 95% 범위 {between(len(wrong), len(passed))})")

print("\n규칙을 바꾸면 (같은 기록을 다시 셈)")
of = lambda t: next(a for a in alerts if a["서버 기록 번호"] == t["서버 기록 번호"])
not_put = [a for a in alerts if a["무엇을 하던 때"] != "넣기"]
RULES = {
    "지금 규칙": {},
    "놓는 손동작을 L2로": {DROP: "L2"},
    "놓는 손동작과 손끝을 L2로": {DROP: "L2", TIP: "L2"},
    "손끝 알림을 끔": {TIP: "없음"},
}
for name, change in RULES.items():
    level = lambda a: change.get(a["휴대폰에 뜨는 말"], a["등급"])
    got = [level(of(t)) for t in put]
    print(f"  {name}: 시험의 넣기 10번 중 L2 {got.count('L2')}, L1 {got.count('L1')}, 알림 없음 {got.count('없음')}"
          f" / 넣기가 아닌 때의 L2 {sum(level(a) == 'L2' for a in not_put)}번")
