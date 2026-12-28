import os
from functools import lru_cache
from pydantic_settings import BaseSettings
from pydantic import Field
from dotenv import load_dotenv

# crawler/ 下的模块直接通过 os.getenv 读取这两个变量，而 pydantic-settings
# 只把 .env 读进 Settings 字段、不会写入 os.environ，因此在此提前加载一次。
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))


class Settings(BaseSettings):
    database_url: str = Field(..., env="DATABASE_URL")
    jwt_secret: str = Field(..., env="JWT_SECRET")
    jwt_algorithm: str = Field("HS256", env="JWT_ALGORITHM")
    jwt_expire_minutes: int = Field(1440, env="JWT_EXPIRE_MINUTES")
    ai_base_url: str = Field("https://api.killerbest.com/v1", env="AI_BASE_URL")
    ai_api_key: str = Field("", env="AI_API_KEY")
    ai_model: str = Field("g2api-grok-4.1-fast", env="AI_MODEL")
    # 备用AI模型配置（JSON格式：[{"base_url": "...", "api_key": "...", "model": "..."}]）
    ai_backup_models: str = Field("[]", env="AI_BACKUP_MODELS")
    log_level: str = Field("INFO", env="LOG_LEVEL")
    cors_origins: str = Field("http://localhost:5173", env="CORS_ORIGINS")
    # 初始管理员种子
    admin_username: str = Field("admin", env="ADMIN_USERNAME")
    admin_email: str = Field("admin@yulian.local", env="ADMIN_EMAIL")
    admin_password: str = Field("Admin@2026!", env="ADMIN_PASSWORD")
    crawler_fast_mode: bool = Field(True, env="CRAWLER_FAST_MODE")
    crawler_sleep_scale: float = Field(0.45, env="CRAWLER_SLEEP_SCALE")
    # 采集引擎：http=纯 HTTP 采集（默认，不需要浏览器），browser=DrissionPage
    crawler_engine: str = Field("http", env="CRAWLER_ENGINE")
    # HTTP 采集取不到数据时，是否允许回退到浏览器（可选，不是必需依赖）
    crawler_browser_fallback: bool = Field(False, env="CRAWLER_BROWSER_FALLBACK")
    crawler_http_timeout: float = Field(12.0, env="CRAWLER_HTTP_TIMEOUT")
    # 自定义平台接口地址，JSON 对象：{"微博": {"hot": "...", "search": "..."}, ...}
    crawler_http_sources: str = Field("{}", env="CRAWLER_HTTP_SOURCES")
    # 离线演示/联调用的本地样本文件（留空表示只请求真实公开接口）
    crawler_fixture_path: str = Field("", env="CRAWLER_FIXTURE_PATH")
    # 并发任务池：同时运行的采集任务上限，取代原来的单任务互斥
    crawler_max_workers: int = Field(4, env="CRAWLER_MAX_WORKERS")
    # 每个平台搜索时最多翻几页，交给 HttpCrawler 的可选构造参数
    crawler_pages: int = Field(3, env="CRAWLER_PAGES")
    # 单轮热榜最多解析多少条话题
    crawler_hot_limit: int = Field(200, env="CRAWLER_HOT_LIMIT")
    # 常规巡检关键词（逗号分隔）；留空表示只按热榜阈值触发
    crawler_batch_keywords: str = Field("", env="CRAWLER_BATCH_KEYWORDS")
    # 官方结构化数据源与公众号等补充数据源（JSON 数组）
    official_sources: str = Field("[]", env="OFFICIAL_SOURCES")
    # 公开舆情 / 新闻数据源（JSON 数组，[] 表示使用内置默认三源）
    public_opinion_sources: str = Field("[]", env="PUBLIC_OPINION_SOURCES")
    # 真实公开数据源批量同步的每轮条数上限（1..5000）
    official_sync_limit: int = Field(2600, env="OFFICIAL_SYNC_LIMIT")
    opinion_sync_limit: int = Field(1300, env="OPINION_SYNC_LIMIT")
    # 自动生成事件时参考的文章量级上限
    auto_event_limit: int = Field(1500, env="AUTO_EVENT_LIMIT")
    # 热点流量阈值监控：超过阈值且命中灾害关键词时自动发起一次定向采集
    monitor_enabled: bool = Field(True, env="MONITOR_ENABLED")
    monitor_interval_minutes: int = Field(5, env="MONITOR_INTERVAL_MINUTES")
    monitor_hot_threshold: float = Field(10000.0, env="MONITOR_HOT_THRESHOLD")
    monitor_max_triggers: int = Field(3, env="MONITOR_MAX_TRIGGERS")
    monitor_cooldown_minutes: int = Field(30, env="MONITOR_COOLDOWN_MINUTES")
    monitor_keywords: str = Field(
        "地震,暴雨,洪水,台风,滑坡,泥石流,火灾,内涝,暴雪,干旱,塌方,海啸,高温,寒潮,山火,灾情,应急,救援",
        env="MONITOR_KEYWORDS",
    )
    # all=所有话题热搜均可触发采集；disaster=仅限灾害词命中（旧行为）
    monitor_topic_scope: str = Field("all", env="MONITOR_TOPIC_SCOPE")
    # 数据流监控：常规定时更新间隔（秒）；高热事件超阈值后自动转为实时更新
    stream_poll_interval: int = Field(30, env="STREAM_POLL_INTERVAL")
    stream_realtime_interval: int = Field(3, env="STREAM_REALTIME_INTERVAL")
    stream_hot_threshold: float = Field(3500.0, env="STREAM_HOT_THRESHOLD")
    # 高热事件只在「最近被捕捉到」的一段窗口内触发实时模式，窗口过后回到定时更新
    stream_hot_window_minutes: int = Field(15, env="STREAM_HOT_WINDOW_MINUTES")

    @property
    def monitor_keywords_list(self) -> list[str]:
        return [k.strip() for k in self.monitor_keywords.split(",") if k.strip()]

    @property
    def crawler_batch_keywords_list(self) -> list[str]:
        return [k.strip() for k in (self.crawler_batch_keywords or "").split(",") if k.strip()]

    @property
    def http_sources_map(self) -> dict:
        import json
        try:
            data = json.loads(self.crawler_http_sources or "{}")
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    @property
    def official_sources_list(self) -> list[dict]:
        import json
        try:
            data = json.loads(self.official_sources or "[]")
            return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []
        except Exception:
            return []

    @property
    def public_opinion_sources_list(self) -> list[dict]:
        import json
        try:
            data = json.loads(self.public_opinion_sources or "[]")
            return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []
        except Exception:
            return []

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",")]
    
    @property
    def ai_models_list(self) -> list[dict]:
        """返回所有AI模型配置（主模型+备用模型）"""
        import json
        models = [{
            "base_url": self.ai_base_url,
            "api_key": self.ai_api_key,
            "model": self.ai_model,
            "name": "主模型"
        }]
        try:
            backups = json.loads(self.ai_backup_models)
            for i, backup in enumerate(backups, 1):
                backup["name"] = f"备用模型{i}"
                models.append(backup)
        except:
            pass
        return models

    class Config:
        env_file = os.path.join(os.path.dirname(__file__), ".env")
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
