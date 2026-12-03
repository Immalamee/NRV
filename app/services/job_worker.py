"""Private isolated calculation worker used by the server job queue."""
import sys

from app.services.job_queue import _run

if __name__ == '__main__':
    _run(sys.argv[1])
