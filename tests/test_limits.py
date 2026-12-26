from webapp.limits import RunLimiter


def test_limits_runs_per_sliding_hour():
    now = [0.0]
    limiter = RunLimiter(2, clock=lambda: now[0])
    assert limiter.try_acquire()
    now[0] = 1800
    assert limiter.try_acquire()
    assert not limiter.try_acquire()
    now[0] = 3601  # only the first run is more than an hour old
    assert limiter.try_acquire()
    assert not limiter.try_acquire()


def test_refused_runs_do_not_count():
    now = [0.0]
    limiter = RunLimiter(1, clock=lambda: now[0])
    assert limiter.try_acquire()
    now[0] = 3000
    assert not limiter.try_acquire()
    now[0] = 3601
    assert limiter.try_acquire()
