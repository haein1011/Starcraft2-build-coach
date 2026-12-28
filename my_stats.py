# -*- coding: utf-8 -*-
"""직접 채워보는 파일. 여기를 완성하면 분석 페이지에 칸이 하나 생긴다.

맞게 했는지 보려면:  python my_stats.py
"""


def first_over_500(minerals):
    """광물이 처음으로 500을 넘은 시간(초)을 돌려준다. 한 번도 안 넘었으면 None.

    minerals 는 (초, 광물) 이 시간순으로 들어 있는 리스트다.
      예) [(240, 310), (247, 480), (254, 560), (261, 420)]  ->  254
    """
    for time, amount in minerals:
        if amount > 500: return time

    return None

def seconds_over_500(minerals):
    total_time = 0
    for time, amount in minerals:
        if amount > 500: 
            total_time += 7
    return total_time

if __name__ == "__main__":
    tests = [
        ([(240, 310), (247, 480), (254, 560), (261, 420)], 254, "보통 경우"),
        ([(240, 700), (247, 800)], 240, "처음부터 넘어 있을 때"),
        ([(240, 500), (247, 501)], 247, "딱 500은 넘은 게 아님"),
        ([(240, 100), (247, 200)], None, "한 번도 안 넘었을 때"),
        ([], None, "빈 리스트"),
    ]
    ok = 0
    for data, want, name in tests:
        try:
            got = first_over_500(data)
        except Exception as e:
            got = "오류 %r" % e
        good = got == want
        ok += good
        print("맞음" if good else "틀림", "-", name, "" if good else "(나온 값: %s, 맞는 값: %s)" % (got, want))
    print("%d / %d" % (ok, len(tests)))
