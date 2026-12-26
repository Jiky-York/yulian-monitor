import logging
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Dict, List

logger = logging.getLogger("MonitoringCrawler")

class DataStorage:
    """数据存储管理器"""

    def __init__(self):
        self.conn = sqlite3.connect('monitoring_data.db', check_same_thread=False)
        self._init_database()

    def _init_database(self):
        """初始化数据库"""
        cursor = self.conn.cursor()

        # 创建监测数据表
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS monitoring_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform TEXT NOT NULL,
                content TEXT NOT NULL,
                keyword TEXT NOT NULL,
                publish_time TEXT,
                ip_address TEXT,
                likes INTEGER,
                comments INTEGER,
                shares INTEGER,
                user_id TEXT,
                source_url TEXT,
                crawl_time TEXT,
                date_group TEXT,
                created_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        self.conn.commit()

    def save_monitoring_data(self, data: Dict[str, Any]):
        """保存监测数据"""
        try:
            cursor = self.conn.cursor()

            # 生成日期分组（用于Excel分表）
            crawl_date = datetime.now().strftime('%Y-%m-%d')
            date_group = f"{data['platform']}_{crawl_date}"

            cursor.execute('''
                INSERT INTO monitoring_records 
                (platform, content, keyword, publish_time, ip_address, likes, comments, shares, user_id, source_url, crawl_time, date_group)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                data['platform'], data['content'], data['keyword'], data['publish_time'],
                data['ip_address'], data['likes'], data['comments'], data['shares'],
                data['user_id'], data['source_url'], data['crawl_time'], date_group
            ))

            self.conn.commit()
            logger.info(f"成功保存数据到数据库: {data['platform']} - {data['content'][:30]}...")
        except Exception as e:
            logger.error(f"保存数据到数据库失败: {e}")

    def get_recent_data(self, days: int = 1) -> List[Dict]:
        """获取最近几天的数据"""
        try:
            cursor = self.conn.cursor()
            start_date = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d %H:%M:%S')

            cursor.execute('''
                SELECT platform, content, keyword, publish_time, ip_address, likes, comments, shares, user_id, source_url, crawl_time
                FROM monitoring_records 
                WHERE crawl_time >= ?
                ORDER BY crawl_time DESC
            ''', (start_date,))

            columns = [col[0] for col in cursor.description]
            results = [dict(zip(columns, row)) for row in cursor.fetchall()]
            logger.info(f"从数据库获取到 {len(results)} 条数据")
            return results
        except Exception as e:
            logger.error(f"从数据库获取数据失败: {e}")
            return []

    def close(self) -> None:
        self.conn.close()


class NullDataStorage:
    """No-op storage used when the Web backend owns persistence."""

    def save_monitoring_data(self, data: Dict[str, Any]):
        return None

    def get_recent_data(self, days: int = 1) -> List[Dict]:
        return []

    def close(self) -> None:
        return None
