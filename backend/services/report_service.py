from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, desc, delete, or_
from models.report import Report
from models.event import Event, EventArticle
from models.article import Article
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
import io
import logging
from utils.datetime_utils import start_of_day_bjt, now_bjt, BEIJING_TZ
from utils.ai_client import get_ai_client

logger = logging.getLogger(__name__)


class ReportService:
    """报告生成服务"""

    # L1-L3 分级响应报告体系：受灾范围圈定(L1)、资源调度(L2)、次生灾害推演(L3)
    STRUCTURED_SECTIONS = [
        ("受灾范围圈定", "受灾范围圈定（L1）", "基于监测数据初判影响范围、重点区域与受影响人群"),
        ("资源调度", "资源调度（L2）", "结合事件热度与风险等级精算所需处置力量与物资配置"),
        ("次生灾害推演", "次生灾害推演（L3）", "推演舆情扩散与潜在次生风险，给出前置处置建议"),
    ]

    @staticmethod
    async def generate_daily_report(
        db: AsyncSession,
        date: datetime,
        generated_by: Optional[int] = None,
    ) -> Report:
        """生成每日舆情简报"""
        start_date = start_of_day_bjt(date)
        end_date = start_date + timedelta(days=1)
        
        events_result = await db.execute(
            select(Event)
            .where(and_(Event.created_at >= start_date, Event.created_at < end_date))
            .order_by(desc(Event.heat_score))
            .limit(10)
        )
        events = events_result.scalars().all()
        
        articles_result = await db.execute(
            select(Article)
            .where(and_(Article.created_at >= start_date, Article.created_at < end_date))
        )
        articles = articles_result.scalars().all()
        
        content = await ReportService._generate_daily_content(
            date, list(events), list(articles)
        )
        
        report = Report(
            report_type="daily",
            title=f"{date.strftime('%Y年%m月%d日')}舆情简报",
            summary=f"共监测到 {len(events)} 个事件，{len(articles)} 篇文章",
            content=content,
            format="markdown",
            generated_by=generated_by,
            start_date=start_date,
            end_date=end_date,
        )
        db.add(report)
        await db.flush()
        return report

    @staticmethod
    async def generate_event_report(
        db: AsyncSession,
        event_id: int,
        generated_by: Optional[int] = None,
    ) -> Report:
        """生成事件快报"""
        event_result = await db.execute(select(Event).where(Event.id == event_id))
        event = event_result.scalar_one_or_none()
        
        if not event:
            raise ValueError("事件不存在")
        
        content = await ReportService._generate_event_content(event)
        
        report = Report(
            report_type="event",
            title=f"事件快报：{event.title}",
            summary=event.summary,
            content=content,
            format="markdown",
            generated_by=generated_by,
            event_id=event_id,
        )
        db.add(report)
        await db.flush()
        return report

    @staticmethod
    async def generate_weekly_report(
        db: AsyncSession,
        date: Optional[datetime] = None,
        generated_by: Optional[int] = None,
    ) -> Report:
        """生成每周舆情报告（周一 00:00 至下周一 00:00，北京时间）"""
        base = (date or now_bjt()).astimezone(BEIJING_TZ)
        start_date = start_of_day_bjt(base) - timedelta(days=base.weekday())
        end_date = start_date + timedelta(days=7)

        events, articles = await ReportService._collect_period_data(
            db, start_date, end_date
        )
        period_desc = (
            f"{start_date.strftime('%Y-%m-%d')} 至 "
            f"{(end_date - timedelta(days=1)).strftime('%Y-%m-%d')}"
        )
        title = f"{start_date.strftime('%Y年%m月%d日')}当周舆情周报"
        content = await ReportService._generate_period_content(
            "weekly", title, period_desc, events, articles
        )

        report = Report(
            report_type="weekly",
            title=title,
            summary=f"本周共监测到 {len(events)} 个事件，{len(articles)} 篇文章",
            content=content,
            format="markdown",
            generated_by=generated_by,
            start_date=start_date,
            end_date=end_date,
            meta_data={"timezone": "Asia/Shanghai", "period": period_desc},
        )
        db.add(report)
        await db.flush()
        return report

    @staticmethod
    async def generate_monthly_report(
        db: AsyncSession,
        date: Optional[datetime] = None,
        generated_by: Optional[int] = None,
    ) -> Report:
        """生成每月舆情报告（当月 1 日至次月 1 日，北京时间）"""
        base = (date or now_bjt()).astimezone(BEIJING_TZ)
        start_date = start_of_day_bjt(base).replace(day=1)
        end_date = (
            start_date.replace(year=start_date.year + 1, month=1)
            if start_date.month == 12
            else start_date.replace(month=start_date.month + 1)
        )

        events, articles = await ReportService._collect_period_data(
            db, start_date, end_date
        )
        period_desc = (
            f"{start_date.strftime('%Y-%m-%d')} 至 "
            f"{(end_date - timedelta(days=1)).strftime('%Y-%m-%d')}"
        )
        title = f"{start_date.strftime('%Y年%m月')}舆情月报"
        content = await ReportService._generate_period_content(
            "monthly", title, period_desc, events, articles
        )

        report = Report(
            report_type="monthly",
            title=title,
            summary=f"本月共监测到 {len(events)} 个事件，{len(articles)} 篇文章",
            content=content,
            format="markdown",
            generated_by=generated_by,
            start_date=start_date,
            end_date=end_date,
            meta_data={"timezone": "Asia/Shanghai", "period": period_desc},
        )
        db.add(report)
        await db.flush()
        return report

    @staticmethod
    async def generate_topic_report(
        db: AsyncSession,
        keyword: Optional[str] = None,
        event_id: Optional[int] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        generated_by: Optional[int] = None,
    ) -> Report:
        """生成专题报告（按关键词或指定事件聚焦分析，区间默认近 30 天北京时间）"""
        if not keyword and not event_id:
            raise ValueError("专题报告需要提供关键词或事件ID")

        # 默认统计区间：近 30 天（含今日），全部按北京时间换算
        if end_date is None:
            end_date = start_of_day_bjt(now_bjt()) + timedelta(days=1)
        else:
            end_date = end_date.astimezone(BEIJING_TZ)
        if start_date is None:
            start_date = end_date - timedelta(days=30)
        else:
            start_date = start_date.astimezone(BEIJING_TZ)
        if start_date >= end_date:
            raise ValueError("专题报告的开始日期需早于结束日期")

        events, articles = await ReportService._collect_period_data(
            db, start_date, end_date, keyword=keyword, event_id=event_id
        )
        period_desc = (
            f"{start_date.strftime('%Y-%m-%d')} 至 "
            f"{(end_date - timedelta(days=1)).strftime('%Y-%m-%d')}"
        )
        subject = keyword or (events[0].title if events else f"事件#{event_id}")
        title = f"专题报告：{subject}"
        content = await ReportService._generate_period_content(
            "topic", title, period_desc, events, articles, subject=subject
        )

        report = Report(
            report_type="topic",
            title=title,
            summary=f"围绕「{subject}」共监测到 {len(events)} 个事件，{len(articles)} 篇文章",
            content=content,
            format="markdown",
            generated_by=generated_by,
            event_id=event_id if not keyword else None,
            start_date=start_date,
            end_date=end_date,
            meta_data={
                "timezone": "Asia/Shanghai",
                "period": period_desc,
                "keyword": keyword,
            },
        )
        db.add(report)
        await db.flush()
        return report

    @staticmethod
    async def list_reports(
        db: AsyncSession,
        skip: int = 0,
        limit: int = 20,
        report_type: Optional[str] = None,
    ) -> tuple[List[Report], int]:
        """获取报告列表"""
        from sqlalchemy import func
        
        query = select(Report)
        if report_type:
            query = query.where(Report.report_type == report_type)
        
        count_result = await db.execute(select(func.count()).select_from(query.subquery()))
        total = count_result.scalar()
        
        query = query.order_by(desc(Report.created_at)).offset(skip).limit(limit)
        result = await db.execute(query)
        reports = result.scalars().all()
        
        return list(reports), total

    @staticmethod
    async def get_report(db: AsyncSession, report_id: int) -> Optional[Report]:
        """获取报告详情"""
        result = await db.execute(select(Report).where(Report.id == report_id))
        return result.scalar_one_or_none()

    @staticmethod
    async def delete_report(db: AsyncSession, report_id: int) -> bool:
        """删除报告"""
        report = await ReportService.get_report(db, report_id)
        if not report:
            return False

        await db.execute(delete(Report).where(Report.id == report_id))
        return True

    @staticmethod
    async def _generate_daily_content(
        date: datetime,
        events: List[Event],
        articles: List[Article],
    ) -> str:
        """使用 AI 生成每日报告内容"""
        event_summary = "\n".join([
            f"- {e.title} ({e.risk_level.value}风险，热度: {e.heat_score})"
            for e in events[:5]
        ])
        
        prompt = f"""你是专业舆情分析师。请生成 {date.strftime('%Y年%m月%d日')} 的舆情简报。

今日监测数据:
- 事件总数: {len(events)}
- 文章总数: {len(articles)}

重点事件:
{event_summary}

请按以下 Markdown 格式生成简报:

# {date.strftime('%Y年%m月%d日')}舆情简报

## 一、总体态势

（概述今日舆情整体态势）

## 二、重点事件

（列举并分析今日重点事件）

## 三、风险提示

（指出需要重点关注的风险点）

## 四、应对建议

（给出舆情应对建议）

{ReportService._structured_prompt_instruction()}
"""
        
        try:
            content = await ReportService._call_ai(prompt)
            return ReportService._ensure_structured_sections(content, events, articles)
        except Exception as e:
            logger.error(f"报告生成失败，使用静态模板降级: {e}")
            return ReportService._structured_fallback(
                f"{date.strftime('%Y年%m月%d日')}舆情简报",
                date.strftime('%Y-%m-%d'),
                events,
                articles,
            )

    @staticmethod
    async def _generate_event_content(event: Event) -> str:
        """使用 AI 生成事件报告内容"""
        prompt = f"""你是专业舆情分析师。请为以下事件生成快报。

事件信息:
- 标题: {event.title}
- 摘要: {event.summary}
- 风险等级: {event.risk_level.value}
- 文章数: {event.article_count}
- 热度: {event.heat_score}

请按以下 Markdown 格式生成事件快报:

# 事件快报：{event.title}

## 事件概况

（事件基本情况）

## 传播态势

（传播趋势分析）

## 风险研判

（风险等级及原因）

## 应对建议

（处置建议）

{ReportService._structured_prompt_instruction()}
"""
        
        try:
            content = await ReportService._call_ai(prompt)
            return ReportService._ensure_structured_sections(content, [event], [])
        except Exception as e:
            logger.error(f"事件报告生成失败，使用静态模板降级: {e}")
            return ReportService._structured_fallback(
                f"事件快报：{event.title}",
                "事件快照",
                [event],
                [],
            )

    @staticmethod
    async def _call_ai(prompt: str) -> str:
        """调用 AI API（多模型自动切换）"""
        ai_client = get_ai_client()
        return await ai_client.call(
            prompt=prompt,
            system_prompt="你是专业的舆情分析师，擅长生成专业舆情报告。",
            temperature=0.5
        )

    @staticmethod
    async def _collect_period_data(
        db: AsyncSession,
        start_date: datetime,
        end_date: datetime,
        keyword: Optional[str] = None,
        event_id: Optional[int] = None,
    ) -> tuple[List[Event], List[Article]]:
        """按北京时间区间收集事件与文章，可按关键词或事件聚焦"""
        events_query = (
            select(Event)
            .where(and_(Event.created_at >= start_date, Event.created_at < end_date))
            .order_by(desc(Event.heat_score))
            .limit(50)
        )
        articles_query = select(Article).where(
            and_(Article.created_at >= start_date, Article.created_at < end_date)
        )

        if event_id is not None:
            # 专题报告聚焦单个事件：事件本身不受区间限制，文章按区间筛选
            events_query = select(Event).where(Event.id == event_id)
            articles_query = articles_query.join(
                EventArticle, EventArticle.article_id == Article.id
            ).where(EventArticle.event_id == event_id)
        elif keyword:
            pattern = f"%{keyword}%"
            events_query = events_query.where(
                or_(Event.title.like(pattern), Event.summary.like(pattern))
            )
            articles_query = articles_query.where(
                or_(Article.content.like(pattern), Article.keyword.like(pattern))
            )

        events_result = await db.execute(events_query)
        articles_result = await db.execute(articles_query.order_by(desc(Article.created_at)).limit(500))
        return list(events_result.scalars().all()), list(articles_result.scalars().all())

    @staticmethod
    def _risk_value(event: Event) -> str:
        """兼容枚举与字符串形式的风险等级"""
        return getattr(event.risk_level, "value", None) or str(event.risk_level or "low")

    @staticmethod
    def _structured_prompt_instruction() -> str:
        """L1-L3 三段结构化分析与人工确认的通用提示词片段"""
        return """## 受灾范围圈定（L1）

（依据监测数据初判影响范围、重点区域/话题与受影响人群，列出关键数据依据）

## 资源调度（L2）

（结合事件热度与风险等级，给出处置力量、监测值班与信息核实渠道的调度建议）

## 次生灾害推演（L3）

（推演舆情扩散路径与潜在次生风险、触发条件，以及前置处置建议）

## 人工确认

（注明本报告由智能辅助决策工具自动生成，仅提供态势洞察与决策建议，不替代人类判断；L1/L2/L3 结论及高级别响应建议均须经人工确认后执行）"""

    @staticmethod
    def _static_section_blocks(
        events: List[Event], articles: List[Article]
    ) -> Dict[str, str]:
        """静态降级模板：L1/L2/L3 三段分析 + 人工确认提示"""
        high_risk = [
            e for e in events if ReportService._risk_value(e) in ("high", "critical")
        ]
        hot_events = sorted(events, key=lambda e: e.heat_score or 0, reverse=True)[:5]
        platforms = sorted({a.platform for a in articles if a.platform})
        platform_desc = "、".join(platforms[:8]) if platforms else "暂无平台数据"
        hot_desc = (
            "、".join(f"{e.title}（热度 {e.heat_score or 0:.1f}）" for e in hot_events)
            or "暂无重点事件"
        )
        high_desc = (
            "、".join(f"{e.title}（{ReportService._risk_value(e)}风险）" for e in high_risk[:5])
            or "暂无高风险事件"
        )
        team_count = min(5, max(1, len(high_risk) or 1))

        return {
            "受灾范围圈定": f"""## 受灾范围圈定（L1）

- 数据覆盖：本区间共 {len(events)} 个事件、{len(articles)} 篇文章，来源平台包括 {platform_desc}。
- 重点话题：{hot_desc}。
- 高风险事件：{high_desc}；依据监测密度与热度初步圈定影响范围，未覆盖区域需补充人工核实。""",
            "资源调度": f"""## 资源调度（L2）

- 建议优先配置 {team_count} 组分析处置力量，对热度靠前的 {min(3, len(hot_events))} 个事件实行专人跟踪。
- 高风险事件按「1 小时内核查、4 小时内反馈」节奏调度，其余事件纳入常规监测值班。
- 资源清单：舆情分析人员、监测值班、信息核实与报送渠道（按实际编制人工确认后执行）。""",
            "次生灾害推演": """## 次生灾害推演（L3）

- 推演路径：热点事件持续发酵 → 跨平台转载 → 情绪极化或谣言扩散 → 次生舆情与线下影响。
- 关键触发条件：文章数快速增长、热度突破 80、可信度低于 60 且负面情绪上升。
- 前置措施：提前准备核查口径、辟谣素材与信息发布渠道，并随 L1/L2 结论动态修正推演结果。""",
            "人工确认": """## 人工确认

> 本报告由智能辅助决策工具自动生成，仅提供态势洞察与决策建议，不替代人类判断。L1 受灾范围圈定、L2 资源调度、L3 次生灾害推演结论及高级别响应建议，均须经人工确认后方可执行。""",
        }

    @staticmethod
    def _ensure_structured_sections(
        content: str,
        events: List[Event],
        articles: List[Article],
    ) -> str:
        """AI 输出缺章时，用静态模板补齐三段分析与人工确认提示"""
        blocks = ReportService._static_section_blocks(events, articles)
        keys = [key for key, _heading, _desc in ReportService.STRUCTURED_SECTIONS]
        keys.append("人工确认")
        parts = [content.rstrip()]
        added = False
        for key in keys:
            if key not in content:
                parts.extend(["", blocks[key]])
                added = True
        return "\n".join(parts) + "\n" if added else content

    @staticmethod
    def _structured_fallback(
        title: str,
        period_desc: str,
        events: List[Event],
        articles: List[Article],
        subject: Optional[str] = None,
    ) -> str:
        """AI 调用失败时的静态降级报告"""
        blocks = ReportService._static_section_blocks(events, articles)
        high_risk = [
            e for e in events if ReportService._risk_value(e) in ("high", "critical")
        ]
        negative = [e for e in events if (e.sentiment_score or 0) < -0.3]
        subject_line = f"\n专题聚焦：{subject}。" if subject else ""
        parts = [
            f"# {title}",
            "",
            f"> 统计区间（北京时间）：{period_desc}",
            "> 生成方式：AI 服务暂不可用，本报告由静态模板降级生成，结论需人工复核。",
            "",
            "## 总体态势",
            "",
            f"本区间共监测到 {len(events)} 个事件、{len(articles)} 篇文章，"
            f"其中高风险及以上事件 {len(high_risk)} 个，负面情绪明显事件 {len(negative)} 个。{subject_line}",
        ]
        for key in ["受灾范围圈定", "资源调度", "次生灾害推演", "人工确认"]:
            parts.extend(["", blocks[key]])
        return "\n".join(parts) + "\n"

    @staticmethod
    def _build_data_summary(
        events: List[Event], articles: List[Article], subject: Optional[str] = None
    ) -> str:
        """把监测数据压缩为提示词可用的统计摘要"""
        high_risk = [
            e for e in events if ReportService._risk_value(e) in ("high", "critical")
        ]
        platforms: Dict[str, int] = {}
        for a in articles:
            platforms[a.platform] = platforms.get(a.platform, 0) + 1
        platform_desc = "、".join(
            f"{name}({count})" for name, count in sorted(
                platforms.items(), key=lambda item: item[1], reverse=True
            )[:8]
        ) or "暂无平台数据"
        event_desc = "\n".join(
            f"- {e.title}（{ReportService._risk_value(e)}风险，热度 {e.heat_score or 0:.1f}，"
            f"文章 {e.article_count or 0} 篇，可信度 {e.credibility_score or 0}）"
            for e in events[:10]
        ) or "暂无事件数据"
        subject_line = f"- 专题聚焦: {subject}\n" if subject else ""
        return (
            f"{subject_line}- 事件总数: {len(events)}\n"
            f"- 文章总数: {len(articles)}\n"
            f"- 高风险及以上事件: {len(high_risk)}\n"
            f"- 平台分布: {platform_desc}\n\n"
            f"重点事件:\n{event_desc}"
        )

    @staticmethod
    async def _generate_period_content(
        report_type: str,
        title: str,
        period_desc: str,
        events: List[Event],
        articles: List[Article],
        subject: Optional[str] = None,
    ) -> str:
        """生成周报/月报/专题报告内容，AI 失败时静态降级"""
        type_name = {
            "weekly": "舆情周报",
            "monthly": "舆情月报",
            "topic": "专题报告",
        }.get(report_type, "舆情报告")
        data_summary = ReportService._build_data_summary(events, articles, subject)
        prompt = f"""你是专业舆情分析师。请生成一份{type_name}，统计区间（北京时间）为 {period_desc}。

监测数据:
{data_summary}

请按以下 Markdown 格式生成报告，务必保留 L1/L2/L3 三段结构化分析与人工确认章节:

# {title}

## 一、总体态势

（概述区间内舆情整体态势、重点事件与趋势）

{ReportService._structured_prompt_instruction()}
"""
        try:
            content = await ReportService._call_ai(prompt)
            return ReportService._ensure_structured_sections(content, events, articles)
        except Exception as e:
            logger.error(f"{type_name}生成失败，使用静态模板降级: {e}")
            return ReportService._structured_fallback(
                title, period_desc, events, articles, subject
            )

    @staticmethod
    def _markdown_lines(content: str) -> List[tuple]:
        """把简易 Markdown 解析为 (类型, 文本) 列表，供 PDF/Word 导出复用"""
        lines = []
        for raw in (content or "").splitlines():
            line = raw.rstrip()
            if not line.strip():
                continue
            stripped = line.strip()
            text = stripped.replace("**", "").replace("`", "")
            if stripped.startswith("#"):
                level = len(stripped) - len(stripped.lstrip("#"))
                lines.append(("heading", min(level, 4), text.lstrip("#").strip()))
            elif stripped.startswith(("- ", "* ", "+ ")):
                lines.append(("bullet", 0, stripped[2:].strip()))
            elif stripped.startswith("> "):
                lines.append(("quote", 0, stripped[2:].strip()))
            else:
                lines.append(("paragraph", 0, text))
        return lines

    @staticmethod
    def build_pdf(title: str, content: str) -> bytes:
        """将 Markdown 报告渲染为 PDF（中文使用 STSong-Light CID 字体）"""
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

        # 注册中文 CID 字体，避免中文乱码（reportlab 内置 Adobe 中文字体）
        font_name = "STSong-Light"
        if font_name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(UnicodeCIDFont(font_name))

        styles = {
            1: ParagraphStyle("H1", fontName=font_name, fontSize=18, leading=26, spaceAfter=10),
            2: ParagraphStyle("H2", fontName=font_name, fontSize=14, leading=22, spaceBefore=8, spaceAfter=6),
            3: ParagraphStyle("H3", fontName=font_name, fontSize=12, leading=20, spaceBefore=6, spaceAfter=4),
            4: ParagraphStyle("H4", fontName=font_name, fontSize=11, leading=18, spaceBefore=4, spaceAfter=3),
        }
        normal = ParagraphStyle("NormalCN", fontName=font_name, fontSize=10, leading=17, spaceAfter=4)
        bullet = ParagraphStyle("BulletCN", fontName=font_name, fontSize=10, leading=17, leftIndent=12, spaceAfter=3)
        quote = ParagraphStyle("QuoteCN", fontName=font_name, fontSize=9, leading=15, leftIndent=12, textColor="#555555", spaceAfter=4)

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            title=title or "舆情报告",
            leftMargin=20 * mm,
            rightMargin=20 * mm,
            topMargin=18 * mm,
            bottomMargin=18 * mm,
        )
        story = []
        for item in ReportService._markdown_lines(content):
            kind, level, text = item
            # Paragraph 会把 & < > 当作标记，需转义后再渲染
            safe = (
                text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            ) or " "
            if kind == "heading":
                story.append(Paragraph(safe, styles[level]))
            elif kind == "bullet":
                story.append(Paragraph(f"• {safe}", bullet))
            elif kind == "quote":
                story.append(Paragraph(safe, quote))
            else:
                story.append(Paragraph(safe, normal))
            story.append(Spacer(1, 2))
        if not story:
            story = [Paragraph("（报告内容为空）", normal)]
        doc.build(story)
        return buffer.getvalue()

    @staticmethod
    def build_docx(title: str, content: str) -> bytes:
        """将 Markdown 报告渲染为 Word 文档（.docx）"""
        from docx import Document
        from docx.shared import Pt
        from docx.oxml.ns import qn

        document = Document()
        # 设置中文字体，保证 Word 中中文正常显示
        style = document.styles["Normal"]
        style.font.name = "宋体"
        style.font.size = Pt(11)
        style.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")

        for item in ReportService._markdown_lines(content):
            kind, level, text = item
            if kind == "heading":
                document.add_heading(text, level=min(level, 4))
            elif kind == "bullet":
                document.add_paragraph(text, style="List Bullet")
            elif kind == "quote":
                document.add_paragraph(text, style="Intense Quote")
            else:
                document.add_paragraph(text)
        buffer = io.BytesIO()
        document.save(buffer)
        return buffer.getvalue()
