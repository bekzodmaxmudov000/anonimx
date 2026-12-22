# Anonim bot
1. Get a token from @BotFather. `cp .env.example .env`, fill it in (password: letters and digits only).
2. Run 24/7 (VPS with Docker): `docker compose up -d --build`
3. Local without Docker: `pip install -r requirements.txt`, then `DATABASE_URL=sqlite+aiosqlite:///bot.db python bot.py`
4. Tests: `pytest`
5. Backup: `docker compose exec -T db pg_dump -U bot bot > backup.sql`
   Restore into an empty database: `docker compose exec -T db psql -U bot bot < backup.sql`

Admin: /stats, /ban <report no.>, /unban <report no.>
