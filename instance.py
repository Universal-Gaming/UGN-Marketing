"""One application process per extracted installation, released by the OS on exit."""
import os
from contextlib import contextmanager
@contextmanager
def instance_lock(root):
    data=root/'data'; data.mkdir(exist_ok=True)
    with (data/'instance.lock').open('a+b') as f:
        f.seek(0,2)
        if not f.tell(): f.write(b'0'); f.flush()
        f.seek(0)
        try:
            if os.name=='nt':
                import msvcrt;msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl;fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as e:raise RuntimeError('UGN Marketing is already running from this folder.') from e
        try:yield
        finally:
            f.seek(0)
            if os.name=='nt':msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f,fcntl.LOCK_UN)
