import logging
import re
import time
from datetime import datetime
from typing import Any, Dict, List

logger = logging.getLogger("MonitoringCrawler")

class RealRedBookCrawler:
    """真实小红书爬虫 - 专注于刚刚板块"""

    def __init__(self, page, parent_crawler=None):
        self.page = page
        self.parent_crawler = parent_crawler

    def _sleep(self, seconds: float):
        if self.parent_crawler and hasattr(self.parent_crawler, "_sleep"):
            self.parent_crawler._sleep(seconds)
        else:
            time.sleep(seconds)

    def search_redbook(self, keyword: str, max_results: int = 10) -> List[Dict[str, Any]]:
        """搜索小红书 - 专注于刚刚板块"""
        try:
            logger.info(f"开始搜索小红书关键词: {keyword}")
            search_url = f"https://www.xiaohongshu.com/search_result?keyword={keyword}"
            self.page.get(search_url)
            self._sleep(8)

            if self.parent_crawler:
                self.parent_crawler._wait_for_login('小红书', ['login', 'signin', '登录', '手机号登录'])
                self.parent_crawler._wait_for_captcha('小红书', ['验证码', 'captcha', '滑动', '安全验证', '拼图'])
            else:
                current_url = self.page.url
                page_text = self.page.ele('css:body').text if self.page.ele('css:body') else ''
                login_kws = ['login', 'signin', '登录', '手机号登录']
                if any(kw in current_url or kw in page_text for kw in login_kws):
                    print("\n[小红书] 检测到登录页面")
                    print("请在浏览器窗口完成登录后按 Enter 继续")
                    input()
                    self.page.get(search_url)
                    self._sleep(5)

                captcha_kws = ['验证码', 'captcha', '滑动', '安全验证', '拼图']
                page_text = self.page.ele('css:body').text if self.page.ele('css:body') else ''
                if any(kw in page_text for kw in captcha_kws):
                    print("\n[小红书] 检测到验证码")
                    print("请在浏览器窗口完成验证后按 Enter 继续")
                    input()
                    self._sleep(3)

            self._click_just_now_tab()

            self._sleep(5)

            self._scroll_multiple_times(3)

            results = self._extract_just_now_data(keyword, max_results)

            logger.info(f"小红书搜索完成，获取 {len(results)} 条真实数据")
            return results

        except Exception as e:
            logger.error(f"小红书搜索出错: {e}")
            return []

    def _click_just_now_tab(self):
        """点击刚刚选项卡"""
        try:
            just_now_tab_selector = '#global > div.main-container > div.with-side-bar.main-content > div > div > div.search-layout__middle > div.reds-sticky-box > div > div > div.content-container > button.tab.active'
            just_now_tab = self.page.ele(f'css:{just_now_tab_selector}', timeout=5)

            if just_now_tab:
                just_now_tab.click()
                logger.info("成功点击刚刚选项卡")
                return True
            else:
                logger.warning("未找到刚刚选项卡")
                return False
        except Exception as e:
            logger.error(f"点击刚刚选项卡失败: {e}")
            return False

    def _scroll_multiple_times(self, times: int):
        """多次滚动页面"""
        for i in range(times):
            self.page.scroll.to_bottom()
            logger.info(f"第{i + 1}次滚动页面")
            self._sleep(3)

    def _extract_just_now_data(self, keyword: str, max_results: int) -> List[Dict[str, Any]]:
        """从刚刚板块提取数据"""
        data_list = []

        try:
            sections = self.page.eles('css:section')
            if not sections:
                sections = self.page.eles('css:.note-item')

            logger.info(f"找到 {len(sections)} 个笔记项")

            for i, section in enumerate(sections):
                try:
                    content = ""
                    content_selectors = [
                        f'#exploreFeeds > section:nth-child({i + 1}) > div > div > a > span',
                        'css:a > span',
                        'css:.title',
                        'css:.content'
                    ]

                    for selector in content_selectors:
                        try:
                            if selector.startswith('#'):
                                element = self.page.ele(f'css:{selector}', timeout=1)
                            else:
                                element = section.ele(selector, timeout=1)

                            if element and element.text.strip():
                                content = element.text.strip()
                                break
                        except:
                            continue

                    if not content or keyword not in content:
                        continue

                    user_id = "未知作者"
                    user_selectors = [
                        f'#global > div.main-container > div.with-side-bar.main-content > div > div > div.search-layout__main > div.feeds-container > section:nth-child({i + 1}) > div > div > div > a > div > div.name > span',
                        'css:div.name span',
                        'css:.author-wrapper a span',
                        'css:.user-name'
                    ]

                    for selector in user_selectors:
                        try:
                            if selector.startswith('#'):
                                element = self.page.ele(f'css:{selector}', timeout=1)
                            else:
                                element = section.ele(selector, timeout=1)

                            if element and element.text.strip():
                                user_id = element.text.strip()
                                break
                        except:
                            continue

                    publish_time = "刚刚"
                    time_selectors = [
                        f'#global > div.main-container > div.with-side-bar.main-content > div > div > div.search-layout__main > div.feeds-container > section:nth-child({i + 1}) > div > div > div > a > div > div.time > span',
                        'css:div.time span',
                        'css:.time',
                        'css:.publish-time'
                    ]

                    for selector in time_selectors:
                        try:
                            if selector.startswith('#'):
                                element = self.page.ele(f'css:{selector}', timeout=1)
                            else:
                                element = section.ele(selector, timeout=1)

                            if element and element.text.strip():
                                publish_time = element.text.strip()
                                break
                        except:
                            continue

                    likes = 0
                    like_selectors = [
                        f'#exploreFeeds > section:nth-child({i + 1}) > div > div > div > span > span.count',
                        'css:.count',
                        'css:.like-count',
                        'css:[data-e2e="like-count"]'
                    ]

                    for selector in like_selectors:
                        try:
                            if selector.startswith('#'):
                                element = self.page.ele(f'css:{selector}', timeout=1)
                            else:
                                element = section.ele(selector, timeout=1)

                            if element and element.text.strip():
                                like_text = element.text.strip()
                                if '万' in like_text:
                                    likes = int(float(like_text.replace('万', '')) * 10000)
                                else:
                                    numbers = re.findall(r'\d+', like_text)
                                    if numbers:
                                        likes = int(numbers[0])
                                break
                        except:
                            continue

                    comments = 0
                    comment_selectors = [
                        'css:.comment-count',
                        'css:[data-e2e="comment-count"]'
                    ]

                    for selector in comment_selectors:
                        try:
                            element = section.ele(selector, timeout=1)
                            if element and element.text.strip():
                                comment_text = element.text.strip()
                                numbers = re.findall(r'\d+', comment_text)
                                if numbers:
                                    comments = int(numbers[0])
                                break
                        except:
                            continue

                    result = {
                        'platform': '小红书',
                        'content': content,
                        'keyword': keyword,
                        'publish_time': publish_time,
                        'ip_address': '未知',
                        'likes': likes,
                        'comments': comments,
                        'shares': 0,
                        'user_id': user_id,
                        'source_url': self.page.url,
                        'crawl_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    }

                    data_list.append(result)
                    logger.info(f"找到小红书内容: {content[:30]}... 点赞: {likes} 作者: {user_id} 时间: {publish_time}")

                    if len(data_list) >= max_results:
                        break

                except Exception as e:
                    logger.debug(f"解析小红书笔记项出错: {e}")
                    continue

        except Exception as e:
            logger.error(f"提取小红书信息出错: {e}")

        return data_list
