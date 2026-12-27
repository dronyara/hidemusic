"""New Year 2027. Each write and the draw use an isolated SQLite transaction."""
import secrets
import time

import aiosqlite


WINNERS = 7


async def event(path, uid: int, admin: bool, body: dict) -> dict:
    action = body.get("action")
    async with aiosqlite.connect(path) as db:
        db.row_factory = aiosqlite.Row
        entries = action == "entries"
        if entries and not admin:
            raise ValueError("Действие недоступно")
        await db.execute("BEGIN IMMEDIATE" if action and not entries else "BEGIN")
        config, = await db.execute_fetchall("SELECT * FROM new_year_2027")
        goal = max(WINNERS, config["goal"])
        done = config["drawn_at"] is not None
        if action and not entries and done:
            raise ValueError("Розыгрыш уже завершён. Открой итоги.")
        if action == "wish":
            wish = body.get("wish")
            pickup = body.get("pickup", "") if body.get("marketplace") else ""
            if not isinstance(pickup, str) or len(pickup.strip()) > 180 or chr(0) in pickup:
                raise ValueError("Укажи адрес ПВЗ длиной до 180 символов")
            if body.get("marketplace") and not pickup.strip():
                raise ValueError("Укажи маркетплейс, город и адрес ПВЗ")
            if not isinstance(wish, str) or not 1 <= len(wish.strip()) <= 300 or chr(0) in wish:
                raise ValueError("Напиши желание длиной до 300 символов")
            await db.execute(
                "INSERT INTO wishes_2027(user_id,wish,pickup) VALUES(?,?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET wish=excluded.wish, pickup=excluded.pickup",
                (uid, wish.strip(), pickup.strip()))
        elif action == "withdraw":
            await db.execute("DELETE FROM wishes_2027 WHERE user_id=?", (uid,))
        elif admin and action == "goal":
            goal = body.get("goal")
            if type(goal) is not int or not WINNERS <= goal <= 1000000:
                raise ValueError(f"Укажи от {WINNERS} до 1 000 000 участников")
            await db.execute("UPDATE new_year_2027 SET goal=?", (goal,))
        elif action is not None and not entries and not (admin and action == "draw"):
            raise ValueError("Действие недоступно")

        eligible = " FROM wishes_2027 w JOIN users u ON u.id=w.user_id WHERE u.banned=0"
        count = config["final_count"]
        if not done:
            count = (await db.execute_fetchall("SELECT COUNT(*)" + eligible))[0][0]
        if action == "draw":
            if count < goal:
                raise ValueError("Пока недостаточно участников")
            participants = await db.execute_fetchall("SELECT w.user_id" + eligible)
            winners = secrets.SystemRandom().sample(participants, WINNERS)
            await db.executemany("UPDATE wishes_2027 SET winner=1 WHERE user_id=?", winners)
            await db.execute("UPDATE new_year_2027 SET drawn_at=?,final_count=?", (int(time.time()), count))
            done = True

        delivered = False
        if done:
            from ..postoffice import freeze
            await freeze(db)
            delivered = bool(await db.execute_fetchall(
                "SELECT 1 FROM letters27 WHERE uid=? AND status='sent'", (uid,)))
        mine = await db.execute_fetchall("SELECT wish,pickup,winner FROM wishes_2027 WHERE user_id=?", (uid,))
        result = dict(goal=goal, count=count, done=done, wish=mine[0]["wish"] if mine else "",
                      pickup=mine[0]["pickup"] if mine else "", published=delivered, won=bool(delivered and mine and mine[0]["winner"]))
        if entries:
            size = 5
            total = (await db.execute_fetchall("SELECT COUNT(*) FROM wishes_2027"))[0][0]
            pages = max(1, (total + size - 1) // size)
            page = body.get("page", 0)
            if type(page) is not int:
                raise ValueError("Неверная страница")
            page = min(max(0, page), pages - 1)
            rows = await db.execute_fetchall(
                "SELECT w.user_id AS id,u.name,u.username,w.wish,w.winner,u.banned "
                "FROM wishes_2027 w LEFT JOIN users u ON u.id=w.user_id "
                "ORDER BY w.winner DESC,w.user_id LIMIT ? OFFSET ?", (size, page * size))
            return dict(total=total, count=count, goal=goal, done=done, page=page, pages=pages,
                        items=[dict(row) for row in rows])
        if admin and done:
            result["winners"] = [dict(row) for row in await db.execute_fetchall(
                "SELECT w.user_id AS id,u.name,u.username,w.wish,w.pickup FROM wishes_2027 w "
                "LEFT JOIN users u ON u.id=w.user_id WHERE w.winner=1 ORDER BY w.user_id")]
        await db.commit()
        return result
