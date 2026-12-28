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


def idle_seconds(busy, start, end):
    """사령부가 아무것도 안 하고 논 시간(초)의 합을 돌려준다.

    start 는 사령부가 완성된 초, end 는 마지막으로 볼 초다.
    busy 는 일하고 있던 구간 (시작, 끝) 이 시간순으로 들어 있는 리스트다. 서로 겹치지 않는다.
      예) idle_seconds([(100, 112), (120, 132)], 100, 140)
          112~120 에 8초, 132~140 에 8초 놀았다  ->  16
    """
    # TODO: 여기를 지우고 직접 짜보기
    sloppy_time = end - start
    temp_result = 0
    doing_something_with_command_centre = 0
    how_many_times_user_being_sloppy = 0

    for start_time, end_time in busy:
        doing_something_with_command_centre = doing_something_with_command_centre + (end_time - start_time)
        how_many_times_user_being_sloppy += 1
        temp_result = sloppy_time - doing_something_with_command_centre

    if (sloppy_time - doing_something_with_command_centre) == sloppy_time:
        return sloppy_time
    elif how_many_times_user_being_sloppy == 0:
        return 0

    return temp_result


def how_many_times_user_being_sloppy(busy, start, end):
    """사령부가 5초 이상 연달아 논 횟수를 돌려준다. 5초보다 짧게 논 건 봐준다.

    busy, start, end 는 idle_seconds 와 똑같다.
      예) how_many_times_user_being_sloppy([(100, 112), (120, 132), (134, 146)], 100, 160)
          112~120 에 8초 (1번), 132~134 는 2초라 봐줌, 146~160 에 14초 (2번)  ->  2
    """
    # TODO: 여기를 지우고 직접 짜보기
    count = 0
    temp = start
    for start_time, end_time in busy:
        if start_time - temp >= 5:
                count += 1
        temp = end_time

    if end - temp >= 5:
        count += 1

    return count 


def check(func, tests):
    ok = 0
    print("[%s]" % func.__name__)
    for args, want, name in tests:
        try:
            got = func(*args)
        except Exception as e:
            got = "오류 %r" % e
        good = got == want
        ok += good
        print("맞음" if good else "틀림", "-", name, "" if good else "(나온 값: %s, 맞는 값: %s)" % (got, want))
    print("%d / %d" % (ok, len(tests)))


if __name__ == "__main__":
    tests = [
        ([(240, 310), (247, 480), (254, 560), (261, 420)], 254, "보통 경우"),
        ([(240, 700), (247, 800)], 240, "처음부터 넘어 있을 때"),
        ([(240, 500), (247, 501)], 247, "딱 500은 넘은 게 아님"),
        ([(240, 100), (247, 200)], None, "한 번도 안 넘었을 때"),
        ([], None, "빈 리스트"),
    ]
    check(first_over_500, [((data,), want, name) for data, want, name in tests])
    print()
    check(idle_seconds, [
        (([(100, 112), (120, 132)], 100, 140), 16, "중간이랑 끝에 놀았을 때"),
        (([(100, 112), (112, 124)], 100, 124), 0, "한 번도 안 놀았을 때"),
        (([(130, 142)], 100, 142), 30, "완성되고 바로 안 눌렀을 때"),
        (([(100, 112), (115, 127), (137, 149)], 100, 149), 13, "두 번 끊겼을 때"),
        (([], 100, 140), 40, "아무것도 안 했을 때"),
    ])
    print()
    check(how_many_times_user_being_sloppy, [
        (([(100, 112), (120, 132), (134, 146)], 100, 160), 2, "보통 경우"),
        (([(100, 112), (112, 124)], 100, 124), 0, "한 번도 안 놀았을 때"),
        (([(100, 112), (117, 129)], 100, 129), 1, "딱 5초는 센다"),
        (([(100, 112), (116, 128)], 100, 128), 0, "4초는 안 센다"),
        (([(130, 142)], 100, 142), 1, "완성되고 바로 안 눌렀을 때"),
        (([(100, 112)], 100, 140), 1, "마지막에 멈췄을 때"),
        (([], 100, 140), 1, "아무것도 안 했을 때"),
        (([(100, 112)], 100, 117), 1, "마지막에 딱 5초"),
    ])
