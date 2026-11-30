import asyncio
import sqlite3
from contextlib import closing
from time import time


class Budgets:
    def __init__(self, path):
        self.path = path

    async def reserve(self, scope, limit, subject="", cooldown=0):
        if not limit:
            return False
        return await asyncio.to_thread(self._reserve, scope, limit, subject, cooldown)

    def _reserve(self, scope, limit, subject, cooldown):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=3)) as db, db:
            db.execute("""create table if not exists service_budgets (
                scope text, subject text, day integer, used integer, last real,
                primary key(scope, subject, day))""")
            db.execute("begin immediate")
            now = time()
            day = int(now // 86400)
            db.execute("delete from service_budgets where day < ?", (day - 2,))
            row = db.execute("select used, last from service_budgets where scope=? and subject=? and day=?",
                             (scope, subject, day)).fetchone()
            if row and (row[0] >= limit or now - row[1] < cooldown):
                return False
            db.execute("""insert into service_budgets values (?, ?, ?, 1, ?)
                on conflict(scope, subject, day) do update set used=used+1, last=excluded.last""",
                       (scope, subject, day, now))
            return True

