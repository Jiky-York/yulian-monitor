"""
预警规则求值引擎

业务闭环：真实平台采集 -> 智能过滤 -> 事件归并 -> 风险评估 -> 规则求值
         -> 预警记录/通知 -> 预警处置 -> 报告生成

本模块由采集线程或 admin 手工触发，自建异步引擎与会话；只读聚合指标
（文章数、平台数、热度、事件风险等级、情绪强度），不读取原文与用户标识，
写入的预警描述与通知内容也只含聚合指标（数据可用不可见）。

求值过程批量取数、内存判定、按规则小事务提交，避免 N+1 查询与超大事务；
单条规则失败只降级跳过，整体异常只记日志并返回 0，绝不影响采集主流程。
"""
import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from models.article import Article
from models.event import Event, RiskLevel
from models.warning import WarningRecord, WarningRule
from services.warning_service import WarningService, _to_float, _to_int
from utils.datetime_utils import BEIJING_TZ, now_bjt

logger = logging.getLogger("MonitoringCrawler")

# 幂等窗口：同规则 + 同事件/关键词在该时间内不重复告警
DEDUP_MINUTES = 60
MAX_RULES = 100
MAX_WINDOW_HOURS = 24 * 30
MAX_ARTICLE_BUCKETS = 5000
MAX_EVENTS = 500
MAX_RECENT_RECORDS = 2000
MAX_WARNINGS_PER_RUN = 20
MAX_SUBJECTS_PER_RULE = 3
MAX_NOTIFICATIONS_PER_WARNING = 3
MAX_KEYWORDS = 20
MAX_PLATFORMS = 20

# 事件风险等级 -> 归一化风险分，容忍枚举/字符串/None
_RISK_SCORE = {
    RiskLevel.low.value: 0.25,
    RiskLevel.medium.value: 0.5,
    RiskLevel.high.value: 0.75,
    RiskLevel.critical.value: 1.0,
}

# 通知渠道 -> 角色组收件方（只写渠道与角色组，绝不写个人账号/手机号/邮箱）
_RECIPIENT_BY_METHOD = {
    "system": "system_inbox",
    "in_app": "system_inbox",
    "站内": "system_inbox",
    "email": "admin_group",
    "mail": "admin_group",
    "sms": "duty_team",
    "webhook": "duty_team",
}
_KNOWN_METHODS = ("system", "in_app", "email", "sms", "webhook")


def _run_sync(coro_factory):
    """同步上下文中执行异步逻辑；若已在事件循环内则换线程，避免 asyncio.run 报错"""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro_factory())
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(coro_factory())).result()


def _as_aware(value: Optional[datetime]) -> Optional[datetime]:
    """统一时间口径：数据库返回的朴素时间按北京时间补齐时区"""
    if value is None or not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=BEIJING_TZ)
    return value


def _window_hours(rule: WarningRule) -> int:
    """规则时间窗口（小时），容忍 None / 越界值"""
    hours = _to_int(rule.time_window) or 24
    return max(1, min(hours, MAX_WINDOW_HOURS))


def _normalize_list(raw: Any, limit: int) -> List[str]:
    """归一化 JSON 列表字段，去重并限长"""
    if not isinstance(raw, (list, tuple, set)):
        return []
    items: List[str] = []
    for value in raw:
        if not isinstance(value, str):
            continue
        text = value.strip()
        if text and text not in items:
            items.append(text)
        if len(items) >= limit:
            break
    return items


def _risk_score_of(level: Any) -> float:
    """事件风险等级归一化，枚举/字符串/None 均安全"""
    value = getattr(level, "value", level)
    if value is None:
        return 0.0
    return _RISK_SCORE.get(str(value).lower(), 0.0)


def _notification_targets(raw: Any) -> List[Tuple[str, str]]:
    """根据规则的通知方式生成 (渠道, 角色组收件方)，缺省为站内通知"""
    methods = _normalize_list(raw, MAX_NOTIFICATIONS_PER_WARNING)
    if not methods:
        return [("system", "system_inbox")]
    targets: List[Tuple[str, str]] = []
    for name in methods:
        key = name.lower()
        method = key if key in _KNOWN_METHODS else "system"
        recipient = _RECIPIENT_BY_METHOD.get(key, "system_inbox")
        pair = (method, recipient)
        if pair not in targets:
            targets.append(pair)
    return targets[:MAX_NOTIFICATIONS_PER_WARNING]


async def _load_article_buckets(session: AsyncSession, since: datetime) -> List[tuple]:
    """
    一次性按（关键词、平台、小时桶）聚合窗口内文章数与热度，
    避免逐规则查询造成 N+1；窗口判定在内存中按小时桶完成。
    """
    bucket = func.date_trunc("hour", Article.created_at)
    heat_expr = (
        func.coalesce(Article.likes, 0)
        + func.coalesce(Article.comments, 0) * 2
        + func.coalesce(Article.shares, 0) * 3
    )
    stmt = (
        select(
            Article.keyword,
            Article.platform,
            bucket,
            func.count(Article.id),
            func.sum(heat_expr),
        )
        .where(Article.created_at >= since, Article.ai_passed == True)
        .group_by(Article.keyword, Article.platform, bucket)
        .limit(MAX_ARTICLE_BUCKETS)
    )
    rows = (await session.execute(stmt)).all()
    return [
        (
            (row[0] or "").lower(),
            (row[1] or "").lower(),
            _as_aware(row[2]),
            _to_int(row[3]),
            _to_float(row[4]),
        )
        for row in rows
    ]


async def _load_events(session: AsyncSession, since: datetime) -> List[Dict[str, Any]]:
    """一次性读取窗口内事件的聚合字段，不加载原文与关联文章"""
    stmt = (
        select(
            Event.id,
            Event.title,
            Event.summary,
            Event.category,
            Event.risk_level,
            Event.heat_score,
            Event.sentiment_score,
            Event.article_count,
            Event.created_at,
            Event.last_seen_at,
        )
        .where(or_(Event.created_at >= since, Event.last_seen_at >= since))
        .order_by(Event.created_at.desc())
        .limit(MAX_EVENTS)
    )
    rows = (await session.execute(stmt)).all()
    events: List[Dict[str, Any]] = []
    for row in rows:
        events.append({
            "id": row[0],
            "title": row[1] or "",
            "text": " ".join(
                part for part in (row[1], row[2], row[3]) if isinstance(part, str)
            ).lower(),
            "risk_score": _risk_score_of(row[4]),
            "heat_score": _to_float(row[5]),
            "sentiment_intensity": min(1.0, abs(_to_float(row[6]))),
            "article_count": _to_int(row[7]),
            "created_at": _as_aware(row[8]),
            "last_seen_at": _as_aware(row[9]),
        })
    return events


async def _load_recent_keys(session: AsyncSession, since: datetime) -> Set[tuple]:
    """一次性读取幂等窗口内的预警记录，构造去重键集合"""
    stmt = (
        select(
            WarningRecord.rule_id,
            WarningRecord.event_id,
            WarningRecord.title,
            WarningRecord.created_at,
        )
        .where(WarningRecord.created_at >= since)
        .limit(MAX_RECENT_RECORDS)
    )
    rows = (await session.execute(stmt)).all()
    keys: Set[tuple] = set()
    for row in rows:
        created_at = _as_aware(row[3])
        if created_at is None or created_at < since:
            continue
        keys.add(WarningService.build_dedup_key(row[0], row[1], row[2] or ""))
    return keys


def _bucket_matches(
    bucket: tuple,
    keywords: List[str],
    platforms: Set[str],
    window_start: datetime,
) -> bool:
    """文章聚合桶是否落在本规则的时间窗口、关键词与平台范围内"""
    _, platform, bucket_time, _, _ = bucket
    if bucket_time is None or bucket_time < window_start:
        return False
    if platforms and platform not in platforms:
        return False
    keyword = bucket[0]
    if not keyword:
        # 采集数据缺少关键词时不误命中带关键词的规则
        return not keywords
    if not keywords:
        return True
    return any(kw.lower() in keyword or keyword in kw.lower() for kw in keywords)


def _event_matches(
    event: Dict[str, Any],
    keywords: List[str],
    window_start: datetime,
) -> bool:
    """事件标题/摘要/分类是否命中规则关键词且处于窗口内"""
    event_time = event.get("last_seen_at") or event.get("created_at")
    if event_time is None or event_time < window_start:
        return False
    if not keywords:
        return True
    return any(kw.lower() in event["text"] for kw in keywords)


def _build_subjects(
    rule: WarningRule,
    keywords: List[str],
    events: List[Dict[str, Any]],
    window_start: datetime,
) -> List[Dict[str, Any]]:
    """构造告警主体：优先按命中事件，无事件时降级为关键词级聚合告警"""
    matched = [
        event for event in events
        if _event_matches(event, keywords, window_start)
    ][:MAX_SUBJECTS_PER_RULE]
    if matched:
        return [{
            "event_id": event["id"],
            "event_title": event["title"],
            "event_risk_score": event["risk_score"],
            "event_heat": event["heat_score"],
            "sentiment_intensity": event["sentiment_intensity"],
            "has_sentiment_data": True,
            "event_article_count": event["article_count"],
        } for event in matched]

    label = "、".join(keywords[:2]) if keywords else "全部关键词"
    return [{
        "event_id": None,
        "event_title": label,
        "event_risk_score": 0.0,
        "event_heat": 0.0,
        "sentiment_intensity": 0.0,
        # 无事件时缺少情绪数据，情绪阈值降级为不限制
        "has_sentiment_data": False,
        "event_article_count": 0,
    }]


def _make_title(rule: WarningRule, subject: Dict[str, Any]) -> str:
    """预警标题；关键词级告警用稳定标题参与去重"""
    name = (rule.name or "预警规则").strip()
    if subject["event_id"] is not None:
        return f"【{name}】事件预警：{subject['event_title']}"[:256]
    return f"【{name}】关键词「{subject['event_title']}」触发预警"[:256]


def _make_description(
    rule: WarningRule,
    subject: Dict[str, Any],
    article_count: int,
    platform_count: int,
    avg_heat: float,
    evaluation: Dict[str, Any],
    window_hours: int,
) -> str:
    """预警描述只写聚合指标与命中原因，不写原文、用户 ID 或个人敏感信息"""
    parts = [
        f"规则「{rule.name or '预警规则'}」命中：近 {window_hours} 小时窗口内命中文章 {article_count} 条，"
        f"覆盖平台 {platform_count} 个，篇均热度 {avg_heat:.1f}，风险分 {evaluation['risk_score']:.2f}。",
    ]
    if subject["event_id"] is not None:
        parts.append(
            f"关联事件聚合文章 {subject['event_article_count']} 条；"
            f"命中原因：{'；'.join(evaluation['reasons'])}。"
        )
    else:
        parts.append(f"命中原因：{'；'.join(evaluation['reasons'])}。")
    parts.append("本记录仅含聚合指标，不含原文与用户标识（数据可用不可见）。")
    return "".join(parts)


async def _evaluate_one_rule(
    session: AsyncSession,
    rule: WarningRule,
    now: datetime,
    buckets: List[tuple],
    events: List[Dict[str, Any]],
    recent_keys: Set[tuple],
) -> int:
    """求值单条规则并小事务落库，返回新增预警数"""
    keywords = _normalize_list(rule.keywords, MAX_KEYWORDS)
    platforms = {item.lower() for item in _normalize_list(rule.platforms, MAX_PLATFORMS)}
    window_hours = _window_hours(rule)
    window_start = now - timedelta(hours=window_hours)

    matched_buckets = [
        bucket for bucket in buckets
        if _bucket_matches(bucket, keywords, platforms, window_start)
    ]
    article_count = sum(bucket[3] for bucket in matched_buckets)
    heat_total = sum(bucket[4] for bucket in matched_buckets)
    avg_heat = heat_total / article_count if article_count else 0.0
    platform_count = len({bucket[1] for bucket in matched_buckets})

    subjects = _build_subjects(rule, keywords, events, window_start)
    created = 0
    for subject in subjects:
        metrics = {
            "article_count": article_count,
            "heat_score": max(avg_heat, subject["event_heat"]),
            "event_risk_score": subject["event_risk_score"],
            "sentiment_intensity": subject["sentiment_intensity"],
            "has_sentiment_data": subject["has_sentiment_data"],
        }
        evaluation = WarningService.evaluate_rule(rule, metrics)
        if not evaluation["matched"]:
            continue

        title = _make_title(rule, subject)
        key = WarningService.build_dedup_key(rule.id, subject["event_id"], title)
        if key in recent_keys:
            # 幂等：同规则 + 同事件/关键词 + 近 DEDUP_MINUTES 分钟不重复
            continue

        description = _make_description(
            rule, subject, article_count, platform_count, avg_heat,
            evaluation, window_hours,
        )
        record = await WarningService.create_warning_record(
            session,
            rule_id=rule.id,
            event_id=subject["event_id"],
            title=title,
            description=description,
            risk_level=evaluation["risk_level"],
        )
        # 站内通知落库即视为送达；外部渠道只登记待发送，不写个人联系方式
        content = (
            f"预警规则「{rule.name or '预警规则'}」触发：命中文章 {article_count} 条，"
            f"覆盖平台 {platform_count} 个，风险等级 {evaluation['risk_level']}，"
            f"预警记录 #{record.id}。仅含聚合指标，不含原文与用户标识。"
        )
        for method, recipient in _notification_targets(rule.notification_methods):
            is_system = method in ("system", "in_app")
            await WarningService.create_warning_notification(
                session,
                warning_id=record.id,
                notification_method=method,
                recipient=recipient,
                content=content,
                sent=is_system,
                sent_at=now if is_system else None,
            )

        # 幂等键同时在本轮生效，避免同一次求值中重复落库
        recent_keys.add(key)
        await session.commit()
        created += 1
        logger.info(
            "[WarningEngine] 规则 id=%s 命中，新增预警 id=%s，风险等级=%s，文章=%s",
            rule.id, record.id, evaluation["risk_level"], article_count,
        )
    return created


async def _async_evaluate(db_url: str) -> int:
    """自建引擎与会话执行批量求值，异常由外层统一降级"""
    engine = create_async_engine(db_url, echo=False)
    Session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    created_total = 0
    try:
        async with Session() as session:
            now = now_bjt()
            rules = list((await session.execute(
                select(WarningRule)
                .where(WarningRule.enabled == True)
                .order_by(WarningRule.id)
                .limit(MAX_RULES)
            )).scalars().all())
            if not rules:
                return 0

            max_window = min(max(_window_hours(rule) for rule in rules), MAX_WINDOW_HOURS)
            buckets = await _load_article_buckets(session, now - timedelta(hours=max_window))
            events = await _load_events(session, now - timedelta(hours=max_window))
            recent_keys = await _load_recent_keys(
                session, now - timedelta(minutes=DEDUP_MINUTES)
            )

            for rule in rules:
                if created_total >= MAX_WARNINGS_PER_RUN:
                    logger.info("[WarningEngine] 达到单轮预警上限 %s，剩余规则下轮再求值", MAX_WARNINGS_PER_RUN)
                    break
                try:
                    created_total += await _evaluate_one_rule(
                        session, rule, now, buckets, events, recent_keys
                    )
                except Exception as exc:
                    # 单条规则失败只跳过，不影响其它规则与采集流程
                    await session.rollback()
                    logger.warning("[WarningEngine] 规则 id=%s 求值失败：%s", rule.id, exc, exc_info=True)
            return created_total
    finally:
        await engine.dispose()


def evaluate_rules(db_url: str) -> int:
    """
    同步入口：读取启用规则，按窗口内文章数/事件风险/情绪/热度等指标求值，
    命中则幂等创建 WarningRecord 与 WarningNotification，返回本次新增预警数。

    异常自行捕获并记录日志，绝不向外抛出（采集流程可安全直接调用）。
    """
    if not db_url:
        logger.warning("[WarningEngine] 未配置数据库地址，跳过规则求值")
        return 0
    try:
        return _to_int(_run_sync(lambda: _async_evaluate(db_url)))
    except Exception as exc:
        logger.error("[WarningEngine] 规则求值失败：%s", exc, exc_info=True)
        return 0
