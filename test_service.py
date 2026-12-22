import asyncio, pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from db import Base, Block
import service as sv

def test_routing_isolation_block_and_limit():
    async def run():
        e = create_async_engine("sqlite+aiosqlite://")
        async with e.begin() as c: await c.run_sync(Base.metadata.create_all)
        async with async_sessionmaker(e, expire_on_commit=False)() as s:
            a, b, x = [await sv.get_user(s, i) for i in (1, 2, 3)]
            assert a.token != b.token
            with pytest.raises(sv.Denied): await sv.open_link(s, a, "bad")
            await sv.open_link(s, a, b.token); await sv.open_link(s, x, b.token)
            m1, to = await sv.prepare(s, a, 10); assert to is b
            m2, _ = await sv.prepare(s, x, 11); assert m1.conversation_id != m2.conversation_id
            with pytest.raises(sv.Denied): await sv.received(s, x, m1.id)
            b.draft = (await sv.received(s, b, m1.id)).conversation_id
            assert (await sv.prepare(s, b, 12))[1] is a
            a.draft = m1.conversation_id
            with pytest.raises(sv.Denied): await sv.prepare(s, a, 13)  # rate limit
            s.add(Block(blocker_id=b.id, blocked_id=a.id)); await s.flush()
            with pytest.raises(sv.Denied): await sv.prepare(s, a, 14, cooldown=0)
            with pytest.raises(sv.Denied): await sv.open_link(s, a, b.token)
        await e.dispose()
    asyncio.run(run())
