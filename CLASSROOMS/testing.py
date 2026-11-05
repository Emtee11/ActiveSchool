"""Test helpers shared by several apps."""
import threading

from django.db import connection


def run_concurrently(jobs):
    """Run callables in separate threads released together by a barrier.

    Returns ``(results, errors)``. Each thread closes its own database connection,
    and the barrier makes the requests genuinely simultaneous rather than merely
    close together, which is what exposes check-then-write races.
    """
    barrier = threading.Barrier(len(jobs))
    results, errors = [], []
    guard = threading.Lock()

    def worker(job):
        try:
            barrier.wait(timeout=30)
            outcome = job()
            with guard:
                results.append(outcome)
        except Exception as exc:  # collected and asserted on by the tests
            with guard:
                errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=worker, args=(job,)) for job in jobs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    return results, errors
