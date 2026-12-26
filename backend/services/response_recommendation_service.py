"""
分级响应建议服务 - 基于风险等级和可信度提供L1/L2/L3响应方案，并自动触发I-IV级应急响应
参考：结项报告中的「L1-L3分级响应与I-IV级应急响应机制」
"""
import logging
from typing import Dict, Any, List
from models.event import RiskLevel

logger = logging.getLogger(__name__)


class ResponseRecommendationService:
    """分级响应建议服务"""

    # I-IV 级应急响应机制：按综合分值自动触发，分值由风险/热度/可信度/文章数构成
    EMERGENCY_LEVELS = {
        "I": {
            "name": "Ⅰ级 特别重大响应",
            "score_min": 80,
            "time_limit": "30分钟内响应",
            "lead_unit": "应急指挥中心（总指挥）",
            "report_sections": ["L1", "L2", "L3"],
            "description": "灾情影响面广、传播剧烈，需立即启动最高级别应急处置"
        },
        "II": {
            "name": "Ⅱ级 重大响应",
            "score_min": 60,
            "time_limit": "2小时内响应",
            "lead_unit": "应急指挥中心值班组",
            "report_sections": ["L1", "L2", "L3"],
            "description": "重大风险事件，需跨部门协同处置并同步生成完整报告"
        },
        "III": {
            "name": "Ⅲ级 较大响应",
            "score_min": 40,
            "time_limit": "6小时内响应",
            "lead_unit": "舆情分析处置专班",
            "report_sections": ["L1", "L2"],
            "description": "风险较高或热度明显上升，需专人跟踪并预置处置资源"
        },
        "IV": {
            "name": "Ⅳ级 一般响应",
            "score_min": 0,
            "time_limit": "24小时内响应",
            "lead_unit": "舆情监测值班组",
            "report_sections": ["L1"],
            "description": "常规监测事件，纳入日常值班与定期复核"
        }
    }
    EMERGENCY_ORDER = ["IV", "III", "II", "I"]
    # 风险等级对应的保底应急级别，避免高危机事件因数据稀疏被低估
    EMERGENCY_RISK_FLOOR = {
        "critical": "II",
        "high": "III",
        "medium": "IV",
        "low": "IV"
    }
    RISK_WEIGHT = {"critical": 45, "high": 32, "medium": 18, "low": 8}
    REPORT_SECTION_INFO = {
        "L1": {"title": "受灾范围圈定", "advice": "初判影响范围、重点区域/话题与受影响人群，作为响应启动依据"},
        "L2": {"title": "资源调度", "advice": "精算处置力量、监测值班与信息核实渠道，形成调度清单"},
        "L3": {"title": "次生灾害推演", "advice": "推演扩散路径与次生风险触发条件，给出前置处置建议"}
    }

    # L1/L2/L3 响应等级定义
    RESPONSE_LEVELS = {
        "L1": {
            "name": "常规监测",
            "color": "green",
            "icon": "🟢",
            "time_limit": "24小时内响应",
            "description": "低风险事件，常规监测即可"
        },
        "L2": {
            "name": "重点关注",
            "color": "yellow",
            "icon": "🟡",
            "time_limit": "6小时内响应",
            "description": "中等风险，需要重点关注和定期跟踪"
        },
        "L3": {
            "name": "紧急处置",
            "color": "red",
            "icon": "🔴",
            "time_limit": "1小时内响应",
            "description": "高风险或重大事件，需立即启动应急响应"
        }
    }
    
    @staticmethod
    def generate_response_plan(
        risk_level: str,
        credibility_score: int,
        article_count: int,
        heat_score: float,
        sentiment_score: float,
        event_title: str
    ) -> Dict[str, Any]:
        """
        生成分级响应建议
        
        参数:
            risk_level: 风险等级 (low/medium/high/critical)
            credibility_score: 可信度评分 0-100
            article_count: 文章数量
            heat_score: 热度分数
            sentiment_score: 情感分数
            event_title: 事件标题
        
        返回:
            {
                "response_level": "L1/L2/L3",
                "priority": "低/中/高/紧急",
                "time_limit": "响应时限",
                "actions": [...],  # 具体行动清单
                "resources": [...],  # 所需资源
                "escalation_conditions": [...],  # 升级条件
                "monitoring_points": [...],  # 监测要点
                "emergency_level": "I/II/III/IV",  # 自动触发的应急响应级别
                ...  # 其余 I-IV 级响应信息与 L1/L2/L3 报告章节建议
            }
        """
        
        # 确定响应等级
        response_level = ResponseRecommendationService._determine_response_level(
            risk_level, credibility_score, article_count, heat_score
        )
        
        # 生成行动清单
        actions = ResponseRecommendationService._generate_actions(
            response_level, risk_level, credibility_score, sentiment_score
        )
        
        # 生成所需资源
        resources = ResponseRecommendationService._generate_resources(
            response_level, article_count
        )
        
        # 生成升级条件
        escalation_conditions = ResponseRecommendationService._generate_escalation_conditions(
            response_level
        )
        
        # 生成监测要点
        monitoring_points = ResponseRecommendationService._generate_monitoring_points(
            response_level, sentiment_score, heat_score
        )
        
        level_info = ResponseRecommendationService.RESPONSE_LEVELS[response_level]
        
        result = {
            "response_level": response_level,
            "level_name": level_info["name"],
            "level_icon": level_info["icon"],
            "priority": ResponseRecommendationService._get_priority(response_level),
            "time_limit": level_info["time_limit"],
            "description": level_info["description"],
            "actions": actions,
            "resources": resources,
            "escalation_conditions": escalation_conditions,
            "monitoring_points": monitoring_points,
            "risk_level": risk_level,
            "credibility_score": credibility_score
        }
        # 研判→响应闭环：叠加 I-IV 级应急响应自动触发结果（新增键，不影响旧键）
        result.update(ResponseRecommendationService.determine_emergency_response(
            risk_level, credibility_score, article_count, heat_score
        ))
        return result

    @staticmethod
    def determine_emergency_response(
        risk_level: str,
        credibility_score: int,
        article_count: int,
        heat_score: float,
    ) -> Dict[str, Any]:
        """依据风险等级/热度/可信度/文章数自动判定 I-IV 级应急响应"""
        risk_part = ResponseRecommendationService.RISK_WEIGHT.get(risk_level, 8)
        heat_part = min(max(float(heat_score or 0), 0), 100) * 0.25
        credibility_part = min(max(float(credibility_score or 0), 0), 100) * 0.15
        article_part = min(max(float(article_count or 0), 0), 100) * 0.15
        score = round(risk_part + heat_part + credibility_part + article_part, 1)

        # 分值定级
        level = "IV"
        for candidate in ResponseRecommendationService.EMERGENCY_ORDER:
            if score >= ResponseRecommendationService.EMERGENCY_LEVELS[candidate]["score_min"]:
                level = candidate

        # 风险等级保底定级（取更高者）
        floor = ResponseRecommendationService.EMERGENCY_RISK_FLOOR.get(risk_level, "IV")
        if ResponseRecommendationService.EMERGENCY_ORDER.index(floor) > \
                ResponseRecommendationService.EMERGENCY_ORDER.index(level):
            level = floor

        level_info = ResponseRecommendationService.EMERGENCY_LEVELS[level]
        trigger_reasons = [
            f"风险等级 {risk_level}（风险分 {risk_part}）",
            f"热度 {heat_score or 0:.1f}（+{heat_part:.1f}）",
            f"可信度 {credibility_score or 0}（+{credibility_part:.1f}）",
            f"文章数 {article_count or 0}（+{article_part:.1f}）",
            f"综合判定分 {score} 触发 {level} 级响应",
        ]
        if floor != "IV" and level == floor:
            trigger_reasons.append(f"风险等级 {risk_level} 触发 {floor} 级保底响应")

        sections = level_info["report_sections"]
        report_section_advice = [
            {
                "level": section,
                "title": ResponseRecommendationService.REPORT_SECTION_INFO[section]["title"],
                "required": section in sections,
                "advice": ResponseRecommendationService.REPORT_SECTION_INFO[section]["advice"],
            }
            for section in ["L1", "L2", "L3"]
        ]

        return {
            "emergency_level": level,
            "emergency_level_name": level_info["name"],
            "emergency_time_limit": level_info["time_limit"],
            "emergency_lead_unit": level_info["lead_unit"],
            "emergency_score": score,
            "emergency_description": level_info["description"],
            "emergency_trigger_reasons": trigger_reasons,
            "emergency_report_sections": sections,
            "report_section_advice": report_section_advice,
            "manual_confirmation": "自动触发结果仅为辅助决策建议，须经人工确认后方可启动相应级别应急响应并采用报告结论。",
        }
    
    @staticmethod
    def _determine_response_level(
        risk_level: str,
        credibility_score: int,
        article_count: int,
        heat_score: float
    ) -> str:
        """确定响应等级 L1/L2/L3"""
        
        # 重大风险 -> L3
        if risk_level == "critical":
            return "L3"
        
        # 高风险 + 高可信度 -> L3
        if risk_level == "high" and credibility_score >= 70:
            return "L3"
        
        # 高风险 + 中等可信度 或 高热度 -> L2
        if risk_level == "high" or (credibility_score >= 60 and heat_score >= 70):
            return "L2"
        
        # 中风险 + 高可信度 + 高传播量 -> L2
        if risk_level == "medium" and credibility_score >= 70 and article_count >= 20:
            return "L2"
        
        # 中风险 -> L2
        if risk_level == "medium":
            return "L2"
        
        # 其他情况 -> L1
        return "L1"
    
    @staticmethod
    def _get_priority(response_level: str) -> str:
        """获取优先级"""
        priority_map = {
            "L1": "低",
            "L2": "中",
            "L3": "紧急"
        }
        return priority_map.get(response_level, "中")
    
    @staticmethod
    def _generate_actions(
        response_level: str,
        risk_level: str,
        credibility_score: int,
        sentiment_score: float
    ) -> List[str]:
        """生成行动清单"""
        actions = []
        
        if response_level == "L3":
            actions = [
                "立即启动应急响应流程",
                "通知相关部门负责人",
                "召集应急小组会议",
                "准备新闻通稿和应对口径",
                "启动24小时值班监测",
                "联系属地管理部门",
                "准备舆情报告提交上级"
            ]
            
            if credibility_score < 60:
                actions.append("核实信息真实性，必要时发布辟谣声明")
            
            if sentiment_score < 0:
                actions.append("准备正面引导内容，稳定舆论情绪")
        
        elif response_level == "L2":
            actions = [
                "指派专人跟踪处理",
                "每4小时更新事件进展",
                "收集相关证据和信息",
                "评估潜在影响范围",
                "准备应对预案",
                "与相关部门保持沟通"
            ]
            
            if credibility_score >= 70:
                actions.append("将可信信息报送至决策层")
            else:
                actions.append("进一步核实信息来源")
            
            if sentiment_score < -0.3:
                actions.append("监测负面舆情走势，准备引导策略")
        
        else:  # L1
            actions = [
                "纳入常规监测清单",
                "每日查看事件动态",
                "记录关键信息变化",
                "关注是否有升级迹象"
            ]
            
            if credibility_score < 50:
                actions.append("标记为低可信事件，谨慎处理")
        
        return actions
    
    @staticmethod
    def _generate_resources(response_level: str, article_count: int) -> List[str]:
        """生成所需资源"""
        resources = []
        
        if response_level == "L3":
            resources = [
                "应急指挥中心",
                "新闻发言人",
                "舆情分析团队（3-5人）",
                "技术支持团队",
                "法务顾问",
                "外部专家支持（如需）"
            ]
        elif response_level == "L2":
            resources = [
                "专职处置人员（1-2人）",
                "舆情监测工具",
                "相关部门协调渠道"
            ]
        else:  # L1
            resources = [
                "日常监测人员",
                "自动化监测系统"
            ]
        
        return resources
    
    @staticmethod
    def _generate_escalation_conditions(response_level: str) -> List[str]:
        """生成升级条件"""
        if response_level == "L3":
            return [
                "已达最高响应等级",
                "如事态持续恶化，考虑启动更高层级应急预案"
            ]
        elif response_level == "L2":
            return [
                "文章数量增长超过100篇/小时",
                "出现权威媒体大规模报道",
                "情绪指数持续恶化",
                "可信度评分上升至70分以上",
                "出现线下聚集或实质性影响"
            ]
        else:  # L1
            return [
                "文章数量突破50篇",
                "热度分数超过70",
                "风险等级上升至中风险",
                "出现负面情绪明显上升"
            ]
    
    @staticmethod
    def _generate_monitoring_points(
        response_level: str,
        sentiment_score: float,
        heat_score: float
    ) -> List[str]:
        """生成监测要点"""
        points = [
            "文章数量变化趋势",
            "舆情情绪走向",
            "关键意见领袖（KOL）动向",
            "主流媒体报道情况"
        ]
        
        if response_level in ["L2", "L3"]:
            points.extend([
                "政府部门官方回应",
                "相关方声明或辟谣",
                "网民讨论热点话题",
                "潜在次生风险"
            ])
        
        if sentiment_score < -0.3:
            points.append("负面情绪引导和干预效果")
        
        if heat_score >= 80:
            points.append("热度峰值和衰减周期预测")
        
        return points
