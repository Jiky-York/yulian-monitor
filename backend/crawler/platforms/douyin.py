import logging
import re
import time
from datetime import datetime
from typing import Any, Dict, List

logger = logging.getLogger("MonitoringCrawler")

class RealDouyinCrawler:
    """真实抖音爬虫 - 专注于最新消息板块"""

    def __init__(self, page, parent_crawler=None):
        self.page = page
        self.parent_crawler = parent_crawler

    def _sleep(self, seconds: float):
        if self.parent_crawler and hasattr(self.parent_crawler, "_sleep"):
            self.parent_crawler._sleep(seconds)
        else:
            time.sleep(seconds)

    def search_douyin(self, keyword: str, max_results: int = 10) -> List[Dict[str, Any]]:
        """搜索抖音 - 专注于最新消息板块"""
        try:
            logger.info(f"开始搜索抖音关键词: {keyword}")
            search_url = f"https://www.douyin.com/search/{keyword}?type=video"

            self._set_anti_detection()

            logger.info(f"访问抖音搜索页面: {search_url}")
            self.page.get(search_url)

            self._sleep(15)
            logger.info("页面初始加载完成")

            if self.parent_crawler:
                self.page.run_js('')
                self.parent_crawler._wait_for_login('抖音', ['passport.douyin.com', 'login', '登录', '手机号'])
                self.parent_crawler._wait_for_captcha('抖音', ['验证码', 'captcha', '滑动验证', '安全验证', 'verify', '拼图'])

            self._click_latest_tab()

            self._sleep(5)

            self._scroll_multiple_times(3)

            results = self._extract_latest_news_data(keyword, max_results)

            logger.info(f"抖音搜索完成，获取 {len(results)} 条数据")
            return results

        except Exception as e:
            logger.error(f"抖音搜索出错: {e}")
            return []

    def _set_anti_detection(self):
        """设置反检测"""
        self.page.run_js('''
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
            Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh']});
            delete navigator.__proto__.webdriver;
        ''')
        self.page.set.window.size(1200, 800)

    def _click_latest_tab(self):
        """点击最新消息选项卡"""
        try:
            latest_tab_selector = '#search-toolbar-container > div:nth-child(3) > div > div._iW9pmZx > div:nth-child(2)'
            latest_tab = self.page.ele(f'css:{latest_tab_selector}', timeout=5)

            if latest_tab:
                latest_tab.click()
                logger.info("成功点击最新消息选项卡")
                return True
            else:
                logger.warning("未找到最新消息选项卡")
                return False
        except Exception as e:
            logger.error(f"点击最新消息选项卡失败: {e}")
            return False

    def _scroll_multiple_times(self, times: int):
        """多次滚动页面"""
        for i in range(times):
            self.page.scroll.to_bottom()
            logger.info(f"第{i + 1}次滚动页面")
            self._sleep(3)

    def _extract_latest_news_data(self, keyword: str, max_results: int) -> List[Dict[str, Any]]:
        """从最新消息板块提取数据"""
        results = []

        try:
            video_list_selector = '#search-result-container > div:nth-child(2) > ul'
            video_list = self.page.ele(f'css:{video_list_selector}', timeout=5)

            if not video_list:
                logger.warning("未找到视频列表容器")
                return results

            video_items = video_list.eles('css:li')
            logger.info(f"找到 {len(video_items)} 个视频项")

            for i, video_item in enumerate(video_items[:max_results]):
                try:
                    item_index = i + 1

                    content_selector = f'#search-result-container > div:nth-child(2) > ul > li:nth-child({item_index}) > div > a > div > div.DCS6T_qh > div > div.VDYK8Xd7'
                    user_selector = f'#search-result-container > div:nth-child(2) > ul > li:nth-child({item_index}) > div > a > div > div.DCS6T_qh > div > div.dW_QmDH1 > span.E3Qz9sDw > span.MZNczJmS'
                    time_selector = f'#search-result-container > div:nth-child(2) > ul > li:nth-child({item_index}) > div > a > div > div.DCS6T_qh > div > div.dW_QmDH1 > span.faDtinfi'
                    like_selector = f'#search-result-container > div:nth-child(2) > ul > li:nth-child({item_index}) > div > a > div > div.qe7sV8w4.videoImage > div > div.nDBG4MPu > div.qac2bCBB > div.z2lFLtJ0 > span'

                    content = ""
                    try:
                        content_elem = self.page.ele(f'css:{content_selector}', timeout=2)
                        if content_elem and content_elem.text.strip():
                            content = content_elem.text.strip()
                    except:
                        pass

                    if not content or keyword not in content:
                        continue

                    user_id = "抖音用户"
                    try:
                        user_elem = self.page.ele(f'css:{user_selector}', timeout=2)
                        if user_elem and user_elem.text.strip():
                            user_id = user_elem.text.strip()
                    except:
                        pass

                    publish_time = "未知"
                    try:
                        time_elem = self.page.ele(f'css:{time_selector}', timeout=2)
                        if time_elem and time_elem.text.strip():
                            publish_time = time_elem.text.strip()
                    except:
                        pass

                    likes = 0
                    try:
                        like_elem = self.page.ele(f'css:{like_selector}', timeout=2)
                        if like_elem and like_elem.text.strip():
                            like_text = like_elem.text.strip()
                            if '万' in like_text:
                                likes = int(float(like_text.replace('万', '')) * 10000)
                            else:
                                numbers = re.findall(r'\d+', like_text)
                                if numbers:
                                    likes = int(numbers[0])
                    except:
                        pass

                    content_hash = hash(content[:50])
                    if any(hash(r['content'][:50]) == content_hash for r in results):
                        continue

                    result = {
                        'platform': '抖音',
                        'content': content,
                        'keyword': keyword,
                        'publish_time': publish_time,
                        'ip_address': '未知',
                        'likes': likes,
                        'comments': 0,
                        'shares': 0,
                        'user_id': user_id,
                        'source_url': self.page.url,
                        'crawl_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    }

                    results.append(result)
                    logger.info(f"成功获取抖音内容 [{len(results)}]: {content[:50]}...")
                    logger.info(f"  用户: {user_id}, 点赞: {likes}, 时间: {publish_time}")

                except Exception as e:
                    logger.debug(f"解析抖音视频项 {i + 1} 出错: {e}")
                    continue

        except Exception as e:
            logger.error(f"提取最新消息数据出错: {e}")

        return results
