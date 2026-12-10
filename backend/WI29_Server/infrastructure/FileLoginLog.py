'''
FileLoginLog.py

Appends one line per login attempt to a text file, laid out like the output of `lastb` (failed) / `last` (successful):

    admin    web:notty    195.219.166.53   Tue Sep 26 02:51 - 02:51  (00:00)

Failed attempts use the terminal `web:notty`; successful ones use `web`. A web login has no duration, so the end
time repeats the start time.
'''
import re
import threading
from datetime import datetime
from typing import Callable


class FileLoginLog:
    def __init__(self, path: str, clock: Callable[[], datetime] = datetime.now):
        self.path = path
        self.clock = clock
        self._lock = threading.Lock()

    def record(self, username: str, ip: str, success: bool) -> None:
        now = self.clock()
        # The username is typed by whoever is at the keyboard, so keep it to one safe token on one line.
        name = re.sub(r"\s+", "_", username.strip())[:32] or "-"
        line = (f"{name:<8} {'web' if success else 'web:notty':<12} {ip or '-':<16} "
                f"{now:%a %b %d %H:%M} - {now:%H:%M}  (00:00)\n")
        with self._lock, open(self.path, "a", encoding="utf-8") as log:
            log.write(line)
