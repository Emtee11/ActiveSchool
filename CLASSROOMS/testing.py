import threading

from django.db import connection


def run_concurrently(jobs):
    barrier = threading.Barrier(len(jobs))
    results, errors = [], []
    guard = threading.Lock()

    def worker(job):
        try:
            barrier.wait(timeout=30)
            outcome = job()
            with guard:
                results.append(outcome)
        except Exception as exc:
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
