from slouchbuddy.water_reminder import WaterReminder, glasses_today, log_glass


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def run(reminder, clock, seconds, present=True):
    for _ in range(seconds):
        clock.now += 1
        reminder.tick(present)


def test_due_after_the_interval_of_presence():
    clock = Clock()
    w = WaterReminder(30, clock=clock)
    run(w, clock, 30 * 60 - 1)
    assert not w.due
    run(w, clock, 2)
    assert w.due


def test_time_away_does_not_count():
    clock = Clock()
    w = WaterReminder(30, clock=clock)
    run(w, clock, 20 * 60)
    run(w, clock, 60 * 60, present=False)
    assert not w.due
    run(w, clock, 10 * 60 + 2)
    assert w.due


def test_sleep_gap_is_not_counted_as_time_at_the_desk():
    clock = Clock()
    w = WaterReminder(30, clock=clock)
    run(w, clock, 5)
    clock.now += 6 * 3600  # laptop slept
    w.tick(True)
    assert w.seconds_left > 29 * 60


def test_restart_counts_from_zero():
    clock = Clock()
    w = WaterReminder(30, clock=clock)
    run(w, clock, 30 * 60 + 1)
    assert w.due
    w.restart()
    assert not w.due and w.seconds_left == 30 * 60


def test_set_interval_and_unknown_interval_falls_back():
    w = WaterReminder(45)
    assert w.interval == 45 * 60
    w.set_interval(90)
    assert w.interval == 90 * 60
    w.set_interval(7)
    assert w.interval == 60 * 60


def test_glass_count_resets_each_day():
    saved = {}
    assert glasses_today(saved, "2026-12-03") == 0
    assert log_glass(saved, "2026-12-03") == 1
    assert log_glass(saved, "2026-12-03") == 2
    assert glasses_today(saved, "2026-12-03") == 2
    assert glasses_today(saved, "2026-12-04") == 0
    assert log_glass(saved, "2026-12-04") == 1


def test_garbage_water_log_counts_as_zero():
    assert glasses_today({"water_today": "oops"}, "2026-12-03") == 0
    assert glasses_today({"water_today": {"date": "2026-12-03", "count": "3"}}, "2026-12-03") == 0
