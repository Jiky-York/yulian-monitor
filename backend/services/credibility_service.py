"""
可信度评分服务 - 六维度时空核验与可信度量化
"""
import logging
import math
import re
import json
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from models.article import Article
from utils.ai_client import get_ai_client
from utils.datetime_utils import BEIJING_TZ, now_bjt
from utils.geo_utils import GeoUtils

logger = logging.getLogger(__name__)


class CredibilityService:
    """可信度评分服务（六维加权 + 可解释证据）"""

    # 信源类型权重
    SOURCE_WEIGHTS = {
        "官方": 95,
        "媒体": 80,
        "认证": 65,
        "普通": 35,
    }

    # 六维度权重（合计 1.0，可按业务需要调整）
    WEIGHTS = {
        "source": 0.22,        # 信源权威度
        "verification": 0.20,  # 多源交叉验证
        "spatial": 0.15,       # 地理空间一致性
        "feature": 0.15,       # 内容特征符合度
        "temporal": 0.15,      # 时序逻辑性
        "propagation": 0.13,   # 传播合理性
    }

    # 维度中文名与说明，用于前端「可信度快照」
    DIMENSION_META = {
        "source": {
            "name": "信源权威度",
            "description": "依据发布平台与账号类型（官方/媒体/认证/普通）评估信源质量",
        },
        "verification": {
            "name": "多源交叉验证",
            "description": "依据报道数量与平台覆盖度评估信息被独立印证的程度",
        },
        "spatial": {
            "name": "地理空间一致性",
            "description": "综合地理线索覆盖、多源地点一致性与事件描述地点匹配度",
        },
        "feature": {
            "name": "内容特征符合度",
            "description": "由AI研判细节丰富度、情绪化、内容互证与常识逻辑",
        },
        "temporal": {
            "name": "时序逻辑性",
            "description": "核查发布时间倒置、首末间隔与距当前北京时间的时效距离",
        },
        "propagation": {
            "name": "传播合理性",
            "description": "核查点赞/评论/转发的量级、比例与异常爆发特征",
        },
    }

    @staticmethod
    async def calculate_credibility(
        articles: List[Article],
        event_description: str
    ) -> Dict[str, Any]:
        """
        计算事件可信度快照（六维度可解释版）

        返回格式：
        {
            "overall_score": 62,
            "source_score": 35,
            "verification_score": 70,
            "spatial_score": 85,
            "feature_score": 78,
            "temporal_score": 66,
            "propagation_score": 71,
            "authority_score": 35,
            "conclusion": "...",
            "credibility_conclusion": "...",
            "dimensions": {...},
            "details": {"source_analysis": {...}, ..., "propagation_analysis": {...}}
        }
        """
        if not articles:
            return CredibilityService._empty_snapshot()

        description = CredibilityService._text(event_description)

        # 1. 信源分 - 基于用户类型和平台（增强版）
        source_result = CredibilityService._calculate_source_score_detailed(articles)

        # 2. 交叉验证分 - 基于文章数量和平台多样性（增强版）
        verification_result = CredibilityService._calculate_verification_score_detailed(articles)

        # 3. 空间验证分 - 基于IP属地、正文地名与坐标（六维改造版）
        spatial_result = CredibilityService._calculate_spatial_score_detailed(articles, description)

        # 4. 特征识别分 - 使用AI分析内容真实性（增强版）
        feature_result = await CredibilityService._calculate_feature_score_detailed(articles, description)

        # 5. 时序逻辑分 - 发布时间解析与倒置/间隔/时效核查
        temporal_result = CredibilityService._calculate_temporal_score_detailed(articles)

        # 6. 传播合理性分 - 互动量级、比例与异常爆发核查
        propagation_result = CredibilityService._calculate_propagation_score_detailed(articles)

        results = {
            "source": source_result,
            "verification": verification_result,
            "spatial": spatial_result,
            "feature": feature_result,
            "temporal": temporal_result,
            "propagation": propagation_result,
        }

        # 综合评分（六维加权平均，权重可配置）
        overall_score = CredibilityService._clamp_score(sum(
            CredibilityService._safe_number(results[key].get("score"))
            * CredibilityService.WEIGHTS[key]
            for key in CredibilityService.WEIGHTS
        ))

        conclusion = CredibilityService._generate_conclusion(
            overall_score,
            source_result["score"],
            verification_result["score"],
            spatial_result["score"],
            feature_result["score"],
            temporal_result["score"],
            propagation_result["score"],
        )

        return {
            "overall_score": overall_score,
            "source_score": source_result["score"],
            "verification_score": verification_result["score"],
            "spatial_score": spatial_result["score"],
            "feature_score": feature_result["score"],
            "temporal_score": temporal_result["score"],
            "propagation_score": propagation_result["score"],
            # 兼容别名：信源权威度、可信度结论（与 events 表字段同名）
            "authority_score": source_result["score"],
            "conclusion": conclusion,
            "credibility_conclusion": conclusion,
            "article_count": len(articles),
            "platform_count": len({
                CredibilityService._text(CredibilityService._attr(a, "platform")) or "未知"
                for a in articles
            }),
            "weights": dict(CredibilityService.WEIGHTS),
            "dimensions": CredibilityService._build_dimensions(results),
            "details": {
                "source_analysis": source_result["analysis"],
                "verification_analysis": verification_result["analysis"],
                "spatial_analysis": spatial_result["analysis"],
                "feature_analysis": feature_result["analysis"],
                "temporal_analysis": temporal_result["analysis"],
                "propagation_analysis": propagation_result["analysis"],
            }
        }

    # ── 通用防护工具 ────────────────────────────────────────────────────
    @staticmethod
    def _text(value: Any, default: str = "") -> str:
        """安全转字符串，避免 None / 非字符串对象导致崩溃"""
        if value is None:
            return default
        if isinstance(value, str):
            return value
        try:
            return str(value)
        except Exception:
            return default

    @staticmethod
    def _attr(obj: Any, name: str, default: Any = None) -> Any:
        """安全取属性，兼容字段缺失的字典式/模拟对象"""
        try:
            return getattr(obj, name, default)
        except Exception:
            return default

    @staticmethod
    def _safe_number(value: Any, default: float = 0.0) -> float:
        """安全转非负有限数值，用于所有除法与比值计算"""
        if value is None or isinstance(value, bool):
            return default
        try:
            number = float(value)
        except (TypeError, ValueError):
            return default
        if not math.isfinite(number):
            return default
        return max(0.0, number)

    @staticmethod
    def _clamp_score(score: Any) -> int:
        """把任意输入收敛到 0-100 的整数分"""
        return max(0, min(100, int(round(CredibilityService._safe_number(score)))))

    @staticmethod
    def _to_bjt(value: Any) -> Optional[datetime]:
        """统一为北京时间 aware datetime；naive 视为北京时间，aware 做时区转换"""
        if not isinstance(value, datetime):
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=BEIJING_TZ)
        try:
            return value.astimezone(BEIJING_TZ)
        except (ValueError, OverflowError):
            return None

    @staticmethod
    def _parse_publish_time(value: Any, now: Optional[datetime] = None) -> Optional[datetime]:
        """
        解析发布时间，统一返回北京时间 aware datetime

        支持：刚刚 / N分钟前 / N小时前 / N天前 / 今天 HH:MM / 昨天 HH:MM、
        MM月DD日 HH:MM、MM-DD HH:MM、YYYY-MM-DD HH:MM、YYYY年MM月DD日、
        ISO（含 Z 与时区偏移）、datetime 对象；未知/无法解析返回 None
        """
        current = now or now_bjt()
        if isinstance(value, datetime):
            return CredibilityService._to_bjt(value)

        text = CredibilityService._text(value).strip()
        if not text or text in ("未知", "不详", "暂无", "无", "null", "None", "-"):
            return None
        if "刚刚" in text or "刚才" in text or "方才" in text:
            return current

        # 相对时间：N分钟前 / N小时前 / N天前
        match = re.search(r'(\d+)\s*分钟前', text)
        if match:
            return current - timedelta(minutes=int(match.group(1)))
        match = re.search(r'(\d+)\s*小时前', text)
        if match:
            return current - timedelta(hours=int(match.group(1)))
        match = re.search(r'(\d+)\s*天前', text)
        if match:
            return current - timedelta(days=int(match.group(1)))

        # ISO / 标准日期时间优先（fromisoformat 同时支持空格分隔与 T 分隔）
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return CredibilityService._to_bjt(parsed)
        except (ValueError, TypeError):
            pass

        today = current.date()
        day_offset = 0
        if "前天" in text:
            day_offset = -2
        elif "昨天" in text or "昨日" in text:
            day_offset = -1
        elif "今天" in text or "今日" in text:
            day_offset = 0

        # 今天/昨天 HH:MM
        match = re.search(r'(\d{1,2}):(\d{2})', text)
        if match and ("今天" in text or "今日" in text or "昨天" in text or "昨日" in text or "前天" in text):
            try:
                return datetime.combine(
                    today + timedelta(days=day_offset),
                    datetime.min.time().replace(hour=int(match.group(1)), minute=int(match.group(2))),
                    tzinfo=BEIJING_TZ,
                )
            except ValueError:
                return None

        # YYYY年MM月DD日 / YYYY-MM-DD HH:MM / YYYY/MM/DD
        match = re.search(r'(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})[日]?(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?', text)
        if match:
            try:
                return datetime(
                    int(match.group(1)), int(match.group(2)), int(match.group(3)),
                    int(match.group(4) or 0), int(match.group(5) or 0), int(match.group(6) or 0),
                    tzinfo=BEIJING_TZ,
                )
            except ValueError:
                return None

        # MM月DD日 HH:MM / MM-DD HH:MM（无年份，按当前年份推断，未来时间回退一年）
        match = re.search(r'(\d{1,2})[-/月](\d{1,2})[日]?(?:\s+(\d{1,2}):(\d{2}))?', text)
        if match:
            try:
                parsed = datetime(
                    current.year, int(match.group(1)), int(match.group(2)),
                    int(match.group(3) or 0), int(match.group(4) or 0),
                    tzinfo=BEIJING_TZ,
                )
                if parsed > current + timedelta(days=1):
                    parsed = parsed.replace(year=current.year - 1)
                return parsed
            except ValueError:
                return None
        return None

    @staticmethod
    def _build_dimensions(results: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        """组装前端快照所需的每维 score/weight/说明/理由"""
        dimensions = {}
        for key, weight in CredibilityService.WEIGHTS.items():
            meta = CredibilityService.DIMENSION_META.get(key, {"name": key, "description": ""})
            result = results.get(key) or {}
            analysis = result.get("analysis") or {}
            reason = analysis.get("reason") if isinstance(analysis, dict) else ""
            dimensions[key] = {
                "key": key,
                "name": meta["name"],
                "label": meta["name"],
                "score": CredibilityService._clamp_score(result.get("score")),
                "weight": weight,
                "weight_percent": round(weight * 100, 1),
                "description": meta["description"],
                "说明": meta["description"],
                "reason": reason or "暂无分析",
                "analysis": analysis,
            }
        return dimensions

    @staticmethod
    def _empty_snapshot() -> Dict[str, Any]:
        """无数据时的完整六维返回结构（保持旧调用方不报错）"""
        zero = {"score": 0, "analysis": {"reason": "无数据，无法评估"}}
        results = {key: zero for key in CredibilityService.WEIGHTS}
        return {
            "overall_score": 0,
            "source_score": 0,
            "verification_score": 0,
            "spatial_score": 0,
            "feature_score": 0,
            "temporal_score": 0,
            "propagation_score": 0,
            "authority_score": 0,
            "conclusion": "无数据",
            "credibility_conclusion": "无数据",
            "article_count": 0,
            "platform_count": 0,
            "weights": dict(CredibilityService.WEIGHTS),
            "dimensions": CredibilityService._build_dimensions(results),
            "details": {f"{key}_analysis": {} for key in CredibilityService.WEIGHTS},
        }

    # ── 维度1：信源权威度 ───────────────────────────────────────────────
    @staticmethod
    def _calculate_source_score(articles: List[Article]) -> int:
        """计算信源分（简化版）"""
        result = CredibilityService._calculate_source_score_detailed(articles)
        return result["score"]

    @staticmethod
    def _calculate_source_score_detailed(articles: List[Article]) -> Dict[str, Any]:
        """计算信源分（详细版）"""
        if not articles:
            return {"score": 0, "analysis": {"reason": "无文章数据，无法评估信源"}}

        scores = []
        source_breakdown = {"官方": 0, "媒体": 0, "认证": 0, "普通": 0}
        platform_breakdown = {}
        evidences = []

        for article in articles:
            # 根据平台给基础分
            platform = CredibilityService._text(CredibilityService._attr(article, "platform")) or "未知"
            platform_score = {
                "微博": 40,
                "抖音": 35,
                "小红书": 30
            }.get(platform, 30)

            platform_breakdown[platform] = platform_breakdown.get(platform, 0) + 1

            # 根据用户ID推测用户类型（简化版）
            user_id = CredibilityService._text(CredibilityService._attr(article, "user_id_social"))
            user_type = "普通"
            if "官方" in user_id or "政务" in user_id:
                user_type = "官方"
                user_type_score = CredibilityService.SOURCE_WEIGHTS["官方"]
            elif "媒体" in user_id or "新闻" in user_id:
                user_type = "媒体"
                user_type_score = CredibilityService.SOURCE_WEIGHTS["媒体"]
            elif "V" in user_id or "认证" in user_id:
                user_type = "认证"
                user_type_score = CredibilityService.SOURCE_WEIGHTS["认证"]
            else:
                user_type_score = CredibilityService.SOURCE_WEIGHTS["普通"]

            source_breakdown[user_type] += 1

            # 取两者的平均
            article_score = (platform_score + user_type_score) / 2
            scores.append(article_score)

            # 记录关键证据（只记录高质量源）
            if user_type in ["官方", "媒体"]:
                evidences.append({
                    "type": user_type,
                    "platform": platform,
                    "user_id": user_id[:20] if user_id else "未知",
                    "score_contribution": round(article_score, 1)
                })

        final_score = CredibilityService._clamp_score(sum(scores) / len(scores)) if scores else 0

        # 分析评语
        official_count = source_breakdown["官方"] + source_breakdown["媒体"]
        total_count = len(articles)
        official_ratio = official_count / total_count if total_count > 0 else 0

        if official_ratio >= 0.5:
            quality_level = "高"
            reason = f"含{official_count}个权威信源（占{int(official_ratio*100)}%）"
        elif official_ratio >= 0.2:
            quality_level = "中等"
            reason = f"部分权威信源支撑（{official_count}个）"
        else:
            quality_level = "较低"
            reason = f"主要为普通用户发布（{source_breakdown['普通']}个）"

        return {
            "score": final_score,
            "analysis": {
                "quality_level": quality_level,
                "reason": reason,
                "source_breakdown": source_breakdown,
                "platform_breakdown": platform_breakdown,
                "top_evidences": evidences[:5]  # 最多返回5个关键证据
            }
        }

    # ── 维度2：多源交叉验证 ─────────────────────────────────────────────
    @staticmethod
    def _calculate_verification_score(articles: List[Article]) -> int:
        """计算交叉验证分（简化版）"""
        result = CredibilityService._calculate_verification_score_detailed(articles)
        return result["score"]

    @staticmethod
    def _calculate_verification_score_detailed(articles: List[Article]) -> Dict[str, Any]:
        """计算交叉验证分（详细版）"""
        articles = articles or []
        article_count = len(articles)
        platforms = list({
            CredibilityService._text(CredibilityService._attr(a, "platform")) or "未知"
            for a in articles
        })
        platform_count = len(platforms)

        # 基础分：文章数量
        count_score = min(100, article_count * 5)

        # 加成：多平台验证
        platform_bonus = platform_count * 15

        total = min(100, count_score + platform_bonus)
        final_score = CredibilityService._clamp_score(total)

        # 分析评语
        if article_count >= 20:
            coverage_level = "充分"
        elif article_count >= 10:
            coverage_level = "较好"
        elif article_count >= 5:
            coverage_level = "一般"
        else:
            coverage_level = "不足"

        if platform_count >= 3:
            cross_platform = "已实现多平台交叉验证"
        elif platform_count == 2:
            cross_platform = "存在双平台印证"
        else:
            cross_platform = "单一平台来源，缺乏交叉验证"

        return {
            "score": final_score,
            "analysis": {
                "coverage_level": coverage_level,
                "article_count": article_count,
                "platform_count": platform_count,
                "platforms": platforms,
                "cross_platform_status": cross_platform,
                "reason": f"{article_count}篇文章，{platform_count}个平台，{cross_platform}"
            }
        }

    # ── 维度3：地理空间一致性 ───────────────────────────────────────────
    @staticmethod
    def _calculate_spatial_score(articles: List[Article], event_description: str = "") -> int:
        """计算空间验证分（简化版）"""
        result = CredibilityService._calculate_spatial_score_detailed(articles, event_description)
        return result["score"]

    @staticmethod
    def _location_matches(
        article_locations: List[str],
        description_locations: List[str],
        threshold_km: float = 300.0
    ) -> bool:
        """判断文章地点与事件描述地点是否一致（同名或 300 公里内视为一致）"""
        if set(article_locations or []) & set(description_locations or []):
            return True
        for article_location in article_locations or []:
            coord_a = GeoUtils.get_coordinates(article_location)
            if not coord_a:
                continue
            for desc_location in description_locations or []:
                coord_d = GeoUtils.get_coordinates(desc_location)
                if coord_d and GeoUtils.calculate_distance(coord_a, coord_d) <= threshold_km:
                    return True
        return False

    @staticmethod
    def _calculate_spatial_score_detailed(
        articles: List[Article],
        event_description: str = ""
    ) -> Dict[str, Any]:
        """
        计算空间验证分（六维改造版）

        评分构成：地理线索覆盖（40 分）+ 多源地理一致性（35 分）
        + 事件描述与地点一致性（25 分）；完全无线索时给 20 分保守低分
        """
        articles = articles or []
        total_count = len(articles)
        if total_count == 0:
            return {
                "score": 0,
                "analysis": {"reason": "无文章数据，无法进行空间验证"}
            }

        clue_records = []
        all_locations = []
        coordinate_count = 0
        ip_region_count = 0
        sample_locations = []

        for article in articles:
            ip_text = CredibilityService._text(CredibilityService._attr(article, "ip_address"))
            content = CredibilityService._text(CredibilityService._attr(article, "content"))[:400]
            keyword = CredibilityService._text(CredibilityService._attr(article, "keyword"))[:100]
            text = " ".join(part for part in (ip_text, content, keyword) if part)

            # IP属地："未知"不算线索；"来自广东"归一化为"广东"
            ip_location = GeoUtils.extract_location_from_ip_display(ip_text)
            ip_normalized = GeoUtils.normalize_location(ip_text)
            # 正文/关键词中的地名与坐标
            text_locations = GeoUtils.extract_locations_from_text(text, limit=6)
            coord = GeoUtils.parse_coordinates(text)
            nearest = GeoUtils.nearest_location(coord) if coord else None

            locations = []
            for location in ([ip_normalized] + text_locations + ([nearest[0]] if nearest else [])):
                if location and location not in locations:
                    locations.append(location)

            has_clue = bool(locations or (ip_location and ip_location not in ("未知", "不详")))
            if ip_location:
                ip_region_count += 1
            if nearest:
                coordinate_count += 1
            if locations:
                all_locations.extend(locations)
                if len(sample_locations) < 5:
                    sample_locations.extend(locations[:2])
            clue_records.append({
                "locations": locations,
                "has_clue": has_clue,
                "source": "IP属地" if ip_normalized else ("正文地名" if text_locations else ("坐标" if nearest else "弱线索")),
                "coordinate": list(nearest) if nearest else None,
            })

        clue_count = sum(1 for record in clue_records if record["has_clue"])
        coverage = clue_count / total_count if total_count > 0 else 0
        coverage_percent = int(coverage * 100)

        # 无任何地理线索：给低分，但把每一项的扣分依据写清楚
        if clue_count == 0:
            return {
                "score": 20,
                "analysis": {
                    "coverage_level": "无",
                    "geo_count": 0,
                    "total_count": total_count,
                    "coverage_rate": 0,
                    "ip_region_count": 0,
                    "consistency": "无法判断",
                    "sample_locations": [],
                    "locations": [],
                    "coordinate_count": 0,
                    "description_locations": GeoUtils.extract_locations_from_text(event_description, limit=6),
                    "description_consistency": "无线索可比对",
                    "component_scores": {"地理线索": 0, "多源一致性": 0, "描述一致性": 0},
                    "reason": "IP属地、正文地名与坐标均未提供地理线索，空间核验缺少依据，按保守低分处理"
                }
            }

        # 1) 是否有地理线索（最高 40 分）
        clue_score = 8 + 32 * coverage
        if coordinate_count > 0:
            clue_score = min(40, clue_score + min(6, coordinate_count * 2))

        # 2) 多源地理一致性（最高 35 分）
        consistency_info = GeoUtils.evaluate_location_consistency(all_locations)
        consistency_score = consistency_info["score"]
        if len(set(all_locations)) <= 1:
            # 仅单一地点无法形成"多源"互证，给中性分
            consistency_score = 55
            consistency = "仅单一地点线索，多源一致性无法互证"
        else:
            consistency = consistency_info["consistency"]
        consistency_component = consistency_score * 0.35

        # 3) 事件描述与地点一致性（最高 25 分）
        description_locations = GeoUtils.extract_locations_from_text(event_description, limit=6)
        if description_locations:
            matched = sum(
                1 for record in clue_records
                if record["locations"] and CredibilityService._location_matches(
                    record["locations"], description_locations
                )
            )
            match_rate = matched / clue_count if clue_count > 0 else 0
            desc_component = 25 * match_rate
            description_consistency = f"事件描述涉及{'、'.join(description_locations[:3])}，{int(match_rate*100)}%的地理线索与之吻合"
        else:
            match_rate = 0
            desc_component = 8
            description_consistency = "事件描述未指明地点，无法核验描述与地点一致性（按中性偏低计）"

        final_score = CredibilityService._clamp_score(clue_score + consistency_component + desc_component)

        # 分析评语
        if coverage >= 0.8:
            coverage_level = "高"
        elif coverage >= 0.5:
            coverage_level = "中"
        else:
            coverage_level = "低"

        distinct_locations = consistency_info["distinct_locations"]
        reason = (
            f"{coverage_percent}%文章含地理线索（{clue_count}/{total_count}），"
            f"{consistency}；{description_consistency}"
        )

        return {
            "score": final_score,
            "analysis": {
                "coverage_level": coverage_level,
                "geo_count": clue_count,
                "total_count": total_count,
                "coverage_rate": coverage_percent,
                "ip_region_count": ip_region_count,
                "consistency": consistency,
                "sample_locations": sample_locations[:5],
                "locations": distinct_locations,
                "coordinate_count": coordinate_count,
                "max_distance_km": consistency_info["max_distance_km"],
                "description_locations": description_locations,
                "description_consistency": description_consistency,
                "description_match_rate": round(match_rate, 3),
                "component_scores": {
                    "地理线索": round(clue_score, 1),
                    "多源一致性": round(consistency_component, 1),
                    "描述一致性": round(desc_component, 1),
                },
                "reason": reason
            }
        }

    # ── 维度4：内容特征符合度 ───────────────────────────────────────────
    @staticmethod
    async def _calculate_feature_score(
        articles: List[Article],
        event_description: str
    ) -> int:
        """使用AI分析内容特征，评估真实性（简化版）"""
        result = await CredibilityService._calculate_feature_score_detailed(articles, event_description)
        return result["score"]

    @staticmethod
    async def _calculate_feature_score_detailed(
        articles: List[Article],
        event_description: str
    ) -> Dict[str, Any]:
        """使用AI分析内容特征，评估真实性（详细版）"""
        description = CredibilityService._text(event_description)
        sample_contents = []
        for article in (articles or [])[:5]:
            content = CredibilityService._text(CredibilityService._attr(article, "content"))[:200]
            if content.strip():
                sample_contents.append(content)

        # 无有效样本时直接给保守分，避免无效AI调用
        if not sample_contents:
            return {
                "score": 55,
                "analysis": {
                    "detail_richness": "未知",
                    "emotion_level": "未知",
                    "consistency": "未知",
                    "logic_check": "未检测",
                    "key_findings": "缺少可分析的内容样本，按保守分处理",
                    "sample_count": 0,
                    "reason": "缺少可分析的内容样本，内容特征按保守分处理"
                }
            }

        try:
            prompt = f"""你是专业的信息真实性鉴别专家。请分析以下事件相关内容的真实性。

事件描述：{description}

相关内容样本：
{chr(10).join([f"{i+1}. {c}" for i, c in enumerate(sample_contents)])}

请从以下维度分析并返回JSON格式结果：
{{
  "score": 75,  // 0-100的真实性评分
  "detail_richness": "高/中/低",  // 时间、地点、人物等要素完整度
  "emotion_level": "低/中/高",  // 情绪化程度（低更好）
  "consistency": "高/中/低",  // 内容相互印证程度
  "logic_check": "通过/存疑",  // 是否符合常识和逻辑
  "key_findings": "简短总结关键发现..."
}}

只返回JSON，不要其他内容。"""

            ai_client = get_ai_client()
            result = await ai_client.call(
                prompt=prompt,
                system_prompt="你是专业的信息真实性鉴别专家。",
                temperature=0.3
            )

            # 解析AI返回的JSON
            result_clean = CredibilityService._text(result).strip()
            if result_clean.startswith("```"):
                result_clean = result_clean.split("```")[1]
                if result_clean.startswith("json"):
                    result_clean = result_clean[4:]

            ai_analysis = json.loads(result_clean)
            if not isinstance(ai_analysis, dict):
                raise ValueError("AI返回内容不是JSON对象")
            score = CredibilityService._clamp_score(ai_analysis.get("score", 60))
            key_findings = CredibilityService._text(ai_analysis.get("key_findings", "AI分析完成"))

            return {
                "score": score,
                "analysis": {
                    "detail_richness": ai_analysis.get("detail_richness", "中"),
                    "emotion_level": ai_analysis.get("emotion_level", "中"),
                    "consistency": ai_analysis.get("consistency", "中"),
                    "logic_check": ai_analysis.get("logic_check", "通过"),
                    "key_findings": key_findings,
                    "sample_count": len(sample_contents),
                    "reason": f"AI研判{len(sample_contents)}条内容样本：{key_findings[:80]}"
                }
            }

        except Exception as e:
            logger.warning(f"AI特征评分失败: {e}")
            return {
                "score": 60,
                "analysis": {
                    "detail_richness": "未知",
                    "emotion_level": "未知",
                    "consistency": "未知",
                    "logic_check": "未检测",
                    "key_findings": f"AI分析失败: {str(e)[:50]}",
                    "sample_count": len(sample_contents),
                    "reason": f"AI分析不可用，按保守分处理：{str(e)[:50]}"
                }
            }

    # ── 维度5：时序逻辑性 ───────────────────────────────────────────────
    @staticmethod
    def _calculate_temporal_score_detailed(articles: List[Article]) -> Dict[str, Any]:
        """
        解析发布时间，核查时间倒置、首末间隔合理性与距当前北京时间的距离

        无可用时间时给 42 分保守分，不因异常数据崩溃
        """
        articles = articles or []
        total_count = len(articles)
        now = now_bjt()

        if total_count == 0:
            return {
                "score": 0,
                "analysis": {"reason": "无文章数据，无法进行时序核验"}
            }

        parsed_pairs = []
        for article in articles:
            publish = CredibilityService._parse_publish_time(
                CredibilityService._attr(article, "publish_time"), now
            )
            if publish:
                parsed_pairs.append((article, publish))

        parsed_count = len(parsed_pairs)
        coverage = parsed_count / total_count if total_count > 0 else 0

        if parsed_count == 0:
            return {
                "score": 42,
                "analysis": {
                    "parsed_count": 0,
                    "total_count": total_count,
                    "parse_coverage": 0,
                    "earliest": None,
                    "latest": None,
                    "span_hours": None,
                    "hours_since_latest": None,
                    "future_count": 0,
                    "inversion_count": 0,
                    "inversion_rate": 0,
                    "component_scores": {},
                    "reason": "发布时间均为未知或无法解析，时序逻辑缺少依据，按保守分处理"
                }
            }

        # 所有时间均已归一化为北京时间 aware datetime，min/max 与相减安全
        times = [publish for _, publish in parsed_pairs]
        earliest, latest = min(times), max(times)
        span_hours = max(0.0, (latest - earliest).total_seconds() / 3600)
        hours_since_latest = (now - latest).total_seconds() / 3600
        future_count = sum(1 for t in times if t > now + timedelta(minutes=10))

        # 时间倒置：发布时间晚于采集时间/入库时间（容忍 10 分钟时钟误差）
        inversion_count = 0
        for article, publish in parsed_pairs:
            observed_candidates = []
            crawl = CredibilityService._parse_publish_time(
                CredibilityService._attr(article, "crawl_time"), now
            )
            created = CredibilityService._to_bjt(CredibilityService._attr(article, "created_at"))
            if crawl:
                observed_candidates.append(crawl)
            if created:
                observed_candidates.append(created)
            if observed_candidates:
                observed = min(observed_candidates)
                if publish > observed + timedelta(minutes=10):
                    inversion_count += 1

        # 评分构成（可解释）
        coverage_component = 15 * coverage
        if parsed_count >= 5 and span_hours <= 0:
            span_component, span_status = -8, "多篇文章发布时间完全雷同，存在批量生成嫌疑"
        elif span_hours <= 720:          # 30 天内
            span_component, span_status = 10, "首末发布间隔处于合理传播周期"
        elif span_hours <= 2160:         # 90 天内
            span_component, span_status = 3, "首末发布间隔偏长"
        else:
            span_component, span_status = -10, "首末发布间隔过长，可能混入无关旧内容"

        if hours_since_latest < -0.17:
            freshness_component, freshness_status = -15, "最新发布时间晚于当前北京时间"
        elif hours_since_latest <= 72:
            freshness_component, freshness_status = 10, "最新内容距今 3 天内，时效性强"
        elif hours_since_latest <= 24 * 30:
            freshness_component, freshness_status = 5, "最新内容距今 1 个月内，时效性尚可"
        elif hours_since_latest <= 365 * 24:
            freshness_component, freshness_status = 0, "最新内容距今较久"
        else:
            freshness_component, freshness_status = -10, "最新内容距今超过 1 年，时效性存疑"

        inversion_penalty = -12 * min(inversion_count, 3)
        future_penalty = -15 * min(future_count, 3)
        score = CredibilityService._clamp_score(
            55 + coverage_component + span_component + freshness_component
            + inversion_penalty + future_penalty
        )

        inversion_rate = inversion_count / parsed_count if parsed_count > 0 else 0
        reason = (
            f"{int(coverage*100)}%发布时间可解析，{span_status}，{freshness_status}；"
            f"检测到{inversion_count}条时间倒置、{future_count}条未来时间"
        )
        return {
            "score": score,
            "analysis": {
                "parsed_count": parsed_count,
                "total_count": total_count,
                "parse_coverage": round(coverage, 3),
                "earliest": earliest.isoformat(),
                "latest": latest.isoformat(),
                "span_hours": round(span_hours, 2),
                "hours_since_latest": round(hours_since_latest, 2),
                "future_count": future_count,
                "inversion_count": inversion_count,
                "inversion_rate": round(inversion_rate, 3),
                "span_status": span_status,
                "freshness_status": freshness_status,
                "component_scores": {
                    "时间线索覆盖": round(coverage_component, 1),
                    "首末间隔合理性": span_component,
                    "北京时间时效距离": freshness_component,
                    "时间倒置惩罚": inversion_penalty,
                    "未来时间惩罚": future_penalty,
                },
                "reason": reason
            }
        }

    # ── 维度6：传播合理性 ───────────────────────────────────────────────
    @staticmethod
    def _calculate_propagation_score_detailed(articles: List[Article]) -> Dict[str, Any]:
        """
        基于点赞/评论/转发的量级、比例与爆发异常做可解释评分

        缺少互动数据或无法计算时给 45 分保守分，不做危险除法
        """
        articles = articles or []
        total_count = len(articles)
        if total_count == 0:
            return {
                "score": 0,
                "analysis": {"reason": "无文章数据，无法进行传播合理性核验"}
            }

        records = []
        for article in articles:
            likes = CredibilityService._safe_number(CredibilityService._attr(article, "likes"))
            comments = CredibilityService._safe_number(CredibilityService._attr(article, "comments"))
            shares = CredibilityService._safe_number(CredibilityService._attr(article, "shares"))
            records.append({
                "likes": likes,
                "comments": comments,
                "shares": shares,
                "total": likes + comments + shares,
            })

        total_likes = sum(r["likes"] for r in records)
        total_comments = sum(r["comments"] for r in records)
        total_shares = sum(r["shares"] for r in records)
        total_interactions = total_likes + total_comments + total_shares
        active_count = sum(1 for r in records if r["total"] > 0)

        if total_interactions <= 0:
            return {
                "score": 45,
                "analysis": {
                    "total_likes": 0,
                    "total_comments": 0,
                    "total_shares": 0,
                    "active_article_count": 0,
                    "coverage_rate": 0,
                    "avg_interactions": 0,
                    "comment_like_ratio": None,
                    "share_like_ratio": None,
                    "top_article_ratio": 0,
                    "anomalies": [],
                    "component_scores": {},
                    "reason": "全部文章缺少互动量数据，传播态势无法计算，按保守分处理"
                }
            }

        coverage = active_count / total_count if total_count > 0 else 0
        avg_interactions = total_interactions / total_count if total_count > 0 else 0
        comment_like_ratio = total_comments / total_likes if total_likes > 0 else None
        share_like_ratio = total_shares / total_likes if total_likes > 0 else None
        top_article = max(records, key=lambda r: r["total"])
        top_article_ratio = top_article["total"] / total_interactions if total_interactions > 0 else 0

        # 评分构成（可解释）
        coverage_component = 15 * coverage
        scale_component = min(15, math.log10(total_interactions + 1) * 3)
        if comment_like_ratio is not None and 0.02 <= comment_like_ratio <= 1.5 and (share_like_ratio or 0) <= 0.5:
            balance_component, balance_status = 15, "点赞/评论/转发比例处于正常区间"
        elif comment_like_ratio is None:
            balance_component, balance_status = 6, "缺少点赞基数，互动比例仅能粗略判断"
        else:
            balance_component, balance_status = 6, "互动比例偏离常态，需结合内容复核"

        anomalies = []
        penalty = 0
        if comment_like_ratio is not None and comment_like_ratio < 0.01 and total_likes >= 10000:
            anomalies.append("点赞量远高于评论量，疑似刷量")
            penalty += 12
        if share_like_ratio is not None and share_like_ratio > 0.8 and total_likes >= 1000:
            anomalies.append("转发/点赞比例异常偏高")
            penalty += 10
        if top_article_ratio > 0.85 and total_count >= 3:
            anomalies.append("单篇内容占据绝大多数互动，疑似异常爆发")
            penalty += 12
        if avg_interactions > 500000:
            anomalies.append("篇均互动量级异常巨大")
            penalty += 12
        if total_likes > 0 and total_comments == 0 and total_shares == 0 and total_count >= 3:
            anomalies.append("仅有点赞、缺乏讨论与转发")
            penalty += 8
        if comment_like_ratio is not None and comment_like_ratio > 3:
            anomalies.append("评论量远超点赞量，互动结构异常")
            penalty += 8

        score = CredibilityService._clamp_score(
            50 + coverage_component + scale_component + balance_component - penalty
        )

        if total_interactions >= 100000:
            scale_level = "高热"
        elif total_interactions >= 10000:
            scale_level = "中热"
        elif total_interactions >= 1000:
            scale_level = "低热"
        else:
            scale_level = "冷启动"

        reason = (
            f"{scale_level}传播（累计互动{int(total_interactions)}，篇均{int(avg_interactions)}），"
            f"{balance_status}；" + ("发现异常：" + "、".join(anomalies) if anomalies else "未发现明显爆发异常")
        )
        return {
            "score": score,
            "analysis": {
                "total_likes": int(total_likes),
                "total_comments": int(total_comments),
                "total_shares": int(total_shares),
                "total_interactions": int(total_interactions),
                "active_article_count": active_count,
                "coverage_rate": round(coverage, 3),
                "avg_interactions": round(avg_interactions, 1),
                "comment_like_ratio": round(comment_like_ratio, 4) if comment_like_ratio is not None else None,
                "share_like_ratio": round(share_like_ratio, 4) if share_like_ratio is not None else None,
                "top_article_ratio": round(top_article_ratio, 3),
                "scale_level": scale_level,
                "anomalies": anomalies,
                "component_scores": {
                    "互动数据覆盖": round(coverage_component, 1),
                    "传播量级": round(scale_component, 1),
                    "结构均衡度": balance_component,
                    "异常扣分": -penalty,
                },
                "reason": reason
            }
        }

    @staticmethod
    def _generate_conclusion(
        overall: int,
        source: int,
        verification: int,
        spatial: int,
        feature: int,
        temporal: int = 60,
        propagation: int = 60
    ) -> str:
        """生成可信度结论（六维证据摘要，兼容旧的五参数调用）"""
        strengths = []
        if source >= 70:
            strengths.append("信源较强")
        if verification >= 70:
            strengths.append("多源印证较充分")
        if spatial >= 70:
            strengths.append("空间信息较一致")
        if feature >= 70:
            strengths.append("内容特征较可信")
        if temporal >= 70:
            strengths.append("时间线逻辑正常")
        if propagation >= 70:
            strengths.append("传播态势合理")

        doubts = []
        if temporal < 40:
            doubts.append("时序存疑")
        if propagation < 40:
            doubts.append("传播异常")
        if spatial < 40:
            doubts.append("地理线索不足")

        basis = "，".join(strengths[:2]) if strengths else "证据仍需补充"
        if doubts and not strengths:
            basis += "（" + "、".join(doubts) + "）"

        if overall >= 80:
            return f"该事件可信度高，{basis}。"
        if overall >= 60:
            return f"该事件可信度较高，{basis}。"
        if overall >= 40:
            return f"该事件可信度中等，{basis}，建议继续核实。"
        return f"该事件可信度较低，{basis}，存在较大疑点。"
