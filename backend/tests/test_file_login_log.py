from datetime import datetime

from WI29_Server.infrastructure.FileLoginLog import FileLoginLog


def test_lines_match_the_logins_txt_layout(tmp_path):
    path = tmp_path / "logins.txt"
    log = FileLoginLog(str(path), clock=lambda: datetime(2023, 9, 26, 2, 51))
    log.record("admin", "195.219.166.53", False)
    log.record("alice", "192.42.116.16", True)
    assert path.read_text().splitlines() == [
        "admin    web:notty    195.219.166.53   Tue Sep 26 02:51 - 02:51  (00:00)",
        "alice    web          192.42.116.16    Tue Sep 26 02:51 - 02:51  (00:00)",
    ]


def test_a_hostile_username_stays_on_one_line(tmp_path):
    path = tmp_path / "logins.txt"
    FileLoginLog(str(path)).record("bob\nroot web 1.2.3.4", "9.9.9.9", False)
    assert len(path.read_text().splitlines()) == 1
