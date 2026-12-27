from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from config import get_settings

settings = get_settings()

engine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_size=10,
    max_overflow=20,
)

AsyncSessionLocal = sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


async def get_db():
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db():
    """Create all tables and seed the initial admin account if none exists."""
    import logging
    from sqlalchemy import select
    from passlib.context import CryptContext
    from models.user import User, UserRole

    _log = logging.getLogger(__name__)
    _pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")

    from models import user, article, alert_rule, event, warning, topic, report  # noqa: F401 — ensure models are imported
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # ── 幂等迁移：按序执行 migrations/add_*.sql（失败只告警，不阻断启动） ──
    # 含原有的六维可信度字段 add_credibility_v6.sql，以及事件配图 add_event_image.sql
    try:
        from pathlib import Path
        from sqlalchemy import text

        migration_dir = Path(__file__).with_name("migrations")
        migration_files = sorted(migration_dir.glob("add_*.sql"))
        if not migration_files:
            _log.warning("未找到幂等迁移脚本 %s/add_*.sql，跳过", migration_dir)
        for migration_file in migration_files:
            # 去掉整行注释后按分号拆分；ADD COLUMN IF NOT EXISTS 与
            # COMMENT ON COLUMN 重复执行均安全
            sql_lines = [
                line.strip()
                for line in migration_file.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.strip().startswith("--")
            ]
            # 每条语句单独提交，避免单条失败导致整个事务回滚
            for statement in "\n".join(sql_lines).split(";"):
                sql = statement.strip()
                if not sql:
                    continue
                try:
                    async with engine.begin() as conn:
                        await conn.execute(text(sql))
                except Exception as exc:
                    _log.warning("幂等迁移语句执行失败，已跳过: %s (%s)", sql[:80], exc)
            _log.info("幂等迁移已执行: %s", migration_file.name)
    except Exception as exc:
        _log.warning("幂等迁移失败，不影响启动: %s", exc)

    # ── Seed admin ──────────────────────────────────────────────────────
    cfg = settings
    async with AsyncSessionLocal() as session:
        existing = await session.execute(
            select(User).where(User.role == UserRole.admin).limit(1)
        )
        if existing.scalar_one_or_none() is None:
            admin = User(
                username=cfg.admin_username,
                email=cfg.admin_email,
                hashed_password=_pwd.hash(cfg.admin_password),
                role=UserRole.admin,
                is_active=True,
            )
            session.add(admin)
            await session.commit()
            _log.info(
                "初始管理员账号已创建，username=%s", cfg.admin_username
            )
        else:
            _log.info("管理员账号已存在，跳过种子步骤")
