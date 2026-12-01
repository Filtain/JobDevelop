"""Exclusive locks on a file shared by local JobDevelop processes."""
from contextlib import contextmanager
import os

if os.name=='nt':
    import errno
    import msvcrt
    import time
else:
    import fcntl


@contextmanager
def exclusive_lock(path):
    with path.open('a+b') as file:
        if os.name=='nt':
            while True:
                file.seek(0)
                try:
                    msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
                except OSError as exc:
                    if exc.errno not in (errno.EACCES,errno.EAGAIN,errno.EDEADLK):
                        raise
                    time.sleep(0.05)
                else:
                    break
            try:
                yield
            finally:
                file.seek(0)
                msvcrt.locking(file.fileno(),msvcrt.LK_UNLCK,1)
        else:
            fcntl.flock(file,fcntl.LOCK_EX)
            yield
