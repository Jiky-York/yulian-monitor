"""
地理信息处理工具 - IP属地解析、地名抽取与坐标一致性计算
"""
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class GeoUtils:
    """地理信息工具类"""

    # 省级行政区名称 -> (经度, 纬度)，取行政中心近似坐标
    PROVINCE_COORDINATES = {
        "北京": (116.4074, 39.9042),
        "天津": (117.2008, 39.0842),
        "上海": (121.4737, 31.2304),
        "重庆": (106.5516, 29.5630),
        "河北": (114.5025, 38.0455),
        "山西": (112.5492, 37.8706),
        "辽宁": (123.4328, 41.8045),
        "吉林": (125.3235, 43.8171),
        "黑龙江": (126.5349, 45.8038),
        "江苏": (118.7969, 32.0603),
        "浙江": (120.1551, 30.2741),
        "安徽": (117.2272, 31.8206),
        "福建": (119.2965, 26.0745),
        "江西": (115.8582, 28.6829),
        "山东": (117.1205, 36.6519),
        "河南": (113.6254, 34.7466),
        "湖北": (114.3054, 30.5931),
        "湖南": (112.9388, 28.2282),
        "广东": (113.2644, 23.1291),
        "海南": (110.3312, 20.0311),
        "四川": (104.0668, 30.5728),
        "贵州": (106.6302, 26.6477),
        "云南": (102.8329, 24.8801),
        "陕西": (108.9398, 34.3416),
        "甘肃": (103.8343, 36.0611),
        "青海": (101.7782, 36.6171),
        "台湾": (121.5654, 25.0330),
        "内蒙古": (111.7492, 40.8426),
        "广西": (108.3669, 22.8170),
        "西藏": (91.1175, 29.6497),
        "宁夏": (106.2782, 38.4664),
        "新疆": (87.6168, 43.8256),
        "香港": (114.1694, 22.3193),
        "澳门": (113.5439, 22.1987),
    }

    # 主要城市名称 -> (经度, 纬度)
    CITY_COORDINATES = {
        "深圳": (114.0579, 22.5431),
        "杭州": (120.1551, 30.2741),
        "成都": (104.0668, 30.5728),
        "武汉": (114.3054, 30.5931),
        "西安": (108.9398, 34.3416),
        "南京": (118.7969, 32.0603),
        "苏州": (120.5954, 31.2989),
        "郑州": (113.6254, 34.7466),
        "长沙": (112.9388, 28.2282),
        "济南": (117.1205, 36.6519),
        "青岛": (120.3826, 36.0671),
        "大连": (121.6147, 38.9140),
        "沈阳": (123.4328, 41.8045),
        "哈尔滨": (126.5349, 45.8038),
        "厦门": (118.0894, 24.4798),
        "福州": (119.2965, 26.0745),
        "昆明": (102.8329, 24.8801),
        "贵阳": (106.6302, 26.6477),
        "兰州": (103.8343, 36.0611),
        "乌鲁木齐": (87.6168, 43.8256),
        "拉萨": (91.1175, 29.6497),
        "广州": (113.2644, 23.1291),
        "石家庄": (114.5025, 38.0455),
        "太原": (112.5492, 37.8706),
        "长春": (125.3235, 43.8171),
        "合肥": (117.2272, 31.8206),
        "南昌": (115.8582, 28.6829),
        "呼和浩特": (111.7492, 40.8426),
        "南宁": (108.3669, 22.8170),
        "银川": (106.2782, 38.4664),
        "西宁": (101.7782, 36.6171),
        "海口": (110.3312, 20.0311),
        "宁波": (121.5440, 29.8683),
        "无锡": (120.3119, 31.4912),
        "佛山": (113.1214, 23.0218),
        "东莞": (113.7518, 23.0209),
        "珠海": (113.5767, 22.2707),
        "泉州": (118.6757, 24.8741),
        "温州": (120.6994, 27.9946),
        "徐州": (117.2848, 34.2058),
        "洛阳": (112.4539, 34.6197),
        "唐山": (118.1754, 39.6250),
        "烟台": (121.4479, 37.4636),
        "保定": (115.4643, 38.8740),
        "三亚": (109.5119, 18.2528),
        "桂林": (110.2900, 25.2736),
        "绵阳": (104.6790, 31.4675),
        "遵义": (106.9270, 27.7258),
        "大理": (100.2676, 25.6065),
        "丽江": (100.2338, 26.8721),
    }

    # IP归属地映射（兼容旧调用，合并省级与主要城市字典）
    IP_LOCATION_MAP = {**PROVINCE_COORDINATES, **CITY_COORDINATES}
    # 标准地名坐标字典别名，便于按名称批量查询
    LOCATION_COORDINATES = IP_LOCATION_MAP

    # 常见简称/别称 -> 标准地名（仅用于精确归一化，避免正文中的单字误匹配）
    LOCATION_ALIASES = {
        "京": "北京", "帝都": "北京", "京城": "北京",
        "沪": "上海", "申": "上海", "申城": "上海", "魔都": "上海",
        "津": "天津", "渝": "重庆", "蓉城": "成都", "蓉": "成都",
        "粤": "广东", "穗": "广州", "羊城": "广州", "鹏城": "深圳",
        "杭城": "杭州", "江城": "武汉", "星城": "长沙", "泉城": "济南",
        "岛城": "青岛", "鹭岛": "厦门", "春城": "昆明", "镐": "西安",
        "琼": "海南", "桂": "广西", "滇": "云南", "黔": "贵州",
        "蜀": "四川", "陕": "陕西", "甘": "甘肃", "陇": "甘肃",
        "青": "青海", "宁": "宁夏", "新": "新疆", "藏": "西藏",
        "蒙": "内蒙古", "冀": "河北", "晋": "山西", "辽": "辽宁",
        "吉": "吉林", "黑": "黑龙江", "苏": "江苏", "浙": "浙江",
        "皖": "安徽", "闽": "福建", "赣": "江西", "鲁": "山东",
        "豫": "河南", "鄂": "湖北", "湘": "湖南", "台": "台湾",
    }

    # 地名后缀与IP属地常见前缀
    LOCATION_SUFFIXES = (
        "特别行政区", "维吾尔自治区", "壮族自治区", "回族自治区",
        "自治区", "省", "市", "地区", "县", "区",
    )
    IP_DISPLAY_PREFIXES = (
        "IP属地：", "IP属地:", "IP属地", "IP：", "IP:",
        "来自", "发布于", "发布地：", "发布地:", "定位：", "定位:",
    )

    @staticmethod
    def normalize_location(location: Any) -> Optional[str]:
        """
        把"来自广东省""IP属地：深圳市""粤"等写法归一化为标准地名

        Args:
            location: 任意地名/IP属地字符串

        Returns:
            标准地名，无法识别时返回 None
        """
        if not location or not isinstance(location, str):
            return None

        cleaned = re.sub(r"\s+", "", location.strip())
        if not cleaned or cleaned in ("未知", "不详", "无", "暂无", "-"):
            return None

        for prefix in GeoUtils.IP_DISPLAY_PREFIXES:
            if cleaned.startswith(prefix):
                cleaned = cleaned[len(prefix):]
                break
        cleaned = cleaned.strip("：:，,。;；()（）[]【】\"'")
        if not cleaned:
            return None

        # 去除"省""市"等后缀后再查表
        for suffix in GeoUtils.LOCATION_SUFFIXES:
            if cleaned.endswith(suffix) and len(cleaned) > len(suffix):
                cleaned = cleaned[: -len(suffix)]
                break

        if cleaned in GeoUtils.LOCATION_ALIASES:
            cleaned = GeoUtils.LOCATION_ALIASES[cleaned]
        if cleaned in GeoUtils.LOCATION_COORDINATES:
            return cleaned

        # 未精确命中时，做一次包含匹配（长地名优先）
        for name in sorted(GeoUtils.LOCATION_COORDINATES, key=lambda x: (-len(x), x)):
            if name in cleaned:
                return name
        return None

    @staticmethod
    def extract_location_from_ip_display(ip_display: str) -> Optional[str]:
        """
        从IP显示字符串中提取地理位置

        例如：
        - "北京" -> "北京"
        - "来自广东" -> "广东"
        - "IP属地：上海" -> "上海"

        Args:
            ip_display: IP显示字符串

        Returns:
            地理位置名称（省/市）
        """
        if not ip_display or ip_display == "未知":
            return None

        normalized = GeoUtils.normalize_location(ip_display)
        if normalized:
            return normalized

        # 清理常见前缀后仍无法匹配时，保留短文本作为弱地理线索
        cleaned = ip_display.replace("IP属地：", "").replace("IP属地:", "").replace("来自", "").strip()
        return cleaned if 0 < len(cleaned) < 20 else None

    @staticmethod
    def extract_locations_from_text(text: Any, limit: int = 8) -> List[str]:
        """
        从内容/摘要/IP属地文本中抽取标准地名（按出现顺序去重，长地名优先）

        Args:
            text: 任意文本
            limit: 最多返回的地名数量

        Returns:
            标准地名列表
        """
        if not text or not isinstance(text, str) or limit <= 0:
            return []

        # 收集每个地名的首次出现位置，长地名优先，避免"乌鲁木齐"被短名截断
        candidates = []
        for name in GeoUtils.LOCATION_COORDINATES:
            match = re.search(re.escape(name), text)
            if match:
                candidates.append((match.start(), match.end(), name))
        candidates.sort(key=lambda item: (item[0], -(item[1] - item[0])))

        accepted = []
        occupied = []
        for start, end, name in candidates:
            # 跳过与已接受地名字符区间重叠的结果（如"上海南站"不再误抽出"海南"）
            if any(start < prev_end and end > prev_start for prev_start, prev_end in occupied):
                continue
            occupied.append((start, end))
            if name not in accepted:
                accepted.append(name)
            if len(accepted) >= limit:
                break
        return accepted

    @staticmethod
    def extract_location_from_text(text: Any) -> Optional[str]:
        """
        抽取文本中最主要的一个地名；无地名词但含坐标时，反推最近的已知地点

        Args:
            text: 任意文本

        Returns:
            标准地名或 None
        """
        locations = GeoUtils.extract_locations_from_text(text, limit=1)
        if locations:
            return locations[0]

        coord = GeoUtils.parse_coordinates(text)
        if coord:
            nearest = GeoUtils.nearest_location(coord)
            if nearest:
                return nearest[0]
        return None

    @staticmethod
    def get_coordinates(location: Any) -> Optional[Tuple[float, float]]:
        """
        获取地理位置的经纬度坐标

        Args:
            location: 地理位置名称（支持"广东省""来自上海"等写法）

        Returns:
            (经度, 纬度) 或 None
        """
        normalized = GeoUtils.normalize_location(location)
        if not normalized:
            return None
        return GeoUtils.LOCATION_COORDINATES.get(normalized)

    @staticmethod
    def parse_coordinates(value: Any) -> Optional[Tuple[float, float]]:
        """
        从文本、元组/列表或字典中解析 (经度, 纬度) 坐标

        支持格式：
        - "经度:116.4074,纬度:39.9042"
        - "116.4074,39.9042"
        - "116.4074°E, 39.9042°N"
        - (116.4074, 39.9042) / {"lng": 116.4074, "lat": 39.9042}

        Args:
            value: 含坐标信息的文本或结构

        Returns:
            (经度, 纬度) 或 None
        """
        if value is None:
            return None

        def _valid(lng: float, lat: float) -> Optional[Tuple[float, float]]:
            if -180 <= lng <= 180 and -90 <= lat <= 90:
                return (lng, lat)
            return None

        if isinstance(value, (tuple, list)) and len(value) >= 2:
            try:
                return _valid(float(value[0]), float(value[1]))
            except (TypeError, ValueError):
                return None

        if isinstance(value, dict):
            lng = next((value[k] for k in ("lng", "lon", "longitude", "经度") if value.get(k) is not None), None)
            lat = next((value[k] for k in ("lat", "latitude", "纬度") if value.get(k) is not None), None)
            try:
                return _valid(float(lng), float(lat))
            except (TypeError, ValueError):
                return None

        if not isinstance(value, str):
            return None

        text = value.strip()
        if not text:
            return None

        # 先匹配带标签的写法，避免把标签中的数字当成坐标
        label_pattern = r'经度[:\s]*(-?[0-9.]+).*?纬度[:\s]*(-?[0-9.]+)'
        label_match = re.search(label_pattern, text)
        if label_match:
            try:
                coord = _valid(float(label_match.group(1)), float(label_match.group(2)))
                if coord:
                    return coord
            except ValueError:
                pass

        label_pattern_reverse = r'纬度[:\s]*(-?[0-9.]+).*?经度[:\s]*(-?[0-9.]+)'
        label_match = re.search(label_pattern_reverse, text)
        if label_match:
            try:
                coord = _valid(float(label_match.group(2)), float(label_match.group(1)))
                if coord:
                    return coord
            except ValueError:
                pass

        # 再匹配 "xxx,yyy" / "xxx°E, yyy°N" 写法
        plain_pattern = r'(-?[0-9]+\.[0-9]+|-?[0-9]+)\s*[°度]?\s*[E东]?\s*[,，]\s*(-?[0-9]+\.[0-9]+|-?[0-9]+)\s*[°度]?\s*[N北]?'
        for match in re.finditer(plain_pattern, text):
            try:
                coord = _valid(float(match.group(1)), float(match.group(2)))
                if coord:
                    return coord
            except ValueError:
                continue
        return None

    @staticmethod
    def parse_gps_from_text(text: str) -> Optional[Tuple[float, float]]:
        """从文本中提取GPS坐标（保留旧接口，内部复用 parse_coordinates）"""
        return GeoUtils.parse_coordinates(text)

    @staticmethod
    def calculate_distance(
        coord1: Tuple[float, float],
        coord2: Tuple[float, float]
    ) -> float:
        """
        计算两个坐标之间的距离（单位：公里）
        使用 Haversine 公式；非法坐标返回 float("inf")，调用方需做有限性判断

        Args:
            coord1: (经度1, 纬度1)
            coord2: (经度2, 纬度2)

        Returns:
            距离（公里）
        """
        import math

        try:
            lng1, lat1 = float(coord1[0]), float(coord1[1])
            lng2, lat2 = float(coord2[0]), float(coord2[1])
        except (TypeError, ValueError, IndexError, KeyError):
            return float("inf")

        # 转换为弧度
        lng1, lat1, lng2, lat2 = map(math.radians, [lng1, lat1, lng2, lat2])

        # Haversine公式
        dlng = lng2 - lng1
        dlat = lat2 - lat1
        a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng/2)**2
        c = 2 * math.asin(math.sqrt(max(0.0, min(1.0, a))))

        # 地球半径（公里）
        r = 6371

        return c * r

    @staticmethod
    def nearest_location(
        coord: Tuple[float, float],
        max_distance_km: float = 200.0
    ) -> Optional[Tuple[str, float]]:
        """
        查找距坐标最近的已知地点（默认只接受 200 公里内，避免把境外坐标误判为国内地点）

        Args:
            coord: (经度, 纬度)
            max_distance_km: 可接受的最大距离

        Returns:
            (标准地名, 距离公里) 或 None
        """
        import math

        best_name, best_distance = None, float("inf")
        for name, known in GeoUtils.LOCATION_COORDINATES.items():
            distance = GeoUtils.calculate_distance(coord, known)
            if math.isfinite(distance) and distance < best_distance:
                best_name, best_distance = name, distance
        if best_name and best_distance <= max_distance_km:
            return (best_name, round(best_distance, 1))
        return None

    @staticmethod
    def evaluate_location_consistency(locations: List[str]) -> Dict[str, Any]:
        """
        评估多源地名的一致性：坐标数量、最大跨度与一致性得分

        Args:
            locations: 标准地名列表（可含重复）

        Returns:
            {"distinct_locations": [...], "coordinate_count": n,
             "max_distance_km": ..., "consistency": "...", "score": 0-100}
        """
        import math

        distinct = []
        coord_map = {}
        for name in locations or []:
            if name and name not in distinct:
                distinct.append(name)
            coord = GeoUtils.get_coordinates(name)
            if coord and name not in coord_map:
                coord_map[name] = coord
        coords = list(coord_map.values())

        if not coords:
            return {
                "distinct_locations": distinct,
                "coordinate_count": 0,
                "max_distance_km": None,
                "consistency": "无可定位坐标，一致性无法判断",
                "score": 45,
            }

        max_distance = 0.0
        for i in range(len(coords)):
            for j in range(i + 1, len(coords)):
                distance = GeoUtils.calculate_distance(coords[i], coords[j])
                if math.isfinite(distance) and distance > max_distance:
                    max_distance = distance

        if max_distance <= 200:
            score, consistency = 100, "地理位置高度集中"
        elif max_distance <= 800:
            score, consistency = 80, "地理位置较为集中"
        elif max_distance <= 2000:
            score, consistency = 60, "地理位置较为分散"
        else:
            score, consistency = 40, "地理位置分布广泛"

        return {
            "distinct_locations": distinct,
            "coordinate_count": len(coords),
            "max_distance_km": round(max_distance, 1),
            "consistency": consistency,
            "score": score,
        }
