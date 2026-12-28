import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import type { PointerEvent as ReactPointerEvent } from 'react';
import { MapPin } from 'lucide-react';
import chinaGeoText from '../assets/china.geo.json?raw';
// 真实 Natural Earth 1:110m 陆地轮廓（world-atlas land-110m 解码后精简到两位小数）
import worldGeoText from '../assets/world.geo.json?raw';
import './GeoMap.css';

// ── 事件地理标注点（与 /api/analysis/geo 返回结构一致）──────────────
export interface GeoPoint {
    id: number | string;
    title: string;
    lat: number;
    lng: number;
    location: string;
    risk_level: string;
    heat_score: number;
    article_count: number;
    credibility_score: number;
    scope?: 'domestic' | 'overseas';
    image_url?: string;
    source_url?: string;
    category?: string;
    time?: string;
}

// ── 可切换的底图图层与投影视图 ────────────────────────────────────
export type MapLayer = 'outline' | 'satellite' | 'terrain';
export type MapScope = 'china' | 'global';

interface GeoMapProps {
    points: GeoPoint[];
    height?: number;
    onSelect?: (p: GeoPoint) => void;
    showLegend?: boolean;
    activeId?: number | string | null;
    layer?: MapLayer;
    scope?: MapScope;
    // 页面已提供统一口径切换时可关闭内置控件，避免同屏出现两组「中国 / 全球」按钮
    showScopeSwitch?: boolean;
}

const LAYER_OPTIONS: { value: MapLayer; label: string }[] = [
    { value: 'outline', label: '行政轮廓' },
    { value: 'satellite', label: '卫星影像' },
    { value: 'terrain', label: '地形晕渲' },
];
const SCOPE_OPTIONS: { value: MapScope; label: string }[] = [
    { value: 'china', label: '中国' },
    { value: 'global', label: '全球' },
];

interface GeoFeature {
    properties: { name: string; adcode: number | string };
    geometry: { type: string; coordinates: number[][][] | number[][][][] };
}
interface GeoCollection { features: GeoFeature[] }

// ── 风险等级配色与中文标签 ─────────────────────────────────────────
export const RISK_COLORS: Record<string, string> = {
    critical: '#DC2626',
    high: '#F59E0B',
    medium: '#FBBF24',
    low: '#10B981',
};
export const RISK_LABELS: Record<string, string> = {
    critical: '重大风险',
    high: '高风险',
    medium: '中风险',
    low: '低风险',
};

const WIDTH = 1000;
const HEIGHT = 720;
const RAD = Math.PI / 180;
const MAIN_BOUNDS = { minLng: 73, maxLng: 136, minLat: 16, maxLat: 55 };
const GLOBAL_BOUNDS = { minLng: -180, maxLng: 180, minLat: -60, maxLat: 80 };
const INSET_BOUNDS = { minLng: 106, maxLng: 124, minLat: 3, maxLat: 25 };
const INSET_BOX = { x: 858, y: 508, w: 126, h: 192 };

interface Projector {
    (lng: number, lat: number): [number, number];
    offX: number;
    offY: number;
    scale: number;
}
interface Bounds { minLng: number; maxLng: number; minLat: number; maxLat: number }
interface Box { x: number; y: number; w: number; h: number }

// 简易墨卡托投影：纬度先换算为墨卡托纵坐标，再等比映射到 SVG 画布
function mercatorY(lat: number) {
    const safe = Math.max(-80, Math.min(80, lat));
    return Math.log(Math.tan(Math.PI / 4 + safe * RAD / 2));
}

function createProjector(bounds: Bounds, box: Box): Projector {
    const { minLng, maxLng, minLat, maxLat } = bounds;
    const { x, y, w, h } = box;
    const top = mercatorY(maxLat);
    const spanX = (maxLng - minLng) * RAD;
    const spanY = top - mercatorY(minLat);
    const scale = Math.min(w / spanX, h / spanY);
    const offX = x + (w - spanX * scale) / 2;
    const offY = y + (h - spanY * scale) / 2;
    // 附带偏移与比例尺，供 Web Mercator 瓦片层做像素级对齐
    const project = ((lng: number, lat: number): [number, number] => [
        offX + (lng - minLng) * RAD * scale,
        offY + (top - mercatorY(lat)) * scale,
    ]) as Projector;
    project.offX = offX;
    project.offY = offY;
    project.scale = scale;
    return project;
}

function ringsOf(feature: GeoFeature): number[][][] {
    return feature.geometry.type === 'MultiPolygon'
        ? (feature.geometry.coordinates as number[][][][]).flat()
        : feature.geometry.coordinates as number[][][];
}

function buildPath(rings: number[][][], project: Projector): string {
    return rings.map((ring) => ring.map((point, index) => {
        const [px, py] = project(point[0], point[1]);
        return `${index === 0 ? 'M' : 'L'}${px.toFixed(1)},${py.toFixed(1)}`;
    }).join('') + 'Z').join('');
}

// 轮廓数据只在模块加载时计算一次，避免每次渲染重复遍历两万多个坐标点
const geo = JSON.parse(chinaGeoText) as GeoCollection;
const worldLand = JSON.parse(worldGeoText) as { type: string; coordinates: number[][][][] };
const projectMain = createProjector(MAIN_BOUNDS, { x: 0, y: 0, w: WIDTH, h: HEIGHT });
const projectGlobal = createProjector(GLOBAL_BOUNDS, { x: 0, y: 0, w: WIDTH, h: HEIGHT });
const projectInset = createProjector(INSET_BOUNDS, INSET_BOX);

// 全球视图淡经纬网：每 30° 一条经线 / 纬线，端点不重复标注
const GRATICULE_LNGS = [-180, -150, -120, -90, -60, -30, 0, 30, 60, 90, 120, 150, 180];
const GRATICULE_LATS = [-60, -30, 0, 30, 60];

function degreeLabel(value: number, axis: 'lng' | 'lat') {
    if (value === 0) return '0°';
    const suffix = axis === 'lng' ? (value > 0 ? 'E' : 'W') : (value > 0 ? 'N' : 'S');
    return `${Math.abs(value)}°${suffix}`;
}

// ── 真实瓦片底图：Web Mercator 世界像素与当前投影精确对齐 ──────────
// ArcGIS 公开服务无需 API key；全球视图用更低层级，缩放时按视图大小提升层级
const TILE_SIZE = 256;
const TILE_BASE_Z: Record<MapScope, number> = { china: 4, global: 2 };
const MAX_TILE_Z = 6;
const MIN_ZOOM = 1;
const MAX_ZOOM = 6;
type TileLayer = Exclude<MapLayer, 'outline'>;

const TILE_SERVICES: Record<TileLayer, string> = {
    satellite: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile',
    terrain: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Shaded_Relief/MapServer/tile',
};

interface MapTile { key: string; href: string; x: number; y: number }
interface TileSpec { s: number; tx: number; ty: number; tiles: MapTile[] }
interface ViewState { k: number; tx: number; ty: number }

// 世界像素 Y = (π - mercatorY(lat)) / 2π · W，注意归一化用的是 π 而非 π/2；
// 早期版本用了 π/2，瓦片整体错开 4 个 z=4 瓦片带（中国轮廓下显示的是北极影像）。
function buildTileLayer(service: string, project: Projector, viewBounds: Bounds,
                         z: number, visible: Box): TileSpec {
    const world = TILE_SIZE * 2 ** z;
    const s = 2 * Math.PI * project.scale / world;
    const tx = project.offX - ((viewBounds.minLng + 180) / 360 * world) * s;
    const ty = project.offY + (mercatorY(viewBounds.maxLat) - Math.PI) * project.scale;
    const maxIndex = 2 ** z - 1;
    const clamp = (value: number) => Math.max(0, Math.min(maxIndex, value));
    const fromX = clamp(Math.floor((visible.x - tx) / s / TILE_SIZE));
    const toX = clamp(Math.floor((visible.x + visible.w - tx) / s / TILE_SIZE));
    const fromY = clamp(Math.floor((visible.y - ty) / s / TILE_SIZE));
    const toY = clamp(Math.floor((visible.y + visible.h - ty) / s / TILE_SIZE));
    const tiles: MapTile[] = [];
    for (let y = fromY; y <= toY; y++) {
        for (let x = fromX; x <= toX; x++) {
            tiles.push({
                key: `${z}/${x}/${y}`,
                href: `${service}/${z}/${y}/${x}`,
                x: x * TILE_SIZE,
                y: y * TILE_SIZE,
            });
        }
    }
    return { s, tx, ty, tiles };
}

// 缩放/平移后内容始终覆盖画布，避免拖出空白边界
function clampView(next: ViewState): ViewState {
    return {
        k: next.k,
        tx: Math.max(WIDTH * (1 - next.k), Math.min(0, next.tx)),
        ty: Math.max(HEIGHT * (1 - next.k), Math.min(0, next.ty)),
    };
}
const provincePathSet = (project: Projector) => geo.features
    .filter((feature) => !!feature.properties.name)
    .map((feature) => ({ name: feature.properties.name, d: buildPath(ringsOf(feature), project) }));
// 两套视图的省界同样只在模块加载时投影一次；全球视图下中国轮廓自然缩小
const provincePaths = provincePathSet(projectMain);
const provincePathsGlobal = provincePathSet(projectGlobal);
// 全球视图的真实陆地轮廓：剔除完全落在视野外的环，减少无意义的绘制
const worldRings = worldLand.coordinates.flat().filter((ring) => ring.some(
    ([lng, lat]) => lng >= GLOBAL_BOUNDS.minLng && lng <= GLOBAL_BOUNDS.maxLng
        && lat >= GLOBAL_BOUNDS.minLat && lat <= GLOBAL_BOUNDS.maxLat,
));
const worldLandPath = buildPath(worldRings, projectGlobal);
// 缩略图同时放入南海断续线与海南省的南海诸岛，避免主图把南部岛礁裁掉
const southSeaPath = geo.features
    .filter((feature) => !feature.properties.name || feature.properties.name === '海南省')
    .map((feature) => {
        const rings = feature.properties.name
            ? ringsOf(feature).filter((ring) => ring.every((point) => point[1] < 22))
            : ringsOf(feature);
        return buildPath(rings, projectInset);
    })
    .join('');

// 去掉省级行政区后缀，便于用「四川省成都市」这类地点文字反查所属省份
function shortName(name: string) {
    return name.replace(/(特别行政区|维吾尔自治区|壮族自治区|回族自治区|自治区|省|市)$/, '');
}

interface DrawnPoint {
    point: GeoPoint;
    x: number;
    y: number;
    r: number;
    color: string;
}

interface HoverState { point: GeoPoint; x: number; y: number }

export function GeoMap({ points, height = 420, onSelect, showLegend = true, activeId = null, layer: layerProp = 'outline', scope: scopeProp = 'china', showScopeSwitch = true }: GeoMapProps) {
    const wrapRef = useRef<HTMLDivElement>(null);
    const frameRef = useRef<HTMLDivElement>(null);
    const [hover, setHover] = useState<HoverState | null>(null);
    const [wrapWidth, setWrapWidth] = useState(WIDTH);
    const [layer, setLayer] = useState<MapLayer>(layerProp);
    const [viewScope, setViewScope] = useState<MapScope>(scopeProp);
    const [view, setView] = useState<ViewState>({ k: 1, tx: 0, ty: 0 });
    const [panning, setPanning] = useState(false);
    const [failedTiles, setFailedTiles] = useState<Set<string>>(() => new Set());
    const dragRef = useRef<{ x: number; y: number; tx: number; ty: number } | null>(null);
    const draggedRef = useRef(false);
    const clipId = `geo-main-clip-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`;
    const isGlobal = viewScope === 'global';
    // 当前视图的投影范围与投影器：圆点与省界统一按它换算
    const bounds = isGlobal ? GLOBAL_BOUNDS : MAIN_BOUNDS;
    const project = isGlobal ? projectGlobal : projectMain;
    const currentProvincePaths = isGlobal ? provincePathsGlobal : provincePaths;

    // 外部 prop 作为初始/同步值，控件本身始终可独立切换
    useEffect(() => setLayer(layerProp), [layerProp]);
    useEffect(() => setViewScope(scopeProp), [scopeProp]);
    // 切换视图时重置缩放，避免中国/全球视图继承彼此的平移位置
    useEffect(() => setView({ k: 1, tx: 0, ty: 0 }), [viewScope]);

    // 以指定画布锚点为中心缩放：锚点下的地理坐标在缩放前后保持不动
    const zoomBy = useCallback((factor: number, sx: number, sy: number) => {
        setView((prev) => {
            const k = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, prev.k * factor));
            const cx = (sx - prev.tx) / prev.k;
            const cy = (sy - prev.ty) / prev.k;
            return clampView({ k, tx: sx - k * cx, ty: sy - k * cy });
        });
    }, []);

    // 原生非被动监听才能 preventDefault，避免滚轮同时滚动整页
    useEffect(() => {
        const el = frameRef.current;
        if (!el) return;
        const onWheel = (event: WheelEvent) => {
            // 地图嵌在长页面中，只有 Ctrl/⌘ + 滚轮才缩放，普通滚轮仍滚动页面
            if (!event.deltaY || (!event.ctrlKey && !event.metaKey)) return;
            event.preventDefault();
            const rect = el.getBoundingClientRect();
            const sx = (event.clientX - rect.left) / (rect.width / WIDTH);
            const sy = (event.clientY - rect.top) / (rect.height / HEIGHT);
            zoomBy(event.deltaY < 0 ? 1.22 : 1 / 1.22, sx, sy);
        };
        el.addEventListener('wheel', onWheel, { passive: false });
        return () => el.removeEventListener('wheel', onWheel);
    }, [zoomBy]);

    // 跟随容器宽度变化，保证悬浮卡与图例始终贴合等比缩放后的地图
    useEffect(() => {
        const el = wrapRef.current;
        if (!el) return;
        setWrapWidth(el.clientWidth);
        const observer = new ResizeObserver((entries) => setWrapWidth(entries[0].contentRect.width));
        observer.observe(el);
        return () => observer.disconnect();
    }, []);

    // 有事件落入的省份用稍深的底色点亮，形成全局态势的粗略分布感
    const highlighted = useMemo(() => {
        const names = new Set<string>();
        points.forEach((point) => {
            const loc = point.location ?? '';
            provincePaths.forEach((province) => {
                if (shortName(province.name) && loc.includes(shortName(province.name))) names.add(province.name);
            });
        });
        return names;
    }, [points]);

    const drawn = useMemo<DrawnPoint[]>(() => points
        // 超出当前视图投影范围的点直接跳过，不做坐标兜底或伪造
        .filter((point) => Number.isFinite(point.lat) && Number.isFinite(point.lng)
            && point.lng >= bounds.minLng && point.lng <= bounds.maxLng
            && point.lat >= bounds.minLat && point.lat <= bounds.maxLat)
        .map((point, index) => {
            // 同一地点多个事件做极小偏移，避免圆点完全重叠
            const [px, py] = project(point.lng, point.lat);
            const heat = Math.max(0, Number(point.heat_score) || 0);
            return {
                point,
                x: px + ((index % 7) - 3) * 2,
                y: py + ((Math.floor(index / 7) % 5) - 2) * 2,
                r: 3.6 + Math.min(Math.sqrt(heat), 10) * 1.05,
                color: RISK_COLORS[point.risk_level] ?? '#6B7280',
            };
        })
        // 投影结果再按画布范围裁剪一次，确保不会画到画布外
        .filter(({ x, y, r }) => x + r >= 0 && x - r <= WIDTH && y + r >= 0 && y - r <= HEIGHT),
    [points, isGlobal]);

    const showHover = (point: GeoPoint, clientX: number, clientY: number) => {
        // 悬浮坐标与实际绘图层同一参照系，缩放/居中后不会偏移
        const rect = frameRef.current?.getBoundingClientRect();
        if (!rect) return;
        setHover({ point, x: clientX - rect.left, y: clientY - rect.top });
    };

    // 画布按容器等比缩放，并让 SVG 与所有浮层共用同一块实际绘图区域，
    // 避免 xMidYMid 留白导致控件浮在地图外、图例压住地图（中国/全球视图一致）
    const drawingScale = Math.min(wrapWidth / WIDTH, height / HEIGHT);
    const drawingW = WIDTH * drawingScale;
    const drawingH = HEIGHT * drawingScale;
    const mapLeft = (wrapWidth - drawingW) / 2;
    const tooltipLeft = hover ? Math.min(Math.max(hover.x + 14, 8), Math.max(8, drawingW - 236)) : 0;
    const tooltipTop = hover ? Math.min(Math.max(hover.y - 96, 8), Math.max(8, drawingH - 110)) : 0;

    // 瓦片图层与层级随视图、投影器和缩放联动，中国/全球视图均可使用影像与晕渲
    const tileLayer: TileLayer | null = layer === 'outline' ? null : layer;
    const tileZoom = Math.min(MAX_TILE_Z, TILE_BASE_Z[viewScope] + Math.floor(Math.log2(view.k)));
    // 内容整体缩放后，圆点与线宽反向缩放，放大时只增加地理细节、不放大标记
    const strokeScale = 1 / view.k;
    // 当前可见的内容坐标范围，只请求覆盖视口的瓦片
    const x0 = Math.max(0, -view.tx / view.k);
    const y0 = Math.max(0, -view.ty / view.k);
    const x1 = Math.min(WIDTH, (WIDTH - view.tx) / view.k);
    const y1 = Math.min(HEIGHT, (HEIGHT - view.ty) / view.k);
    const tileSpec = tileLayer
        ? buildTileLayer(TILE_SERVICES[tileLayer], project, bounds, tileZoom,
            { x: x0, y: y0, w: Math.max(0, x1 - x0), h: Math.max(0, y1 - y0) })
        : null;
    // 瓦片全部不可用时回退到轮廓配色，保证省界在任何网络条件下都清晰可见
    const tileFallback = !!tileSpec && tileSpec.tiles.length > 0 && failedTiles.size >= tileSpec.tiles.length;
    const tileStrokes = !!tileSpec && !tileFallback;
    // 切换图层/视图/瓦片层级时清空失败记录，让瓦片重新尝试一次（不循环重试）
    useEffect(() => setFailedTiles(new Set()), [layer, viewScope, tileZoom]);
    const hideTile = (key: string) => setFailedTiles((prev) => {
        if (prev.has(key)) return prev;
        const next = new Set(prev);
        next.add(key);
        return next;
    });

    const handlePointerDown = (event: ReactPointerEvent<SVGSVGElement>) => {
        if (view.k <= 1 || event.button !== 0) return;
        dragRef.current = { x: event.clientX, y: event.clientY, tx: view.tx, ty: view.ty };
        draggedRef.current = false;
        setPanning(true);
        try { event.currentTarget.setPointerCapture(event.pointerId); } catch { /* 合成事件无活动指针时忽略 */ }
    };
    const handlePointerMove = (event: ReactPointerEvent<SVGSVGElement>) => {
        const drag = dragRef.current;
        if (!drag) return;
        if (Math.abs(event.clientX - drag.x) + Math.abs(event.clientY - drag.y) > 3) draggedRef.current = true;
        const dx = (event.clientX - drag.x) / drawingScale;
        const dy = (event.clientY - drag.y) / drawingScale;
        setView((prev) => clampView({ k: prev.k, tx: drag.tx + dx, ty: drag.ty + dy }));
    };
    const handlePointerUp = (event: ReactPointerEvent<SVGSVGElement>) => {
        if (!dragRef.current) return;
        dragRef.current = null;
        setPanning(false);
        try {
            if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
        } catch { /* 同上 */ }
    };

    return (
        <div ref={wrapRef} style={{ position: 'relative', width: '100%', height: drawingH, background: tileLayer ? '#E8EDF2' : '#FCFDFE', overflow: 'hidden' }}>
            <div ref={frameRef} style={{ position: 'absolute', left: mapLeft, top: 0, width: drawingW, height: drawingH }}>
            <svg
                viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
                width="100%"
                height="100%"
                preserveAspectRatio="xMidYMid meet"
                style={{ display: 'block', cursor: view.k > 1 ? (panning ? 'grabbing' : 'grab') : 'default', touchAction: 'none' }}
                onMouseLeave={() => setHover(null)}
                onPointerDown={handlePointerDown}
                onPointerMove={handlePointerMove}
                onPointerUp={handlePointerUp}
                onPointerCancel={handlePointerUp}
            >
                {/* 画布裁剪：瓦片层与事件散点共用，任何视图都不会溢出画布 */}
                <defs>
                    <clipPath id={clipId}><rect x={0} y={0} width={WIDTH} height={HEIGHT} /></clipPath>
                </defs>
                {/* 底图、轮廓与散点共用同一缩放/平移变换，保证任何倍率下都精确对齐 */}
                <g transform={`translate(${view.tx} ${view.ty}) scale(${view.k})`}>
                {/* 瓦片层：背景之上、省界之下，失败瓦片逐个隐藏 */}
                {tileSpec && tileSpec.tiles.length > 0 && (
                    <g clipPath={`url(#${clipId})`}>
                        <g transform={`translate(${tileSpec.tx} ${tileSpec.ty}) scale(${tileSpec.s})`}>
                            {tileSpec.tiles
                                .filter((tile) => !failedTiles.has(tile.key))
                                .map((tile) => (
                                    <image
                                        key={tile.key}
                                        href={tile.href}
                                        x={tile.x}
                                        y={tile.y}
                                        width={TILE_SIZE}
                                        height={TILE_SIZE}
                                        onError={() => hideTile(tile.key)}
                                    />
                                ))}
                        </g>
                    </g>
                )}

                {/* 经纬网：中国视图为 10° 参考线，全球视图为每 30° 的淡网格与刻度 */}
                {isGlobal ? (
                    <g className="geo-map-graticule">
                        {GRATICULE_LNGS.map((lng) => {
                            const [x1, y1] = projectGlobal(lng, GLOBAL_BOUNDS.minLat);
                            const [x2, y2] = projectGlobal(lng, GLOBAL_BOUNDS.maxLat);
                            return (
                                <g key={`global-lng-${lng}`}>
                                    <line x1={x1} y1={y1} x2={x2} y2={y2} stroke={tileStrokes ? 'rgba(255,255,255,0.30)' : '#E8EDF2'} strokeWidth={0.8 * strokeScale} strokeDasharray="4 6" />
                                    {lng > GLOBAL_BOUNDS.minLng && lng < GLOBAL_BOUNDS.maxLng && (
                                        <text x={x1} y={HEIGHT - 6} textAnchor="middle" fontSize={9} fill={tileStrokes ? 'rgba(255,255,255,0.85)' : '#9CA3AF'}>{degreeLabel(lng, 'lng')}</text>
                                    )}
                                </g>
                            );
                        })}
                        {GRATICULE_LATS.map((lat) => {
                            const [x1, y1] = projectGlobal(GLOBAL_BOUNDS.minLng, lat);
                            const [x2, y2] = projectGlobal(GLOBAL_BOUNDS.maxLng, lat);
                            return (
                                <g key={`global-lat-${lat}`}>
                                    <line x1={x1} y1={y1} x2={x2} y2={y2} stroke={tileStrokes ? 'rgba(255,255,255,0.30)' : '#E8EDF2'} strokeWidth={0.8 * strokeScale} strokeDasharray="4 6" />
                                    <text x={6} y={y1 - 4} fontSize={9} fill={tileStrokes ? 'rgba(255,255,255,0.85)' : '#9CA3AF'}>{degreeLabel(lat, 'lat')}</text>
                                </g>
                            );
                        })}
                    </g>
                ) : (
                    <>
                        {[80, 90, 100, 110, 120, 130].map((lng) => {
                            const [x1, y1] = project(lng, MAIN_BOUNDS.minLat);
                            const [x2, y2] = project(lng, MAIN_BOUNDS.maxLat);
                            return <line key={`lng-${lng}`} x1={x1} y1={y1} x2={x2} y2={y2} stroke={tileStrokes ? 'rgba(255,255,255,0.24)' : '#F3F4F6'} strokeWidth={0.8 * strokeScale} strokeDasharray="4 6" />;
                        })}
                        {[20, 30, 40, 50].map((lat) => {
                            const [x1, y1] = project(MAIN_BOUNDS.minLng, lat);
                            const [x2, y2] = project(MAIN_BOUNDS.maxLng, lat);
                            return <line key={`lat-${lat}`} x1={x1} y1={y1} x2={x2} y2={y2} stroke={tileStrokes ? 'rgba(255,255,255,0.24)' : '#F3F4F6'} strokeWidth={0.8 * strokeScale} strokeDasharray="4 6" />;
                        })}
                    </>
                )}

                {/* 全球视图的真实陆地轮廓：位于经纬网之上、中国省界之下 */}
                {isGlobal && (
                    <path
                        d={worldLandPath}
                        fill={tileStrokes ? 'none' : '#EDF1F5'}
                        stroke={tileStrokes ? 'rgba(255,255,255,0.45)' : '#CBD5E1'}
                        strokeWidth={0.8 * strokeScale}
                        fillRule="evenodd"
                        pointerEvents="none"
                        clipPath={`url(#${clipId})`}
                    />
                )}

                {/* 省级行政区轮廓：按当前视图的 projector 投影 */}
                {currentProvincePaths.map((province) => (
                    <path
                        key={province.name}
                        d={province.d}
                        fill={tileStrokes
                            ? (highlighted.has(province.name) ? 'rgba(255,255,255,0.20)' : 'rgba(255,255,255,0.03)')
                            : (highlighted.has(province.name) ? '#CBD5E1' : (isGlobal ? '#DDE6EF' : '#F3F4F6'))}
                        stroke={tileStrokes ? 'rgba(255,255,255,0.80)' : (isGlobal ? '#94A3B8' : '#CBD5E1')}
                        strokeWidth={(tileStrokes ? 0.9 : 0.8) * strokeScale}
                    >
                        <title>{province.name}</title>
                    </path>
                ))}

                {/* 南海诸岛缩略图：仅中国视图显示 */}
                {!isGlobal && (
                    <g>
                        <rect x={INSET_BOX.x} y={INSET_BOX.y} width={INSET_BOX.w} height={INSET_BOX.h} fill="#FFFFFF" stroke="#E5E7EB" strokeWidth={1} />
                        {southSeaPath && <path d={southSeaPath} fill="#F3F4F6" stroke="#CBD5E1" strokeWidth={0.6} />}
                        <text x={INSET_BOX.x + INSET_BOX.w / 2} y={INSET_BOX.y + INSET_BOX.h - 8} textAnchor="middle" fontSize={10} fill={tileStrokes ? 'rgba(255,255,255,0.85)' : '#9CA3AF'}>南海诸岛</text>
                    </g>
                )}

                {/* 事件散点：颜色代表风险等级，半径代表热度，统一裁剪到画布 */}
                <g clipPath={`url(#${clipId})`}>
                    {drawn.map(({ point, x, y, r, color }) => {
                        const isActive = String(point.id) === String(activeId);
                        return (
                            <g key={point.id}>
                                {isActive && <circle cx={x} cy={y} r={(r + 7) * strokeScale} fill="none" stroke={color} strokeWidth={1.5 * strokeScale} opacity={0.7} />}
                                <circle
                                    cx={x}
                                    cy={y}
                                    r={r * strokeScale}
                                    fill={color}
                                    fillOpacity={0.78}
                                    stroke="#FFFFFF"
                                    strokeWidth={(isActive ? 2 : 1.2) * strokeScale}
                                    style={{ cursor: onSelect ? 'pointer' : 'default' }}
                                    onMouseMove={(e) => { if (!dragRef.current) showHover(point, e.clientX, e.clientY); }}
                                    onMouseLeave={() => setHover(null)}
                                    onClick={() => { if (!draggedRef.current) onSelect?.(point); }}
                                >
                                    <title>{point.title}</title>
                                </circle>
                            </g>
                        );
                    })}
                </g>
                </g>
            </svg>

            {/* 视图 / 图层切换：右上角成组排布，图例固定在左下角，互不遮挡 */}
            <div className="geo-map-layer-control">
                {showScopeSwitch && (
                    <div className="geo-map-scope-switch" data-scope={viewScope} role="group" aria-label="地图视图">
                        <span className="geo-map-layer-caption">视图</span>
                        {SCOPE_OPTIONS.map((option) => (
                            <button
                                key={option.value}
                                type="button"
                                className={`geo-map-scope-btn${viewScope === option.value ? ' is-active' : ''}`}
                                aria-pressed={viewScope === option.value}
                                onClick={() => setViewScope(option.value)}
                            >
                                {option.label}
                            </button>
                        ))}
                    </div>
                )}
                <div className="geo-map-layer-switch" data-layer={layer} role="group" aria-label="地图图层">
                    <span className="geo-map-layer-caption">图层</span>
                    {LAYER_OPTIONS.map((option) => (
                        <button
                            key={option.value}
                            type="button"
                            className={`geo-map-layer-btn${layer === option.value ? ' is-active' : ''}`}
                            aria-pressed={layer === option.value}
                            onClick={() => setLayer(option.value)}
                        >
                            {option.label}
                        </button>
                    ))}
                </div>
                {tileLayer && failedTiles.size > 0 && (
                    <div className="geo-map-layer-status">
                        {tileFallback ? '影像瓦片不可用 · 已回退行政轮廓' : '部分瓦片不可用 · 已保留行政轮廓'}
                    </div>
                )}
                {view.k > 1 && <div className="geo-map-layer-status">Ctrl/⌘ + 滚轮缩放 · 拖动平移</div>}
            </div>

            {/* 缩放控件：右侧居中，避开右上角图层控件与右下角南海缩略图 */}
            <div className="geo-map-zoom-control" role="group" aria-label="地图缩放">
                <button type="button" aria-label="放大" title="放大（也可 Ctrl/⌘ + 滚轮）"
                    disabled={view.k >= MAX_ZOOM}
                    onClick={() => zoomBy(1.4, WIDTH / 2, HEIGHT / 2)}>+</button>
                <button type="button" aria-label="缩小" title="缩小（也可 Ctrl/⌘ + 滚轮）"
                    disabled={view.k <= MIN_ZOOM}
                    onClick={() => zoomBy(1 / 1.4, WIDTH / 2, HEIGHT / 2)}>−</button>
                <button type="button" className="geo-map-zoom-reset" title="重置视图"
                    disabled={view.k === 1}
                    onClick={() => setView({ k: 1, tx: 0, ty: 0 })}>重置</button>
                <div className="geo-map-zoom-level">{view.k.toFixed(1)}×</div>
            </div>

            {/* 悬浮信息卡 */}
            {hover && (
                <div style={{
                    position: 'absolute', left: tooltipLeft, top: tooltipTop,
                    width: 222, padding: '10px 12px', background: '#FFFFFF',
                    border: '1px solid #E5E7EB', borderRadius: 4, boxShadow: '0 4px 6px -1px rgba(0,0,0,0.08)',
                    pointerEvents: 'none', zIndex: 2,
                }}>
                    <div style={{ fontSize: 13, fontWeight: 600, color: '#111827', marginBottom: 4 }}>{hover.point.title}</div>
                    <div style={{ fontSize: 11, color: '#6B7280', marginBottom: 8 }}>{hover.point.location || '位置未标注'}</div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: '#6B7280' }}>
                        <span style={{ color: RISK_COLORS[hover.point.risk_level] ?? '#6B7280', fontWeight: 600 }}>
                            {RISK_LABELS[hover.point.risk_level] ?? hover.point.risk_level}
                        </span>
                        <span>热度 {Number(hover.point.heat_score ?? 0).toFixed(1)}</span>
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: '#9CA3AF', marginTop: 4 }}>
                        <span>关联文章 {hover.point.article_count ?? 0}</span>
                        <span>可信度 {Number(hover.point.credibility_score ?? 0).toFixed(1)}</span>
                    </div>
                </div>
            )}

            {/* 图例 */}
            {showLegend && (
                <div className="geo-map-legend" style={{ position: 'absolute', left: 12, top: 12 }}>
                    <div style={{ fontWeight: 700, color: '#111827', marginBottom: 6 }}>风险等级 / 热度</div>
                    {Object.entries(RISK_LABELS).map(([level, label]) => (
                        <div key={level} style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 3 }}>
                            <span style={{ width: 8, height: 8, borderRadius: '50%', background: RISK_COLORS[level] }} />
                            {label}
                        </div>
                    ))}
                    <div style={{ color: '#9CA3AF', marginTop: 4 }}>圆点越大，传播热度越高</div>
                </div>
            )}

            {/* 空态：不留白，保留底图并明确提示 */}
            {drawn.length === 0 && (
                <div style={{
                    position: 'absolute', left: '50%', top: '50%', transform: 'translate(-50%, -50%)',
                    display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8,
                    padding: '16px 24px', background: 'rgba(255,255,255,0.94)',
                    border: '1px solid #E5E7EB', borderRadius: 4, pointerEvents: 'none',
                }}>
                    <MapPin size={22} strokeWidth={1.5} color="#9CA3AF" />
                    <div style={{ fontSize: 14, fontWeight: 600, color: '#6B7280' }}>暂无地理标注事件</div>
                    <div style={{ fontSize: 12, color: '#9CA3AF' }}>事件完成地理标注后将在此展示分布</div>
                </div>
            )}
            </div>
        </div>
    );
}

export default GeoMap;
