import logging
import os
import time
from datetime import datetime
from typing import Any, Dict, List

from crawler.extractors.weibo import WeiboDataExtractor
from crawler.filters import ContentFilter, VocabularyManager
from crawler.platforms.douyin import RealDouyinCrawler
from crawler.platforms.redbook import RealRedBookCrawler
from crawler.storage import DataStorage, NullDataStorage

logger = logging.getLogger("MonitoringCrawler")

class RealDataCrawler:
    """真实数据爬虫 - 只使用真实数据"""

    def __init__(self, user_data_path: str = None, enable_sqlite_storage: bool = True):
        """
        初始化爬虫
        
        Args:
            user_data_path: 浏览器用户数据目录路径，用于保存cookies和登录状态
                          如果为None，每次都是新实例
                          如果指定路径，则可以复用登录状态
            enable_sqlite_storage: 是否启用爬虫内部 SQLite 存储。
                          Web 后端模式应关闭，由 PostgreSQL 统一落库。
        """
        if user_data_path:
            from DrissionPage import ChromiumOptions
            from DrissionPage import ChromiumPage
            options = ChromiumOptions()
            options.set_user_data_path(user_data_path)
            self.page = ChromiumPage(addr_or_opts=options)
            logger.info(f"爬虫使用用户数据目录: {user_data_path}")
        else:
            from DrissionPage import ChromiumPage
            self.page = ChromiumPage()
            logger.info("爬虫使用临时浏览器会话")
        
        self.fast_mode = os.getenv('CRAWLER_FAST_MODE', '1').lower() in ('1', 'true', 'yes', 'on')
        self.sleep_scale = float(os.getenv('CRAWLER_SLEEP_SCALE', '0.45' if self.fast_mode else '1.0'))
        self.vocabulary_manager = VocabularyManager()
        self.data_storage = DataStorage() if enable_sqlite_storage else NullDataStorage()
        self.content_filter = ContentFilter()
        self.weibo_extractor = WeiboDataExtractor()
        self.redbook_crawler = RealRedBookCrawler(self.page, parent_crawler=self)
        self.douyin_crawler = RealDouyinCrawler(self.page, parent_crawler=self)

    def _sleep(self, seconds: float):
        actual = max(0.5, seconds * self.sleep_scale)
        time.sleep(actual)

    def _wait_for_login(self, platform: str, login_keywords: list) -> bool:
        """检测登录页面并等待人工处理。"""
        current_url = self.page.url
        page_text = self.page.ele('css:body').text if self.page.ele('css:body') else ''
        is_login_page = any(kw in current_url or kw in page_text for kw in login_keywords)
        if is_login_page:
            print(f"\n[{platform}] 检测到登录页面")
            print("请在浏览器窗口完成登录后按 Enter 继续")
            input()
            logger.info(f"{platform} 用户已确认登录，继续运行")
            return True
        return False

    def _wait_for_captcha(self, platform: str, captcha_keywords: list) -> bool:
        """检测验证码页面并等待人工处理。"""
        page_text = self.page.ele('css:body').text if self.page.ele('css:body') else ''
        current_url = self.page.url
        is_captcha = any(kw in page_text or kw in current_url for kw in captcha_keywords)
        if is_captcha:
            print(f"\n[{platform}] 检测到验证码")
            print("请在浏览器窗口完成验证后按 Enter 继续")
            input()
            self._sleep(3)
            logger.info(f"{platform} 用户已通过验证码，继续运行")
            return True
        return False

    def direct_search(self, keyword: str, platform: str = "all", max_results: int = 10) -> List[Dict[str, Any]]:
        """直接搜索方法 - 只使用真实数据"""
        logger.info(f"直接搜索: 关键词={keyword}, 平台={platform}")

        all_results = []

        try:
            if platform in ["all", "微博"]:
                logger.info("开始搜索微博...")
                weibo_data = self._search_weibo_direct(keyword, max_results)
                if weibo_data:
                    all_results.extend(weibo_data)
                    logger.info(f"微博搜索完成，获取 {len(weibo_data)} 条数据")
                else:
                    logger.warning("微博搜索未获取到数据")
                if platform == "all" and len(all_results) >= max_results:
                    logger.info(f"已达到目标数量 {max_results}，提前结束多平台抓取")
                    all_results = all_results[:max_results]
                    platform = "__done__"

            if platform in ["all", "抖音"]:
                logger.info("开始搜索抖音...")
                douyin_data = self.douyin_crawler.search_douyin(keyword, max_results)
                if douyin_data:
                    all_results.extend(douyin_data)
                    logger.info(f"抖音搜索完成，获取 {len(douyin_data)} 条数据")
                else:
                    logger.warning("抖音搜索未获取到数据")
                if platform == "all" and len(all_results) >= max_results:
                    logger.info(f"已达到目标数量 {max_results}，提前结束多平台抓取")
                    all_results = all_results[:max_results]
                    platform = "__done__"

            if platform in ["all", "小红书"]:
                logger.info("开始搜索小红书...")
                redbook_data = self.redbook_crawler.search_redbook(keyword, max_results)
                if redbook_data:
                    all_results.extend(redbook_data)
                    logger.info(f"小红书搜索完成，获取 {len(redbook_data)} 条数据")
                else:
                    logger.warning("小红书搜索未获取到数据")

        except Exception as e:
            logger.error(f"搜索过程中出错: {e}")

        for result in all_results:
            try:
                self.data_storage.save_monitoring_data(result)
            except Exception as e:
                logger.error(f"保存数据失败: {e}")

        logger.info(f"所有平台搜索完成，总计获取 {len(all_results)} 条数据")
        return all_results

    def _search_weibo_direct(self, keyword: str, max_results: int = 10) -> List[Dict[str, Any]]:
        """直接搜索微博 - 专注于实时板块"""
        try:
            logger.info(f"开始搜索微博关键词: {keyword}")
            search_url = f"https://s.weibo.com/weibo?q={keyword}"
            self.page.get(search_url)
            self._sleep(6)

            self._wait_for_login('微博', ['login.weibo.com', 'passport.weibo.com', '登录微博', '登录后'])
            self._wait_for_captcha('微博', ['验证码', 'captcha', '安全验证', '滑动'])

            self._click_realtime_tab()

            self._sleep(5)

            results = []
            weibo_cards = self.page.eles('css:div.card-wrap')

            logger.info(f"找到 {len(weibo_cards)} 个微博卡片")

            collected_count = 0
            for card in weibo_cards:
                try:
                    raw_content = self.weibo_extractor.extract_content(card)
                    if not raw_content or keyword not in raw_content:
                        continue

                    content = self.content_filter.extract_clean_content(raw_content)
                    if len(content) < 25:
                        continue

                    publish_time = self.weibo_extractor.extract_publish_time(card)
                    likes, comments, shares = self.weibo_extractor.extract_interaction_data(card)
                    user_id = self.weibo_extractor.extract_user_id(card)
                    source_url = self.weibo_extractor.extract_source_url(card, search_url)

                    ip_address = "未知"

                    content_hash = hash(content[:50])
                    if any(hash(r['content'][:50]) == content_hash for r in results):
                        continue

                    self.vocabulary_manager.record_occurrence(keyword, "微博")

                    result = {
                        'platform': '微博',
                        'content': content,
                        'keyword': keyword,
                        'publish_time': publish_time,
                        'ip_address': ip_address,
                        'likes': likes,
                        'comments': comments,
                        'shares': shares,
                        'user_id': user_id,
                        'source_url': source_url,
                        'crawl_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    }

                    results.append(result)
                    collected_count += 1
                    logger.info(f"找到有效微博内容 [{collected_count}]: {content[:50]}...")
                    logger.info(f"  时间: {publish_time}, 赞: {likes}, 评: {comments}, 转: {shares}, 用户: {user_id}")

                    if collected_count >= max_results:
                        break

                except Exception as e:
                    logger.debug(f"解析微博元素出错: {e}")
                    continue

            logger.info(f"微博搜索完成，获取 {len(results)} 条有效数据")
            return results

        except Exception as e:
            logger.error(f"微博搜索出错: {e}")
            return []

    def _click_realtime_tab(self):
        """点击实时选项卡"""
        try:
            realtime_tab_selector = 'body > div:nth-child(3) > div.m-main > div > div.m-main-nav > ul > li:nth-child(3) > a'
            realtime_tab = self.page.ele(f'css:{realtime_tab_selector}', timeout=5)

            if realtime_tab:
                realtime_tab.click()
                logger.info("成功点击实时选项卡")
                return True
            else:
                logger.warning("未找到实时选项卡")
                return False
        except Exception as e:
            logger.error(f"点击实时选项卡失败: {e}")
            return False

    def monitor_platforms(self):
        """监测所有平台"""
        logger.info("开始平台监测...")
        all_keywords = self.vocabulary_manager.get_all_keywords()

        for keyword in all_keywords[:2]:
            logger.info(f"监测关键词: {keyword}")
            self.direct_search(keyword, "all", 5)
            time.sleep(3)

    def generate_excel_report(self, filename: str = None) -> str:
        """生成Excel报告"""
        import pandas as pd

        if not filename:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"监测报告_{timestamp}.xlsx"

        os.makedirs('reports', exist_ok=True)
        filepath = os.path.join('reports', filename)

        try:
            recent_data = self.data_storage.get_recent_data(1)

            if not recent_data:
                logger.warning("没有数据可导出")
                return None

            df = pd.DataFrame(recent_data)

            # 打印各平台数据统计
            platform_counts = df['platform'].value_counts()
            logger.info(f"各平台数据量统计: {dict(platform_counts)}")

            column_order = ['platform', 'content', 'keyword', 'publish_time', 'ip_address',
                            'likes', 'comments', 'shares', 'user_id', 'source_url', 'crawl_time']

            existing_columns = [col for col in column_order if col in df.columns]
            df = df[existing_columns]

            column_mapping = {
                'platform': '平台',
                'content': '发布内容',
                'keyword': '触发关键词',
                'publish_time': '发布时间',
                'ip_address': 'IP地址',
                'likes': '点赞量',
                'comments': '评论量',
                'shares': '转发量',
                'user_id': '用户ID',
                'source_url': '原文链接',
                'crawl_time': '爬取时间'
            }
            df = df.rename(columns=column_mapping)

            with pd.ExcelWriter(filepath, engine='openpyxl') as writer:
                platforms = df['平台'].unique()

                for platform in platforms:
                    platform_data = df[df['平台'] == platform]
                    sheet_name = platform[:31]
                    platform_data.to_excel(writer, sheet_name=sheet_name, index=False)

                    worksheet = writer.sheets[sheet_name]
                    for col in worksheet.columns:
                        max_length = 0
                        column = col[0].column_letter
                        for cell in col:
                            try:
                                if len(str(cell.value)) > max_length:
                                    max_length = len(str(cell.value))
                            except:
                                pass
                        adjusted_width = min(max_length + 2, 50)
                        worksheet.column_dimensions[column].width = adjusted_width

            logger.info(f"Excel报告已生成: {filepath}")
            return filepath

        except Exception as e:
            logger.error(f"生成Excel报告失败: {e}")
            return None

    def close(self):
        """关闭浏览器"""
        try:
            self.page.close()
            self.data_storage.close()
        except:
            pass
