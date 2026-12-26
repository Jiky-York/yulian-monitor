import logging
import re
from collections import defaultdict, Counter
from typing import List

logger = logging.getLogger("MonitoringCrawler")

class ContentFilter:
    """内容过滤器 - 专门过滤页面框架内容"""

    @staticmethod
    def is_valid_user_content(text: str) -> bool:
        """判断是否为有效的用户发布内容"""
        if not text or len(text.strip()) < 20:
            return False

        # 排除页面框架内容的关键词
        exclude_patterns = [
            r'Copyright', r'营业执照', r'ICP', r'京ICP', r'沪ICP', r'公网安备',
            r'广播电视节目制作经营许可证', r'增值电信业务经营许可证', r'医疗器械',
            r'互联网药品信息服务', r'违法不良信息举报', r'网络文化经营许可证',
            r'地址：', r'搜索结果', r'综合', r'推荐', r'关注', r'朋友', r'直播',
            r'放映厅', r'短剧', r'全部', r'图文', r'视频', r'用户', r'筛选',
            r'高级搜索', r'实时', r'图片', r'话题', r'粉丝：', r'This is a modal window',
            r'找到\d+条结果', r'部分相似结果已省略', r'京公网安备', r'个性化推荐算法',
            r'网信算备', r'上海市互联网举报中心', r'网上有害信息举报专区'
        ]

        # 检查是否包含排除模式
        for pattern in exclude_patterns:
            if re.search(pattern, text, re.IGNORECASE):
                return False

        # 检查是否包含过多特殊字符或版权符号
        special_chars = ['|', '©', '•', '·', '>', '<', '{', '}', '【', '】']
        special_count = sum(text.count(char) for char in special_chars)
        if special_count > len(text) * 0.08:
            return False

        # 检查是否看起来像真正的用户内容
        chinese_chars = len(re.findall(r'[\u4e00-\u9fff]', text))
        if chinese_chars < 10:
            return False

        return True

    @staticmethod
    def extract_clean_content(text: str) -> str:
        """提取清理后的主要内容"""
        lines = text.split('\n')
        valid_lines = []

        for line in lines:
            line = line.strip()
            if not line:
                continue

            # 跳过短行和元数据行
            if len(line) < 8:
                continue

            # 跳过包含元数据特征的行
            metadata_indicators = [
                '赞', '评论', '转发', '收藏', '分享', '粉丝', '关注',
                '小时前', '分钟前', '天前', '月前', '年前',
                '今天', '昨天', '刚刚', '发布于', '发布'
            ]

            if any(indicator in line for indicator in metadata_indicators):
                continue

            valid_lines.append(line)

        return ' '.join(valid_lines) if valid_lines else text[:200]

class VocabularyManager:
    """词汇管理器 - 基于单词本的筛选系统"""

    def __init__(self):
        self.vocabulary_groups = {
            "自然灾害": {
                "keywords": ["地震", "洪水", "台风", "暴雨", "山体滑坡", "泥石流", "海啸", "干旱", "冰雹", "龙卷风"],
                "threshold": 1,
                "monitoring": True
            },
            "社会舆情": {
                "keywords": ["群体事件", "公共安全", "突发事件", "抗议", "示威", "罢工", "骚乱", "冲突"],
                "threshold": 1,
                "monitoring": True
            },
            "事故灾难": {
                "keywords": ["交通事故", "火灾", "爆炸", "坍塌", "矿难", "空难", "沉船", "泄漏"],
                "threshold": 1,
                "monitoring": True
            },
            "公共卫生": {
                "keywords": ["疫情", "传染病", "公共卫生事件", "食物中毒", "传染病爆发", "疫苗接种", "流行病"],
                "threshold": 1,
                "monitoring": True
            }
        }

        # 初始化监测数据
        self.monitoring_data = defaultdict(Counter)

    def get_all_keywords(self) -> List[str]:
        """获取所有关键词"""
        all_keywords = []
        for group in self.vocabulary_groups.values():
            all_keywords.extend(group["keywords"])
        return list(set(all_keywords))

    def check_threshold(self, keyword: str, platform: str) -> bool:
        """检查关键词是否达到阈值"""
        for group_name, group_data in self.vocabulary_groups.items():
            if keyword in group_data["keywords"]:
                count = self.monitoring_data[group_name][keyword]
                threshold = group_data["threshold"]

                if count >= threshold:
                    logger.info(f"关键词 '{keyword}' 达到阈值 {count}/{threshold}，触发收集")
                    return True
        return False

    def record_occurrence(self, keyword: str, platform: str):
        """记录关键词出现"""
        for group_name, group_data in self.vocabulary_groups.items():
            if keyword in group_data["keywords"]:
                self.monitoring_data[group_name][keyword] += 1
                logger.info(f"记录关键词出现: {keyword} -> {self.monitoring_data[group_name][keyword]}")
                break
