import time

STALL_SECONDS=30


def wait_for(coordinator,run_id,predicate):
    """Waits for a state of a background run, not for a latency (#536).

    How long the worker takes grows with machine load, so the bound is on a stall: the run's event log has not grown
    for STALL_SECONDS while the predicate is still false. A stuck worker still fails instead of hanging the gate."""
    seen=None;stalled=time.monotonic()+STALL_SECONDS
    while not predicate():
        count=len(coordinator.list_events(run_id))
        if count!=seen:seen=count;stalled=time.monotonic()+STALL_SECONDS
        elif time.monotonic()>stalled:raise AssertionError(coordinator.get_run(run_id))
        time.sleep(.01)
