import asyncio
import logging
from database import init_db

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def run_init():
    try:
        logger.info("正在尝试初始化数据库并创建表...")
        await init_db()
        logger.info("数据库初始化成功，表已创建，管理员账号已检查。")
    except Exception as e:
        logger.error(f"数据库初始化失败: {e}")
        logger.info("\n常见问题方案:")
        logger.info("1. 确保 PostgreSQL 正在运行。")
        logger.info("2. 确保已通过 pgAdmin 或命令创建了名为 'yulian_monitor' 的数据库。")
        logger.info("3. 检查 .env 中的用户名和密码是否正确。")

if __name__ == "__main__":
    asyncio.run(run_init())
