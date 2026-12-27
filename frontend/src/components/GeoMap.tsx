import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { MapPin } from 'lucide-react';
import chinaGeoText from '../assets/china.geo.json?raw';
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
}

// ── 可切换的底图图层 ─────────────────────────────────────────────
export type MapLayer = 'outline' | 'satellite' | 'terrain';

interface GeoMapProps {
    points: GeoPoint[];
    height?: number;
    onSelect?: (p: GeoPoint) => void;
    showLegend?: boolean;
    activeId?: number | string | null;
    layer?: MapLayer;
}

const LAYER_OPTIONS: { value: MapLayer; label: string }[] = [
    { value: 'outline', label: '行政轮廓' },
    { value: 'satellite', label: '卫星影像' },
    { value: 'terrain', label: '地形晕渲' },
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
const projectMain = createProjector(MAIN_BOUNDS, { x: 0, y: 0, w: WIDTH, h: HEIGHT });
const projectInset = createProjector(INSET_BOUNDS, INSET_BOX);

// ── 真实瓦片底图：Web Mercator 世界像素与 projectMain 精确对齐 ──────
// ArcGIS 公开服务无需 API key，z=4 即可覆盖 MAIN_BOUNDS 且瓦片数量最少
const TILE_Z = 4;
const TILE_SIZE = 256;
const TILE_WORLD = TILE_SIZE * 2 ** TILE_Z;
type TileLayer = Exclude<MapLayer, 'outline'>;

const TILE_SERVICES: Record<TileLayer, string> = {
    satellite: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile',
    terrain: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Shaded_Relief/MapServer/tile',
};

// 世界像素 (X,Y) → SVG (tx + X*s, ty + Y*s)，s = 2π·scale/W
const TILE_S = 2 * Math.PI * projectMain.scale / TILE_WORLD;
const TILE_TX = projectMain.offX - ((MAIN_BOUNDS.minLng + 180) / 360 * TILE_WORLD) * TILE_S;
const TILE_TY = projectMain.offY + (mercatorY(MAIN_BOUNDS.maxLat) - Math.PI / 2) * projectMain.scale;

interface MapTile { key: string; href: string; x: number; y: number }

function buildTiles(service: string): MapTile[] {
    const maxIndex = 2 ** TILE_Z - 1;
    const worldX = (svgX: number) => (svgX - TILE_TX) / TILE_S;
    const worldY = (svgY: number) => (svgY - TILE_TY) / TILE_S;
    const fromX = Math.max(0, Math.floor(worldX(0) / TILE_SIZE));
    const toX = Math.min(maxIndex, Math.floor(worldX(WIDTH) / TILE_SIZE));
    const fromY = Math.max(0, Math.floor(worldY(0) / TILE_SIZE));
    const toY = Math.min(maxIndex, Math.floor(worldY(HEIGHT) / TILE_SIZE));
    const tiles: MapTile[] = [];
    for (let y = fromY; y <= toY; y++) {
        for (let x = fromX; x <= toX; x++) {
            tiles.push({ key: `${x}/${y}`, href: `${service}/${TILE_Z}/${y}/${x}`, x, y });
        }
    }
    return tiles;
}

const TILES: Record<TileLayer, MapTile[]> = {
    satellite: buildTiles(TILE_SERVICES.satellite),
    terrain: buildTiles(TILE_SERVICES.terrain),
};
const provincePaths = geo.features
    .filter((feature) => !!feature.properties.name)
    .map((feature) => ({ name: feature.properties.name, d: buildPath(ringsOf(feature), projectMain) }));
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

export function GeoMap({ points, height = 420, onSelect, showLegend = true, activeId = null, layer: layerProp = 'outline' }: GeoMapProps) {
    const wrapRef = useRef<HTMLDivElement>(null);
    const [hover, setHover] = useState<HoverState | null>(null);
    const [wrapWidth, setWrapWidth] = useState(WIDTH);
    const [layer, setLayer] = useState<MapLayer>(layerProp);
    const [failedTiles, setFailedTiles] = useState<Set<string>>(() => new Set());
    const clipId = `geo-main-clip-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`;

    // 外部 prop 作为初始/同步值，控件本身始终可独立切换
    useEffect(() => setLayer(layerProp), [layerProp]);
    // 切换图层时清空失败记录，让新图层的瓦片重新尝试一次（不循环重试）
    useEffect(() => setFailedTiles(new Set()), [layer]);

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
        .filter((point) => Number.isFinite(point.lat) && Number.isFinite(point.lng)
            && point.lng >= 70 && point.lng <= 140 && point.lat >= 3 && point.lat <= 56)
        .map((point, index) => {
            // 同一地点多个事件做极小偏移，避免圆点完全重叠
            const [px, py] = projectMain(point.lng, point.lat);
            const heat = Math.max(0, Number(point.heat_score) || 0);
            return {
                point,
                x: px + ((index % 7) - 3) * 2,
                y: py + ((Math.floor(index / 7) % 5) - 2) * 2,
                r: 3.6 + Math.min(Math.sqrt(heat), 10) * 1.05,
                color: RISK_COLORS[point.risk_level] ?? '#6B7280',
            };
        }), [points]);

    const showHover = (point: GeoPoint, clientX: number, clientY: number) => {
        const rect = wrapRef.current?.getBoundingClientRect();
        if (!rect) return;
        setHover({ point, x: clientX - rect.left, y: clientY - rect.top });
    };

    // SVG 采用等比居中缩放，图例跟随地图实际左边缘，避免宽卡片下离地图太远
    const drawingScale = Math.min(wrapWidth / WIDTH, height / HEIGHT);
    const mapLeft = (wrapWidth - WIDTH * drawingScale) / 2;
    const tooltipLeft = hover ? Math.min(Math.max(hover.x + 14, 8), Math.max(8, wrapWidth - 236)) : 0;

    const tileLayer: TileLayer | null = layer === 'outline' ? null : layer;
    // 瓦片全部不可用时回退到轮廓配色，保证省界在任何网络条件下都清晰可见
    const tileFallback = tileLayer !== null && failedTiles.size >= TILES[tileLayer].length;
    const tileStrokes = tileLayer !== null && !tileFallback;
    const hideTile = (key: string) => setFailedTiles((prev) => {
        if (prev.has(key)) return prev;
        const next = new Set(prev);
        next.add(key);
        return next;
    });

    return (
        <div ref={wrapRef} style={{ position: 'relative', width: '100%', height, background: tileLayer ? '#E8EDF2' : '#FCFDFE', overflow: 'hidden' }}>
            <svg
                viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
                width="100%"
                height="100%"
                preserveAspectRatio="xMidYMid meet"
                style={{ display: 'block' }}
                onMouseLeave={() => setHover(null)}
            >
                {/* 瓦片层：背景之上、省界之下，按主图区域裁剪，失败瓦片逐个隐藏 */}
                {tileLayer && (
                    <defs>
                        <clipPath id={clipId}><rect x={0} y={0} width={WIDTH} height={HEIGHT} /></clipPath>
                    </defs>
                )}
                {tileLayer && (
                    <g clipPath={`url(#${clipId})`}>
                        <g transform={`translate(${TILE_TX} ${TILE_TY}) scale(${TILE_S})`}>
                            {TILES[tileLayer]
                                .filter((tile) => !failedTiles.has(tile.key))
                                .map((tile) => (
                                    <image
                                        key={tile.key}
                                        href={tile.href}
                                        x={tile.x * TILE_SIZE}
                                        y={tile.y * TILE_SIZE}
                                        width={TILE_SIZE}
                                        height={TILE_SIZE}
                                        onError={() => hideTile(tile.key)}
                                    />
                                ))}
                        </g>
                    </g>
                )}

                {/* 经纬网：轻量参考线，营造指挥沙盘底图观感 */}
                {[80, 90, 100, 110, 120, 130].map((lng) => {
                    const [x1, y1] = projectMain(lng, MAIN_BOUNDS.minLat);
                    const [x2, y2] = projectMain(lng, MAIN_BOUNDS.maxLat);
                    return <line key={`lng-${lng}`} x1={x1} y1={y1} x2={x2} y2={y2} stroke="#F3F4F6" strokeWidth={0.8} strokeDasharray="4 6" />;
                })}
                {[20, 30, 40, 50].map((lat) => {
                    const [x1, y1] = projectMain(MAIN_BOUNDS.minLng, lat);
                    const [x2, y2] = projectMain(MAIN_BOUNDS.maxLng, lat);
                    return <line key={`lat-${lat}`} x1={x1} y1={y1} x2={x2} y2={y2} stroke="#F3F4F6" strokeWidth={0.8} strokeDasharray="4 6" />;
                })}

                {/* 省级行政区轮廓 */}
                {provincePaths.map((province) => (
                    <path
                        key={province.name}
                        d={province.d}
                        fill={tileStrokes
                            ? (highlighted.has(province.name) ? 'rgba(255,255,255,0.20)' : 'rgba(255,255,255,0.03)')
                            : (highlighted.has(province.name) ? '#E2E8F0' : '#F3F4F6')}
                        stroke={tileStrokes ? 'rgba(255,255,255,0.80)' : '#CBD5E1'}
                        strokeWidth={tileStrokes ? 0.9 : 0.8}
                    >
                        <title>{province.name}</title>
                    </path>
                ))}

                {/* 南海诸岛缩略图 */}
                <g>
                    <rect x={INSET_BOX.x} y={INSET_BOX.y} width={INSET_BOX.w} height={INSET_BOX.h} fill="#FFFFFF" stroke="#E5E7EB" strokeWidth={1} />
                    {southSeaPath && <path d={southSeaPath} fill="#F3F4F6" stroke="#CBD5E1" strokeWidth={0.6} />}
                    <text x={INSET_BOX.x + INSET_BOX.w / 2} y={INSET_BOX.y + INSET_BOX.h - 8} textAnchor="middle" fontSize={10} fill="#9CA3AF">南海诸岛</text>
                </g>

                {/* 事件散点：颜色代表风险等级，半径代表热度 */}
                {drawn.map(({ point, x, y, r, color }) => {
                    const isActive = String(point.id) === String(activeId);
                    return (
                        <g key={point.id}>
                            {isActive && <circle cx={x} cy={y} r={r + 7} fill="none" stroke={color} strokeWidth={1.5} opacity={0.7} />}
                            <circle
                                cx={x}
                                cy={y}
                                r={r}
                                fill={color}
                                fillOpacity={0.78}
                                stroke="#FFFFFF"
                                strokeWidth={isActive ? 2 : 1.2}
                                style={{ cursor: onSelect ? 'pointer' : 'default' }}
                                onMouseMove={(e) => showHover(point, e.clientX, e.clientY)}
                                onMouseLeave={() => setHover(null)}
                                onClick={() => onSelect?.(point)}
                            >
                                <title>{point.title}</title>
                            </circle>
                        </g>
                    );
                })}
            </svg>

            {/* 图层切换：右上角，避开左上角图例与主要事件落点 */}
            <div className="geo-map-layer-control">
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
            </div>

            {/* 悬浮信息卡 */}
            {hover && (
                <div style={{
                    position: 'absolute', left: tooltipLeft, top: Math.max(8, hover.y - 96),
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
                <div style={{
                    position: 'absolute', left: Math.max(12, mapLeft + 12), top: 12, padding: '10px 12px',
                    background: 'rgba(255,255,255,0.92)', border: '1px solid #E5E7EB', borderRadius: 4,
                    fontSize: 11, color: '#6B7280', pointerEvents: 'none',
                }}>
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
    );
}

export default GeoMap;
