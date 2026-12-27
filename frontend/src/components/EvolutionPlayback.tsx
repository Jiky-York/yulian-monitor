import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import type { ChangeEvent, CSSProperties } from 'react';
import { FastForward, MapPin, Pause, Play, Radar, Route, Tag } from 'lucide-react';
import apiClient from '../api/client';
import { RISK_COLORS } from './GeoMap';
import './EvolutionPlayback.css';

// ── GET /api/analysis/diffusion 后端契约（只使用接口返回的真实落点） ────
interface DiffusionOrigin {
    lng: number | null;
    lat: number | null;
    province: string;
}
interface DiffusionEvent {
    id: number;
    title: string;
    category: string;
    heat_score: number;
    origin: DiffusionOrigin;
    time: string;
}
interface DiffusionEventOption {
    id: number;
    title: string;
    category: string;
    heat_score: number;
    province: string;
}
interface DiffusionPointRaw {
    id: number | string;
    title: string;
    lat: number | null;
    lng: number | null;
    province: string;
    heat_score: number;
    time: string;
    distance_km: number;
}
interface DiffusionPoint extends DiffusionPointRaw {
    lat: number;
    lng: number;
}
interface DiffusionStepRaw {
    index: number;
    start: string;
    end: string;
    label: string;
    count: number;
    points: DiffusionPointRaw[];
    max_distance_km: number;
    keywords: string[];
}
interface DiffusionStep extends DiffusionStepRaw {
    points: DiffusionPoint[];
}
interface DiffusionDataRaw {
    event: DiffusionEvent | null;
    steps: DiffusionStepRaw[];
    events: DiffusionEventOption[];
    total_points: number;
    total_provinces: number;
    range: { start: string; end: string };
}
interface DiffusionSnapshot extends DiffusionDataRaw {
    steps: DiffusionStep[];
}
interface DiffusionResponse {
    success: boolean;
    data?: DiffusionDataRaw;
}

// ── 画布与动画常量 ─────────────────────────────────────────────────
const CANVAS_W = 1000;
const CANVAS_H = 500; // 等距圆柱投影：lng -180..180 → x，lat 90..-90 → y
const STEPS_PARAM = 12;
const FRAME_MS = 2200; // 1x 下每步停留时长
const MAX_RING_R = 430; // 全局最远距离对应的扩散环半径（SVG 单位）
const OVERSEAS = '境外落点';
const SPEEDS = [1, 2, 4] as const;
type Speed = typeof SPEEDS[number];
const LON_TICKS = [-120, -60, 0, 60, 120];
const LAT_TICKS = [-60, -30, 0, 30, 60];
const EMPTY_STEPS: DiffusionStep[] = [];

const BLUE_DEEP = '#1D4ED8';
const BLUE = '#3B82F6';
const BLUE_SOFT = '#BFDBFE';
const BLUE_LINK = '#93C5FD';
const GRAY_LINK = '#CBD5E1';
const CHINA_SHADES = [BLUE_SOFT, BLUE, BLUE_DEEP];
const OVERSEAS_SHADES = ['#CBD5E1', '#94A3B8', '#64748B'];

// 沿用 RISK_COLORS 的低饱和处理，作为高热度落点的点缀色
function mutedColor(hex: string, weight = 0.44): string {
    const target = [148, 163, 184];
    const src = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
    const mixed = src.map((v, i) => Math.round(v * (1 - weight) + target[i] * weight));
    return `rgb(${mixed.join(',')})`;
}
const HEAT_ACCENT = mutedColor(RISK_COLORS.critical, 0.42);

function clamp01(value: number): number {
    return Math.min(1, Math.max(0, value));
}
function finite(value: number | null | undefined, fallback = 0): number {
    return typeof value === 'number' && Number.isFinite(value) ? value : fallback;
}
function text(value: string | null | undefined, fallback = ''): string {
    return typeof value === 'string' ? value : fallback;
}
function project(lng: number, lat: number): [number, number] {
    return [((lng + 180) / 360) * CANVAS_W, ((90 - lat) / 180) * CANVAS_H];
}
function hasCoords(point: DiffusionPointRaw): point is DiffusionPointRaw & { lat: number; lng: number } {
    return typeof point.lat === 'number' && Number.isFinite(point.lat)
        && typeof point.lng === 'number' && Number.isFinite(point.lng)
        && point.lng >= -180 && point.lng <= 180 && point.lat >= -90 && point.lat <= 90;
}
function isChinaProvince(province: string): boolean {
    return province !== '' && province !== OVERSEAS;
}
function formatNumber(value: number): string {
    return Math.round(value).toLocaleString('zh-CN');
}

// 只做字段防御性收敛，不编造坐标、时间、省份或关键词
function normalizeSnapshot(raw: DiffusionDataRaw | undefined): DiffusionSnapshot {
    const steps: DiffusionStep[] = (Array.isArray(raw?.steps) ? raw.steps : []).map((step, idx): DiffusionStep => ({
        index: finite(step.index, idx),
        start: text(step.start),
        end: text(step.end),
        label: text(step.label),
        count: Math.max(0, finite(step.count)),
        points: (Array.isArray(step.points) ? step.points : []).filter(hasCoords).map((point) => ({
            id: point.id,
            title: text(point.title),
            lat: point.lat,
            lng: point.lng,
            province: text(point.province),
            heat_score: Math.max(0, finite(point.heat_score)),
            time: text(point.time),
            distance_km: Math.max(0, finite(point.distance_km)),
        })),
        max_distance_km: Math.max(0, finite(step.max_distance_km)),
        keywords: (Array.isArray(step.keywords) ? step.keywords : []).filter(
            (word): word is string => typeof word === 'string' && word.length > 0,
        ),
    }));
    const events: DiffusionEventOption[] = (Array.isArray(raw?.events) ? raw.events : []).map((event) => ({
        id: finite(event.id),
        title: text(event.title),
        category: text(event.category),
        heat_score: Math.max(0, finite(event.heat_score)),
        province: text(event.province),
    }));
    return {
        event: raw?.event ?? null,
        steps,
        events,
        total_points: Math.max(0, finite(raw?.total_points)),
        total_provinces: Math.max(0, finite(raw?.total_provinces)),
        range: { start: text(raw?.range?.start), end: text(raw?.range?.end) },
    };
}

// ── 由真实落点构造单步的扩散轨迹 ────────────────────────────────────
interface Origin2D { x: number; y: number; lng: number; lat: number }
interface PlotLink {
    key: string;
    x1: number; y1: number; x2: number; y2: number;
    length: number; delay: number; spread: number;
    color: string; width: number;
}
interface PlotDot {
    key: string;
    x: number; y: number; radius: number;
    fill: string; stroke: string; delay: number;
}
interface StepLayer { links: PlotLink[]; dots: PlotDot[]; ringRadius: number }
const EMPTY_LAYER: StepLayer = { links: [], dots: [], ringRadius: 0 };

function buildStepLayer(
    step: DiffusionStep | null,
    origin: Origin2D | null,
    globalMaxDistance: number,
    globalMaxHeat: number,
): StepLayer {
    if (!step) return EMPTY_LAYER;
    const maxDistance = step.max_distance_km;
    const ringRadius = maxDistance > 0 && globalMaxDistance > 0
        ? (maxDistance / globalMaxDistance) * MAX_RING_R
        : 0;
    const links: PlotLink[] = [];
    const dots: PlotDot[] = [];
    step.points.forEach((point, idx) => {
        const [x, y] = project(point.lng, point.lat);
        const heatRatio = globalMaxHeat > 0 ? clamp01(point.heat_score / globalMaxHeat) : 0;
        const tier = heatRatio > 0.66 ? 2 : heatRatio > 0.28 ? 1 : 0;
        const china = isChinaProvince(point.province);
        const key = `${step.index}-${point.id}-${idx}`;
        // 距离越远的落点出现得越晚，形成由当地向外逐步扩展的时序
        const delay = maxDistance > 0 ? clamp01(point.distance_km / maxDistance) * 0.88 : 0;
        const remaining = 1 - delay;
        let dotDelay = delay + remaining * 0.55;
        if (origin) {
            const dx = x - origin.x;
            const wrapped = Math.abs(dx) > CANVAS_W / 2;
            const length = Math.hypot(dx, y - origin.y);
            if (length > 0.8 && !wrapped) {
                links.push({
                    key: `${key}-l`, x1: origin.x, y1: origin.y, x2: x, y2: y,
                    length, delay, spread: Math.max(0.04, remaining),
                    color: china ? BLUE_LINK : GRAY_LINK, width: china ? 1.15 : 0.85,
                });
            } else if (wrapped) {
                // 等距圆柱投影下跨 180° 经线的真实传播方向：出边界 + 对侧入边界
                const mirroredX = dx > 0 ? x - CANVAS_W : x + CANVAS_W;
                const edgeX = dx > 0 ? 0 : CANVAS_W;
                const ratio = (edgeX - origin.x) / (mirroredX - origin.x);
                const edgeY = origin.y + (y - origin.y) * ratio;
                const oppositeX = dx > 0 ? CANVAS_W : 0;
                const lenA = Math.hypot(edgeX - origin.x, edgeY - origin.y);
                const lenB = Math.hypot(x - oppositeX, y - edgeY);
                const total = lenA + lenB;
                const shareA = total > 0 ? lenA / total : 0.5;
                const shareB = 1 - shareA;
                links.push({
                    key: `${key}-la`, x1: origin.x, y1: origin.y, x2: edgeX, y2: edgeY,
                    length: lenA, delay, spread: Math.max(0.03, remaining * shareA),
                    color: china ? BLUE_LINK : GRAY_LINK, width: china ? 1.15 : 0.85,
                });
                links.push({
                    key: `${key}-lb`, x1: oppositeX, y1: edgeY, x2: x, y2: y,
                    length: lenB, delay: delay + remaining * shareA,
                    spread: Math.max(0.03, remaining * shareB),
                    color: china ? BLUE_LINK : GRAY_LINK, width: china ? 1.15 : 0.85,
                });
                dotDelay = delay + remaining * (shareA + shareB * 0.6);
            }
        }
        dots.push({
            key: `${key}-d`, x, y,
            radius: 2.6 + tier * 1.6,
            fill: (china ? CHINA_SHADES : OVERSEAS_SHADES)[tier],
            stroke: tier === 2 ? HEAT_ACCENT : 'none',
            delay: clamp01(dotDelay),
        });
    });
    return { links, dots, ringRadius };
}

function toOrigin(event: DiffusionEvent | null): Origin2D | null {
    const raw = event?.origin;
    if (!raw || typeof raw.lng !== 'number' || typeof raw.lat !== 'number'
        || !Number.isFinite(raw.lng) || !Number.isFinite(raw.lat)
        || raw.lng < -180 || raw.lng > 180 || raw.lat < -90 || raw.lat > 90) return null;
    const [x, y] = project(raw.lng, raw.lat);
    return { x, y, lng: raw.lng, lat: raw.lat };
}

interface AnimatedLink { el: SVGLineElement; length: number; delay: number; spread: number }
interface AnimatedDot { el: SVGCircleElement; radius: number; delay: number }

export function EvolutionPlayback() {
    const [snapshot, setSnapshot] = useState<DiffusionSnapshot | null>(null);
    const [eventId, setEventId] = useState<number | null>(null);
    const [frame, setFrame] = useState(0);
    const [playing, setPlaying] = useState(true);
    const [speed, setSpeed] = useState<Speed>(1);
    const [loading, setLoading] = useState(true);
    const [failure, setFailure] = useState('');

    const rawId = useId();
    const uid = useMemo(() => `ep-${rawId.replace(/[^a-zA-Z0-9_-]/g, '')}`, [rawId]);

    const frameRef = useRef(0);
    const progressRef = useRef(0); // 当前步内插值进度 0..1
    const playingRef = useRef(playing);
    const speedRef = useRef<Speed>(speed);
    const countRef = useRef(0);
    const requestIdRef = useRef(0);
    const confirmedEventRef = useRef<number | null>(null);
    const lastAppliedRef = useRef(-1);
    const ringTargetRef = useRef(0);
    const reducedRef = useRef(false);
    const nodesRef = useRef<{ links: AnimatedLink[]; dots: AnimatedDot[] }>({ links: [], dots: [] });

    const currentLayerRef = useRef<SVGGElement>(null);
    const previousLayerRef = useRef<SVGGElement>(null);
    const outerRingRef = useRef<SVGCircleElement>(null);
    const innerRingRef = useRef<SVGCircleElement>(null);

    const steps = snapshot?.steps ?? EMPTY_STEPS;
    const events = snapshot?.events ?? [];
    const event = snapshot?.event ?? null;
    const hasData = steps.length > 0;
    const running = hasData && playing;
    const currentStep = hasData ? steps[Math.min(frame, steps.length - 1)] ?? null : null;
    const previousStep = hasData && frame > 0 ? steps[frame - 1] ?? null : null;
    const origin = useMemo(() => toOrigin(event), [event]);
    const activeEventId = eventId ?? event?.id ?? null;

    const globalMaxDistance = useMemo(
        () => Math.max(1, ...steps.map((step) => step.max_distance_km)),
        [steps],
    );
    const globalMaxHeat = useMemo(
        () => Math.max(1, ...steps.map((step) => Math.max(0, ...step.points.map((p) => p.heat_score)))),
        [steps],
    );
    const layer = useMemo(
        () => buildStepLayer(currentStep, origin, globalMaxDistance, globalMaxHeat),
        [currentStep, origin, globalMaxDistance, globalMaxHeat],
    );
    const previousLayer = useMemo(
        () => buildStepLayer(previousStep, origin, globalMaxDistance, globalMaxHeat),
        [previousStep, origin, globalMaxDistance, globalMaxHeat],
    );
    // 已扩散过的真实落点留痕，让「由当地向外扩展」在跨步时保持连续
    const trail = useMemo(() => {
        const out: { key: string; x: number; y: number; fill: string }[] = [];
        const seen = new Set<string>();
        for (let i = 0; i < Math.min(frame, steps.length); i += 1) {
            for (const point of steps[i].points) {
                const key = `${point.id}-${point.lat}-${point.lng}`;
                if (seen.has(key)) continue;
                seen.add(key);
                const [x, y] = project(point.lng, point.lat);
                out.push({ key, x, y, fill: isChinaProvince(point.province) ? BLUE : '#94A3B8' });
            }
        }
        return out.slice(0, 600);
    }, [steps, frame]);

    const provinceCount = useMemo(
        () => new Set((currentStep?.points ?? []).filter((p) => isChinaProvince(p.province)).map((p) => p.province)).size,
        [currentStep],
    );
    const overseasCount = useMemo(
        () => (currentStep?.points ?? []).filter((p) => !isChinaProvince(p.province)).length,
        [currentStep],
    );

    useEffect(() => { playingRef.current = playing; }, [playing]);
    useEffect(() => { speedRef.current = speed; }, [speed]);
    useEffect(() => { countRef.current = steps.length; }, [steps]);

    const gotoFrame = useCallback((next: number) => {
        frameRef.current = Math.max(0, Math.min(countRef.current - 1, next));
        lastAppliedRef.current = -1; // 强制下一帧把插值属性写到新图层
        setFrame(frameRef.current);
    }, []);

    const fetchDiffusion = useCallback(async () => {
        const seq = ++requestIdRef.current;
        try {
            const res = await apiClient.get<DiffusionResponse>('/api/analysis/diffusion', {
                params: { steps: STEPS_PARAM, ...(eventId !== null ? { event_id: eventId } : {}) },
            });
            if (seq !== requestIdRef.current) return;
            const payload = res.data?.success ? res.data.data : undefined;
            const next = normalizeSnapshot(payload);
            const serverEventId = next.event?.id ?? null;
            const switched = serverEventId !== confirmedEventRef.current;
            confirmedEventRef.current = serverEventId;
            setSnapshot(next);
            if (switched) {
                gotoFrame(0);
                progressRef.current = 0;
            } else {
                // 30 秒刷新沿用当前帧与插值进度，只在步数收缩时归位
                const clamped = Math.min(frameRef.current, Math.max(0, next.steps.length - 1));
                if (clamped !== frameRef.current) gotoFrame(clamped);
            }
            setFailure(next.steps.length ? '' : '该事件暂无真实落点，无法构造扩散序列');
        } catch {
            if (seq !== requestIdRef.current) return;
            setSnapshot(null);
            confirmedEventRef.current = null;
            gotoFrame(0);
            progressRef.current = 0;
            setFailure('扩散推演数据加载失败，请稍后重试');
        } finally {
            if (seq === requestIdRef.current) setLoading(false);
        }
    }, [eventId, gotoFrame]);

    useEffect(() => {
        void fetchDiffusion();
        const timer = setInterval(() => { void fetchDiffusion(); }, 30_000);
        return () => clearInterval(timer);
    }, [fetchDiffusion]);
    useEffect(() => () => { requestIdRef.current += 1; }, []); // 卸载后忽略在途请求

    useEffect(() => {
        const query = window.matchMedia('(prefers-reduced-motion: reduce)');
        reducedRef.current = query.matches;
        const onChange = (e: MediaQueryListEvent) => {
            reducedRef.current = e.matches;
            lastAppliedRef.current = -1;
        };
        query.addEventListener('change', onChange);
        return () => query.removeEventListener('change', onChange);
    }, []);

    // 图层重绘后重新采集 DOM 节点；帧内动画只改属性，不触发 React 渲染
    useEffect(() => {
        const group = currentLayerRef.current;
        const links: AnimatedLink[] = [];
        const dots: AnimatedDot[] = [];
        if (group) {
            group.querySelectorAll<SVGLineElement>('line[data-length]').forEach((el) => {
                links.push({
                    el,
                    length: finite(Number(el.dataset.length)),
                    delay: clamp01(finite(Number(el.dataset.delay))),
                    spread: Math.max(0.03, finite(Number(el.dataset.spread), 0.03)),
                });
            });
            group.querySelectorAll<SVGCircleElement>('circle[data-radius]').forEach((el) => {
                dots.push({
                    el,
                    radius: Math.max(1, finite(Number(el.dataset.radius), 2.6)),
                    delay: clamp01(finite(Number(el.dataset.delay))),
                });
            });
        }
        nodesRef.current = { links, dots };
        ringTargetRef.current = layer.ringRadius;
        lastAppliedRef.current = -1;
    }, [layer]);

    // 单条 rAF 循环：推进时间步 + 相邻步淡入淡出 + 连线生长 + 扩散环半径扩张
    useEffect(() => {
        let raf = 0;
        let lastTs = 0;
        const applyVisual = () => {
            const p = clamp01(progressRef.current);
            if (lastAppliedRef.current === p) return;
            lastAppliedRef.current = p;
            const reduced = reducedRef.current;
            const eased = p * p * (3 - 2 * p);
            const vis = reduced ? 1 : eased;
            currentLayerRef.current?.setAttribute('opacity', (0.12 + 0.88 * vis).toFixed(3));
            previousLayerRef.current?.setAttribute('opacity', (0.42 * (1 - vis)).toFixed(3));
            const target = ringTargetRef.current;
            const outer = outerRingRef.current;
            const inner = innerRingRef.current;
            if (outer) {
                outer.setAttribute('r', (target * vis).toFixed(2));
                outer.setAttribute('opacity', (0.62 * (1 - 0.55 * vis)).toFixed(3));
            }
            if (inner) {
                inner.setAttribute('r', (target * 0.62 * vis).toFixed(2));
                inner.setAttribute('opacity', (0.42 * (1 - 0.4 * vis)).toFixed(3));
            }
            for (const link of nodesRef.current.links) {
                const growth = reduced ? 1 : clamp01((p - link.delay) / link.spread);
                const g = growth * growth * (3 - 2 * growth);
                link.el.setAttribute('stroke-dashoffset', (link.length * (1 - g)).toFixed(2));
                link.el.setAttribute('opacity', (0.08 + 0.72 * g).toFixed(3));
            }
            for (const dot of nodesRef.current.dots) {
                const reveal = reduced ? 1 : clamp01((p - dot.delay) / Math.max(0.06, 1 - dot.delay));
                dot.el.setAttribute('opacity', (0.15 + 0.85 * reveal).toFixed(3));
                dot.el.setAttribute('r', (dot.radius * (0.45 + 0.55 * reveal)).toFixed(2));
            }
        };
        const tick = (ts: number) => {
            const dt = lastTs ? Math.min(ts - lastTs, 80) : 0;
            lastTs = ts;
            if (playingRef.current && countRef.current > 0) {
                progressRef.current += (dt * speedRef.current) / FRAME_MS;
                if (progressRef.current >= 1) {
                    progressRef.current -= Math.floor(progressRef.current);
                    gotoFrame((frameRef.current + 1) % countRef.current);
                }
            }
            applyVisual();
            raf = requestAnimationFrame(tick);
        };
        raf = requestAnimationFrame(tick);
        return () => cancelAnimationFrame(raf);
    }, [gotoFrame]);

    const selectEvent = useCallback((id: number) => {
        if (id === eventId) return;
        requestIdRef.current += 1; // 作废上一事件的在途请求
        confirmedEventRef.current = null;
        setEventId(id);
        setSnapshot(null);
        setLoading(true);
        setPlaying(true);
        gotoFrame(0);
        progressRef.current = 0;
    }, [eventId, gotoFrame]);

    const onScrub = (e: ChangeEvent<HTMLInputElement>) => {
        const next = Number(e.target.value);
        if (!Number.isFinite(next)) return;
        gotoFrame(next);
        progressRef.current = 1; // 暂停时完整呈现所选步的落点与轨迹
        setPlaying(false); // 拖动时暂停，由用户显式恢复播放
    };

    const percent = hasData && steps.length > 1 ? (frame / (steps.length - 1)) * 100 : 0;
    const sliderStyle: CSSProperties = {
        background: `linear-gradient(to right, var(--accent-blue) 0%, var(--accent-blue) ${percent}%, var(--gray-200) ${percent}%, var(--gray-200) 100%)`,
    };
    const originLabel = event?.origin?.province || '未标注';
    const originCoords = origin ? `${origin.lng.toFixed(2)}, ${origin.lat.toFixed(2)}` : '无真实坐标';
    const keywords = currentStep?.keywords ?? [];

    return (
        <section className="panel ep-panel" aria-label="态势动态推演">
            <div className="panel-header ep-header">
                <h3 className="panel-title"><Radar size={16} strokeWidth={2} />态势动态推演</h3>
                <div className="ep-head-right">
                    <span className="ep-scope">事件扩散</span>
                    <span className={`ep-status ${running ? 'is-running' : 'is-paused'}`}>
                        <span className="ep-status-dot" />
                        {running ? '推演中' : '已暂停'}
                    </span>
                    <span className="panel-subtitle ep-subtitle">
                        {steps.length} 时段 · {formatNumber(snapshot?.total_points ?? 0)} 真实落点
                        · {snapshot?.total_provinces ?? 0} 省份 · 每 30 秒刷新
                    </span>
                </div>
            </div>

            <div className="panel-body ep-body">
                <div className="ep-selector">
                    <span className="ep-selector-label"><Tag size={12} strokeWidth={1.8} />推演事件</span>
                    <div className="ep-chips" role="group" aria-label="选择推演事件">
                        {events.length === 0 && <span className="ep-chips-empty">暂无可选事件</span>}
                        {events.map((option) => (
                            <button
                                key={option.id}
                                type="button"
                                className={`ep-chip${activeEventId === option.id ? ' is-active' : ''}`}
                                onClick={() => selectEvent(option.id)}
                                aria-pressed={activeEventId === option.id}
                                title={`${option.title} · ${option.category} · 热度 ${formatNumber(option.heat_score)}`}
                            >
                                <span className="ep-chip-title">{option.title}</span>
                                <span className="ep-chip-heat">{formatNumber(option.heat_score)}</span>
                            </button>
                        ))}
                    </div>
                </div>

                <div className="ep-event">
                    <div className="ep-event-title"><MapPin size={13} strokeWidth={1.9} />{event?.title ?? '未选择事件'}</div>
                    <div className="ep-event-facts">
                        <span>类别 <strong>{event?.category || '--'}</strong></span>
                        <span>起点 <strong>{originLabel}</strong></span>
                        <span>起点坐标 <strong>{originCoords}</strong></span>
                        <span>热度 <strong>{formatNumber(event?.heat_score ?? 0)}</strong></span>
                    </div>
                </div>

                <div className="ep-meta">
                    <div className="ep-period">
                        <span className="ep-period-label">当前时段</span>
                        <strong>{currentStep?.label || '--'}</strong>
                    </div>
                    <div className="ep-stats">
                        <span>本步新增落点 <strong>{formatNumber(currentStep?.count ?? 0)}</strong></span>
                        <span>最远扩散 <strong>{formatNumber(currentStep?.max_distance_km ?? 0)} km</strong></span>
                        <span>覆盖省份 <strong>{provinceCount}</strong></span>
                        <span>境外落点 <strong>{overseasCount}</strong></span>
                        <span className="ep-keywords">
                            类别关键词 {keywords.length
                                ? keywords.map((word) => <em key={word}>{word}</em>)
                                : <strong>--</strong>}
                        </span>
                    </div>
                </div>

                <div className="ep-canvas">
                    <svg viewBox={`0 0 ${CANVAS_W} ${CANVAS_H}`} preserveAspectRatio="xMidYMid meet"
                        role="img" aria-label="事件扩散推演世界等距圆柱投影">
                        <defs>
                            <radialGradient id={`${uid}-halo`}>
                                <stop offset="0%" stopColor={BLUE} stopOpacity="0.3" />
                                <stop offset="100%" stopColor={BLUE} stopOpacity="0" />
                            </radialGradient>
                        </defs>
                        <g className="ep-grid">
                            {LON_TICKS.map((lng) => {
                                const x = ((lng + 180) / 360) * CANVAS_W;
                                return (
                                    <g key={`lon-${lng}`}>
                                        <line x1={x} y1={0} x2={x} y2={CANVAS_H} />
                                        <text x={x + 5} y={CANVAS_H - 9}>{lng}°</text>
                                    </g>
                                );
                            })}
                            {LAT_TICKS.map((lat) => {
                                const y = ((90 - lat) / 180) * CANVAS_H;
                                return (
                                    <g key={`lat-${lat}`}>
                                        <line x1={0} y1={y} x2={CANVAS_W} y2={y} className={lat === 0 ? 'is-equator' : ''} />
                                        <text x={6} y={y - 5}>{lat}°</text>
                                    </g>
                                );
                            })}
                        </g>

                        {hasData && (
                            <>
                                <g className="ep-trail">
                                    {trail.map((dot) => (
                                        <circle key={dot.key} cx={dot.x} cy={dot.y} r={2} fill={dot.fill} />
                                    ))}
                                </g>
                                <g ref={previousLayerRef} opacity={0}>
                                    {previousLayer.links.map((link) => (
                                        <line key={link.key} x1={link.x1} y1={link.y1} x2={link.x2} y2={link.y2}
                                            stroke={link.color} strokeWidth={link.width} opacity={0.3} />
                                    ))}
                                    {previousLayer.dots.map((dot) => (
                                        <circle key={dot.key} cx={dot.x} cy={dot.y} r={dot.radius * 0.8}
                                            fill={dot.fill} opacity={0.5} />
                                    ))}
                                </g>
                                {origin && (
                                    <g className="ep-rings">
                                        <circle className="ep-ring-limit" cx={origin.x} cy={origin.y} r={layer.ringRadius} />
                                        <circle ref={outerRingRef} className="ep-ring" cx={origin.x} cy={origin.y} r={layer.ringRadius} />
                                        <circle ref={innerRingRef} className="ep-ring-inner" cx={origin.x} cy={origin.y} r={layer.ringRadius * 0.62} />
                                    </g>
                                )}
                                {/* 初始属性为完整落点态：rAF 未运行（后台标签页/reduced-motion）时也不白屏 */}
                                <g ref={currentLayerRef} opacity={1}>
                                    {layer.links.map((link) => (
                                        <line key={link.key} x1={link.x1} y1={link.y1} x2={link.x2} y2={link.y2}
                                            stroke={link.color} strokeWidth={link.width} opacity={0.8}
                                            strokeDasharray={link.length} strokeDashoffset={0}
                                            data-length={link.length} data-delay={link.delay} data-spread={link.spread} />
                                    ))}
                                    {layer.dots.map((dot) => (
                                        <circle key={dot.key} cx={dot.x} cy={dot.y} r={dot.radius}
                                            fill={dot.fill} stroke={dot.stroke} strokeWidth={dot.stroke === 'none' ? 0 : 1}
                                            opacity={1}
                                            data-radius={dot.radius} data-delay={dot.delay} />
                                    ))}
                                </g>
                                {origin && (
                                    <g className="ep-origin" transform={`translate(${origin.x} ${origin.y})`}>
                                        <circle r={46} fill={`url(#${uid}-halo)`} />
                                        <circle className="ep-origin-pulse" r={16} />
                                        <circle className="ep-origin-core" r={8.5} />
                                        <circle r={3.4} fill={BLUE_DEEP} />
                                        <text x={13} y={-12}>事件起点</text>
                                    </g>
                                )}
                            </>
                        )}
                    </svg>

                    {hasData && (
                        <div className="ep-stage-tag">
                            <Route size={13} strokeWidth={1.8} />
                            {currentStep?.label || '--'} · 扩散第 {frame + 1}/{steps.length} 步
                        </div>
                    )}
                    {!hasData && (
                        <div className="ep-empty">
                            <Radar className="ep-empty-icon" size={26} strokeWidth={1.5} />
                            <strong>暂无扩散数据</strong>
                            <span>{loading ? '正在加载事件扩散序列…' : (failure || '暂无扩散数据')}</span>
                        </div>
                    )}
                </div>

                <div className="ep-controls">
                    <button
                        className="btn btn-outline btn-sm ep-play"
                        onClick={() => setPlaying((prev) => !prev)}
                        disabled={!hasData}
                        aria-label={running ? '暂停推演' : '播放推演'}
                    >
                        {running ? <Pause size={13} strokeWidth={2} /> : <Play size={13} strokeWidth={2} />}
                        {running ? '暂停' : '播放'}
                    </button>
                    <input
                        className="ep-timeline"
                        type="range"
                        min={0}
                        max={Math.max(0, steps.length - 1)}
                        step={1}
                        value={hasData ? frame : 0}
                        onChange={onScrub}
                        disabled={!hasData}
                        style={sliderStyle}
                        aria-label="推演时间轴"
                    />
                    <div className="ep-speed">
                        <FastForward size={13} strokeWidth={1.8} />
                        <div className="ep-speed-btns">
                            {SPEEDS.map((value) => (
                                <button
                                    key={value}
                                    type="button"
                                    className={`ep-speed-btn${speed === value ? ' is-active' : ''}`}
                                    onClick={() => setSpeed(value)}
                                    disabled={!hasData}
                                    aria-pressed={speed === value}
                                >
                                    {value}x
                                </button>
                            ))}
                        </div>
                    </div>
                </div>

                <div className="ep-legend">
                    <span className="ep-legend-item"><span className="ep-legend-dot" style={{ background: BLUE }} />中国省份落点</span>
                    <span className="ep-legend-item"><span className="ep-legend-dot" style={{ background: '#94A3B8' }} />境外落点</span>
                    <span className="ep-legend-item"><span className="ep-legend-dot" style={{ background: HEAT_ACCENT }} />高热度落点</span>
                    <span className="ep-legend-note">连线与扩散环半径按真实球面距离 / 最远距离归一化，仅绘制接口返回的真实坐标</span>
                </div>
            </div>
        </section>
    );
}

export default EvolutionPlayback;
