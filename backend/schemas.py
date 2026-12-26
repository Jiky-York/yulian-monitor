from datetime import datetime
from typing import Optional
from pydantic import BaseModel, EmailStr


# ── Auth ────────────────────────────────────────────────────────────────────
class RegisterRequest(BaseModel):
    username: str
    email: EmailStr
    password: str
    role: Optional[str] = "user"  # only "admin" first user or admin-promoted


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    role: str


class RefreshRequest(BaseModel):
    refresh_token: str


# ── User ────────────────────────────────────────────────────────────────────
class UserOut(BaseModel):
    id: int
    username: str
    email: str
    role: str
    is_active: bool
    created_at: Optional[datetime]
    last_login: Optional[datetime]

    class Config:
        from_attributes = True


class UserUpdate(BaseModel):
    is_active: Optional[bool] = None
    role: Optional[str] = None


class AdminResetPasswordRequest(BaseModel):
    new_password: str


class SystemSettingsOut(BaseModel):
    jwt_algorithm: str
    jwt_expire_minutes: int
    ai_base_url: str
    ai_model: str
    ai_backup_models: str
    log_level: str
    cors_origins: str
    has_ai_api_key: bool


class SystemSettingsUpdate(BaseModel):
    jwt_expire_minutes: Optional[int] = None
    ai_base_url: Optional[str] = None
    ai_model: Optional[str] = None
    ai_backup_models: Optional[str] = None
    log_level: Optional[str] = None
    cors_origins: Optional[str] = None


# ── Article ─────────────────────────────────────────────────────────────────
class ArticleOut(BaseModel):
    id: int
    platform: str
    content: str
    keyword: str
    publish_time: Optional[str]
    likes: int
    comments: int
    shares: int
    user_id_social: Optional[str]
    source_url: Optional[str]
    crawl_time: Optional[str]
    ai_passed: bool
    ai_filter_reason: Optional[str]
    created_at: Optional[datetime]

    class Config:
        from_attributes = True


class ArticleListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[ArticleOut]


# ── AlertRule ───────────────────────────────────────────────────────────────
class AlertRuleCreate(BaseModel):
    name: str
    keywords: list[str]
    platforms: list[str] = ["微博", "抖音", "小红书"]
    threshold: int = 1
    enabled: bool = True


class AlertRuleOut(BaseModel):
    id: int
    name: str
    keywords: list[str]
    platforms: list[str]
    threshold: int
    enabled: bool
    created_by: Optional[int]
    created_at: Optional[datetime]

    class Config:
        from_attributes = True


# ── Crawler ──────────────────────────────────────────────────────────────────
class CrawlerTriggerRequest(BaseModel):
    keyword: str
    platform: str = "all"  # "all" | "微博" | "抖音" | "小红书"
    max_results: int = 10
    interactive_mode: bool = False  # True=允许手动登录，False=自动跳过


class CrawlerStatusResponse(BaseModel):
    running: bool
    last_run: Optional[str]
    last_keyword: Optional[str]
    last_count: Optional[int]
    last_error: Optional[str] = None


# ── Scheduler ────────────────────────────────────────────────────────────────
class SchedulerOnceJobRequest(BaseModel):
    job_id: str
    keyword: str
    platform: str = "all"
    max_results: int = 10
    run_date: Optional[datetime] = None
    interactive_mode: bool = False


class SchedulerIntervalJobRequest(BaseModel):
    job_id: str
    keyword: str
    platform: str = "all"
    max_results: int = 10
    interval_minutes: int = 60
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    interactive_mode: bool = False


class SchedulerCronJobRequest(BaseModel):
    job_id: str
    keyword: str
    platform: str = "all"
    max_results: int = 10
    cron_expression: Optional[str] = None
    hour: Optional[int] = None
    minute: int = 0
    day_of_week: Optional[str] = None
    interactive_mode: bool = False


class SchedulerJobInfo(BaseModel):
    job_id: str
    type: str
    keyword: str
    platform: str
    max_results: int
    created_at: datetime
    next_run_time: Optional[datetime] = None
    paused: bool = False

    class Config:
        from_attributes = True


# ── Admin Stats ───────────────────────────────────────────────────────────────
class StatsResponse(BaseModel):
    total_articles: int
    ai_passed: int
    ai_filtered: int
    platform_counts: dict
    keyword_counts: dict
    recent_24h: int
