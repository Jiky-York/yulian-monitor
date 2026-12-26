import logging
import re

logger = logging.getLogger("MonitoringCrawler")

class WeiboDataExtractor:
    """微博数据提取器 - 专门处理微博页面的数据提取"""

    @staticmethod
    def extract_content(card) -> str:
        """精确提取微博内容文本"""
        try:
            try:
                content_elem = card.ele(
                    'xpath:/html/body/div[1]/div[2]/div/div[2]/div[1]/div[1]/div[1]/div/div[1]/div[2]/p', timeout=0.5)
                if content_elem and content_elem.text.strip():
                    content = content_elem.text.strip()
                    if content and len(content) > 10:  # 确保是有效内容
                        return content
            except:
                pass

            content_selectors = [
                'css:div[node-type="feed_list_content"]',
                'css:.weibo-text',
                'css:.txt',
                'css:p[txt-type]',
                'css:.content p',
                'css:.WB_text'
            ]

            for selector in content_selectors:
                try:
                    elements = card.eles(selector, timeout=0.5)
                    if elements:
                        for element in elements:
                            text = element.text.strip()
                            if text and len(text) > 10:  # 确保是有效内容
                                if not any(op in text for op in ['帮上头条', '投诉', '收藏', '复制微博地址']):
                                    return text
                except:
                    continue

            try:
                all_paragraphs = card.eles('css:p', timeout=0.5)
                for p in all_paragraphs:
                    text = p.text.strip()
                    if (text and len(text) > 20 and
                            not any(meta in text for meta in ['赞', '评论', '转发', '收藏', '帮上头条', '投诉'])):
                        return text
            except:
                pass

            full_text = card.text
            lines = full_text.split('\n')
            valid_lines = []

            for line in lines:
                line = line.strip()
                if not line:
                    continue

                exclude_patterns = [
                    '帮上头条', '投诉', '收藏', '复制微博地址',
                    '赞', '评论', '转发', '收藏', '分享',
                    '来自', '发布于', '刚刚', '分钟前', '小时前'
                ]

                if (len(line) > 15 and
                        not any(pattern in line for pattern in exclude_patterns) and
                        not re.match(r'^\d+$', line)):
                    valid_lines.append(line)

            if valid_lines:
                content = max(valid_lines, key=len)
                if len(content) > 20:
                    return content

            return ""

        except Exception as e:
            logger.debug(f"提取微博内容失败: {e}")
            return ""

    @staticmethod
    def extract_publish_time(card) -> str:
        """提取发布时间"""
        try:
            time_elements = card.eles('css:a[node-type="feed_list_item_date"]', timeout=0.5)
            if time_elements:
                time_text = time_elements[0].text.strip()
                if time_text and time_text != "未知":
                    return time_text

            time_selectors = [
                'css:div.content > div.from > a:nth-child(1)',
                'css:.from a',
                'css:.content a'
            ]

            for selector in time_selectors:
                try:
                    elements = card.eles(selector, timeout=0.5)
                    if elements:
                        for element in elements:
                            text = element.text.strip()
                            if any(keyword in text for keyword in ['分钟前', '小时前', '今天', '昨天', '月', '年']):
                                return text
                except:
                    continue

            card_text = card.text
            time_patterns = [
                r'\d{1,2}分钟前',
                r'\d{1,2}小时前',
                r'今天 \d{1,2}:\d{1,2}',
                r'昨天 \d{1,2}:\d{1,2}',
                r'\d{1,2}月\d{1,2}日 \d{1,2}:\d{1,2}',
                r'\d{4}-\d{1,2}-\d{1,2} \d{1,2}:\d{1,2}'
            ]

            for pattern in time_patterns:
                match = re.search(pattern, card_text)
                if match:
                    return match.group()

            return "未知"

        except Exception as e:
            logger.debug(f"提取发布时间失败: {e}")
            return "未知"

    @staticmethod
    def extract_interaction_data(card) -> tuple:
        """提取互动数据 (点赞, 评论, 转发)"""
        likes = comments = shares = 0

        try:
            action_selectors = [
                'css:div.card-act > ul > li',
                'css:.card-act li',
                'css:.card-tool li'
            ]

            for selector in action_selectors:
                try:
                    action_items = card.eles(selector, timeout=0.5)
                    if action_items and len(action_items) >= 3:
                        for i, item in enumerate(action_items):
                            text = item.text.strip()
                            numbers = re.findall(r'\d+', text)
                            if numbers:
                                count = int(numbers[0])
                                if i == 0:
                                    shares = count
                                elif i == 1:
                                    comments = count
                                elif i == 2:
                                    likes = count

                        if likes > 0 or comments > 0 or shares > 0:
                            break
                except:
                    continue

            if likes == 0 and comments == 0 and shares == 0:
                like_selectors = [
                    'css:span.woo-like-count',
                    'css:.like-count',
                    'css:[action-type="feed_list_like"]'
                ]

                for selector in like_selectors:
                    try:
                        elements = card.eles(selector, timeout=0.5)
                        if elements:
                            text = elements[0].text.strip()
                            numbers = re.findall(r'\d+', text)
                            if numbers:
                                likes = int(numbers[0])
                                break
                    except:
                        continue

            card_text = card.text
            if likes == 0:
                like_match = re.search(r'赞\s*(\d+)', card_text)
                if like_match:
                    likes = int(like_match.group(1))

            if comments == 0:
                comment_match = re.search(r'评论\s*(\d+)', card_text)
                if comment_match:
                    comments = int(comment_match.group(1))

            if shares == 0:
                share_match = re.search(r'转发\s*(\d+)', card_text)
                if share_match:
                    shares = int(share_match.group(1))

        except Exception as e:
            logger.debug(f"提取互动数据失败: {e}")

        return likes, comments, shares

    @staticmethod
    def extract_user_id(card) -> str:
        """提取用户ID"""
        try:
            user_selectors = [
                'css:a.name',
                'css:.name',
                'css:.username',
                'css:.user-name'
            ]

            for selector in user_selectors:
                try:
                    elements = card.eles(selector, timeout=0.5)
                    if elements:
                        user_text = elements[0].text.strip()
                        if user_text and user_text != "未知":
                            return user_text
                except:
                    continue

            card_text = card.text
            lines = card_text.split('\n')
            for line in lines:
                line = line.strip()
                if (len(line) > 2 and len(line) < 30 and
                        not any(keyword in line for keyword in
                                ['赞', '评论', '转发', '收藏', '发布于', '分钟前', '小时前', '帮上头条', '投诉']) and
                        not re.match(r'^\d+$', line)):
                    return line

            return "未知"

        except Exception as e:
            logger.debug(f"提取用户ID失败: {e}")
            return "未知"

    @staticmethod
    def extract_source_url(card, search_url: str) -> str:
        """提取原文链接"""
        try:
            time_elements = card.eles('css:a[node-type="feed_list_item_date"]', timeout=0.5)
            if time_elements:
                href = time_elements[0].get_attribute('href')
                if href and href.startswith('http'):
                    return href

            link_selectors = [
                'css:a[href*="weibo"]',
                'css:.from a',
                'css:.content a'
            ]

            for selector in link_selectors:
                try:
                    elements = card.eles(selector, timeout=0.5)
                    if elements:
                        for element in elements:
                            href = element.get_attribute('href')
                            if href and 'weibo' in href and href.startswith('http'):
                                return href
                except:
                    continue

            return search_url

        except Exception as e:
            logger.debug(f"提取原文链接失败: {e}")
            return search_url
