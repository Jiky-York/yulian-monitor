import { memo, useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import type { ChangeEvent, CSSProperties, RefObject } from 'react';
import { CloudRain, FastForward, Pause, Play, Waves } from 'lucide-react';
import apiClient from '../api/client';
import { RISK_COLORS, RISK_LABELS } from './GeoMap';

// ── /api/analysis/timeline 后端契约 ────────────────────────────────
interface TimelinePoint {
    id: number | string;
    title: string;
    lat: number;
    lng: number;
    location?: string;
    risk_level: string;
    heat_score: number;
}
interface TimelineBucket {
    index: number;
    start: string;
    end: string;
    label: string;
    count: number;
    high_risk: number;
    points: TimelinePoint[];
}
interface TimelineResponse {
    success: boolean;
    data?: {
        range?: { start: string; end: string };
        buckets?: TimelineBucket[];
        total?: number;
        located?: number;
        point_cap?: number;
    };
}
interface TimelineMeta { total: number; located: number; point_cap: number }

const EMPTY_META: TimelineMeta = { total: 0, located: 0, point_cap: 0 };
const SPEEDS = [1, 2, 4] as const;
type Speed = typeof SPEEDS[number];

// ── 等距圆柱投影画布（lng -180..180 → x，lat 90..-90 → y）──────────
const CANVAS_W = 1000;
const CANVAS_H = 500;
const FRAME_MS = 2000; // 1x 下每个时间桶的停留时长
const LEVELS = ['critical', 'high', 'medium', 'low'] as const;
const LON_TICKS = [-120, -60, 0, 60, 120];
const LAT_TICKS = [-60, -30, 0, 30, 60];
const RISK_WEIGHT: Record<string, number> = { critical: 1.32, high: 1.14, medium: 1, low: 0.86 };

interface CloudBlob { key: string; x: number; y: number; r: number; level: string }
interface CloudLobe { dx: number; dy: number; scale: number; opacity: number }
// 每个真实坐标叠三片圆形，配合径向渐变与模糊形成不规则云团，而非静态散点
const LOBES: readonly CloudLobe[] = [
    { dx: 0, dy: 0, scale: 1, opacity: 1 },
    { dx: 0.44, dy: -0.22, scale: 0.68, opacity: 0.78 },
    { dx: -0.38, dy: 0.28, scale: 0.6, opacity: 0.7 },
];

// 向石板灰靠拢，降低饱和度以贴合黑白灰 + 蓝强调的界面体系
function mutedColor(hex: string, weight = 0.44): string {
    const target = [148, 163, 184];
    const src = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
    const mixed = src.map((v, i) => Math.round(v * (1 - weight) + target[i] * weight));
    return `rgb(${mixed.join(',')})`;
}

function buildBlobs(bucket: TimelineBucket | undefined): CloudBlob[] {
    if (!bucket) return [];
    const points = Array.isArray(bucket.points) ? bucket.points : [];
    return points
        .filter((point) => Number.isFinite(point.lat) && Number.isFinite(point.lng)
            && point.lng >= -180 && point.lng <= 180 && point.lat >= -90 && point.lat <= 90)
        .map((point, idx) => {
            const heat = Math.max(0, Number(point.heat_score) || 0);
            const weight = RISK_WEIGHT[point.risk_level] ?? 1;
            return {
                key: `${point.id}-${idx}`,
                x: ((point.lng + 180) / 360) * CANVAS_W,
                y: ((90 - point.lat) / 180) * CANVAS_H,
                r: (14 + Math.min(Math.sqrt(heat) * 5.2, 34)) * weight,
                level: LEVELS.includes(point.risk_level as typeof LEVELS[number])
                    ? point.risk_level
                    : 'medium',
            };
        });
}

// 云层只在时间桶切换时重绘；帧进度直接改 DOM 属性，避免每帧触发 React 渲染
const CloudLayer = memo(function CloudLayer({ blobs, uid, layerRef, initialOpacity }: {
    blobs: CloudBlob[];
    uid: string;
    layerRef: RefObject<SVGGElement>;
    initialOpacity: number;
}) {
    return (
        <g ref={layerRef} opacity={initialOpacity} filter={`url(#${uid}-blur)`} style={{ mixBlendMode: 'multiply' }}>
            {blobs.map((blob) => (
                <g key={blob.key}>
                    {LOBES.map((lobe, idx) => (
                        <circle
                            key={idx}
                            cx={blob.x + lobe.dx * blob.r}
                            cy={blob.y + lobe.dy * blob.r}
                            r={blob.r * lobe.scale}
                            fill={`url(#${uid}-grad-${blob.level})`}
                            opacity={lobe.opacity}
                        />
                    ))}
                </g>
            ))}
        </g>
    );
});

export function EvolutionPlayback() {
    const [buckets, setBuckets] = useState<TimelineBucket[]>([]);
    const [meta, setMeta] = useState<TimelineMeta>(EMPTY_META);
    const [frame, setFrame] = useState(0);
    const [playing, setPlaying] = useState(true); // 明确状态：默认自动推演
    const [speed, setSpeed] = useState<Speed>(1);
    const [loading, setLoading] = useState(true);
    const [failure, setFailure] = useState('');

    const rawId = useId();
    const uid = useMemo(() => `evo-${rawId.replace(/[^a-zA-Z0-9_-]/g, '')}`, [rawId]);

    // 播放循环用 ref 读取状态，rAF 只挂载一次
    const frameRef = useRef(0);
    const progressRef = useRef(0.6); // 0..1，当前桶内插值进度
    const playingRef = useRef(playing);
    const speedRef = useRef<Speed>(speed);
    const countRef = useRef(0);
    const initializedRef = useRef(false);
    const lastAppliedRef = useRef(-1);
    const currentRef = useRef<SVGGElement>(null);
    const previousRef = useRef<SVGGElement>(null);

    useEffect(() => { playingRef.current = playing; }, [playing]);
    useEffect(() => { speedRef.current = speed; }, [speed]);
    useEffect(() => { countRef.current = buckets.length; }, [buckets]);

    const gotoFrame = useCallback((next: number) => {
        frameRef.current = next;
        lastAppliedRef.current = -1; // 下一帧强制把插值属性写到新图层
        setFrame(next);
    }, []);

    const fetchTimeline = useCallback(async () => {
        try {
            const res = await apiClient.get<TimelineResponse>('/api/analysis/timeline', {
                params: { hours: 168, buckets: 24 },
            });
            const payload = res.data?.success ? res.data.data : undefined;
            const raw = payload?.buckets;
            const list: TimelineBucket[] = Array.isArray(raw)
                ? raw.map((bucket, idx) => ({
                    index: Number.isFinite(bucket.index) ? bucket.index : idx,
                    start: typeof bucket.start === 'string' ? bucket.start : '',
                    end: typeof bucket.end === 'string' ? bucket.end : '',
                    label: typeof bucket.label === 'string' && bucket.label ? bucket.label : `时段 ${idx + 1}`,
                    count: Number.isFinite(bucket.count) ? bucket.count : 0,
                    high_risk: Number.isFinite(bucket.high_risk) ? bucket.high_risk : 0,
                    points: Array.isArray(bucket.points) ? bucket.points : [],
                }))
                : [];
            setBuckets(list);
            setMeta({
                total: payload?.total ?? 0,
                located: payload?.located ?? 0,
                point_cap: payload?.point_cap ?? 0,
            });
            // 定时刷新不打断正在进行的帧插值，只在首次有数据或桶数收缩时归位
            const clamped = list.length ? Math.min(frameRef.current, list.length - 1) : 0;
            if (clamped !== frameRef.current) {
                frameRef.current = clamped;
                setFrame(clamped);
                lastAppliedRef.current = -1;
            }
            if (list.length && !initializedRef.current) {
                initializedRef.current = true;
                progressRef.current = 0.6;
                lastAppliedRef.current = -1;
            }
            setFailure(list.length ? '' : '时间桶数据为空，等待后端生成推演序列');
        } catch {
            // 接口不可用时降级为空态，控件保留但全部禁用
            setBuckets([]);
            setMeta(EMPTY_META);
            setFrame(0);
            frameRef.current = 0;
            setFailure('推演数据加载失败，已切换为空态展示，请稍后重试');
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => {
        void fetchTimeline();
        const timer = setInterval(() => { void fetchTimeline(); }, 30_000);
        return () => clearInterval(timer);
    }, [fetchTimeline]);

    // 单条 requestAnimationFrame 循环：推进时间桶 + 相邻桶云团 alpha/位移/扩散插值
    useEffect(() => {
        let raf = 0;
        let lastTs = 0;
        const applyInterpolation = () => {
            const p = Math.min(1, Math.max(0, progressRef.current));
            if (lastAppliedRef.current === p) return;
            lastAppliedRef.current = p;
            const eased = p * p * (3 - 2 * p);
            const cur = currentRef.current;
            const prev = previousRef.current;
            if (cur) {
                cur.setAttribute('opacity', (0.28 + 0.72 * eased).toFixed(3));
                cur.setAttribute('transform',
                    `translate(500 250) scale(${(0.975 + 0.025 * eased).toFixed(4)}) translate(-500 -250) ` +
                    `translate(${(-5 + 5 * eased).toFixed(2)} ${(2 - 2 * eased).toFixed(2)})`);
            }
            if (prev) {
                prev.setAttribute('opacity', (0.5 * (1 - eased)).toFixed(3));
                prev.setAttribute('transform',
                    `translate(500 250) scale(${(1 + 0.04 * eased).toFixed(4)}) translate(-500 -250) ` +
                    `translate(${(12 * eased).toFixed(2)} ${(-3 * eased).toFixed(2)})`);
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
            applyInterpolation();
            raf = requestAnimationFrame(tick);
        };
        raf = requestAnimationFrame(tick);
        return () => cancelAnimationFrame(raf);
    }, [gotoFrame]);

    const hasData = buckets.length > 0;
    const running = hasData && playing;
    const current = hasData ? buckets[Math.min(frame, buckets.length - 1)] : undefined;
    const prevIndex = hasData ? (frame - 1 + buckets.length) % buckets.length : 0;
    const currentBlobs = useMemo(() => buildBlobs(current), [current]);
    const previousBlobs = useMemo(() => buildBlobs(hasData ? buckets[prevIndex] : undefined), [buckets, prevIndex, hasData]);
    const locatedInFrame = current?.points.length ?? 0;
    const percent = hasData && buckets.length > 1 ? (frame / (buckets.length - 1)) * 100 : 0;
    const sliderStyle: CSSProperties = {
        background: `linear-gradient(to right, var(--accent-blue) 0%, var(--accent-blue) ${percent}%, var(--gray-200) ${percent}%, var(--gray-200) 100%)`,
    };

    const onScrub = (event: ChangeEvent<HTMLInputElement>) => {
        const next = Number(event.target.value);
        if (!Number.isFinite(next)) return;
        gotoFrame(Math.max(0, Math.min(buckets.length - 1, next)));
        progressRef.current = 0.6;
        setPlaying(false); // 拖动时暂停，松手后由用户显式恢复播放
    };

    return (
        <section className="panel evolution-panel" aria-label="态势动态推演">
            <div className="panel-header">
                <h3 className="panel-title"><CloudRain size={16} strokeWidth={2} />态势动态推演</h3>
                <div className="evolution-head-right">
                    <span className={`evolution-status ${running ? 'is-running' : 'is-paused'}`}>
                        <span className="evolution-status-dot" />
                        {running ? '推演中' : '已暂停'}
                    </span>
                    <span className="panel-subtitle">
                        近 7 天 · {buckets.length} 时段 · 每 30 秒刷新
                        {meta.located > 0 ? ` · 已定位 ${meta.located}/${meta.total || meta.located}` : ''}
                        {meta.point_cap > 0 ? ` · 落点上限 ${meta.point_cap}` : ''}
                    </span>
                </div>
            </div>

            <div className="panel-body evolution-body">
                <div className="evolution-meta">
                    <div className="evolution-period">
                        <span className="evolution-period-label">当前时段</span>
                        <strong>{current?.label ?? '--'}</strong>
                    </div>
                    <div className="evolution-stats">
                        <span>事件数 <strong>{current?.count ?? 0}</strong></span>
                        <span>高风险 <strong className="is-alert">{current?.high_risk ?? 0}</strong></span>
                        <span>已定位点数 <strong>{locatedInFrame}</strong></span>
                        <span>时段 <strong>{hasData ? `${frame + 1}/${buckets.length}` : '0/0'}</strong></span>
                    </div>
                </div>

                <div className="evolution-canvas">
                    <svg viewBox={`0 0 ${CANVAS_W} ${CANVAS_H}`} preserveAspectRatio="xMidYMid meet" aria-label="态势云团推演画布">
                        <defs>
                            {LEVELS.map((level) => {
                                const color = mutedColor(RISK_COLORS[level]);
                                return (
                                    <radialGradient key={level} id={`${uid}-grad-${level}`}>
                                        <stop offset="0%" stopColor={color} stopOpacity="0.62" />
                                        <stop offset="45%" stopColor={color} stopOpacity="0.26" />
                                        <stop offset="100%" stopColor={color} stopOpacity="0" />
                                    </radialGradient>
                                );
                            })}
                            <filter id={`${uid}-blur`} x="-20%" y="-20%" width="140%" height="140%">
                                <feGaussianBlur stdDeviation="6" />
                            </filter>
                        </defs>

                        {/* 淡经纬网与坐标刻度 */}
                        <g>
                            {LON_TICKS.map((lng) => {
                                const x = ((lng + 180) / 360) * CANVAS_W;
                                return (
                                    <g key={`lon-${lng}`}>
                                        <line x1={x} y1={0} x2={x} y2={CANVAS_H} stroke="#E5E7EB" strokeWidth={0.8} strokeDasharray="4 8" />
                                        <text x={x + 5} y={CANVAS_H - 9} fontSize={10} fill="#9CA3AF">{lng}°</text>
                                    </g>
                                );
                            })}
                            {LAT_TICKS.map((lat) => {
                                const y = ((90 - lat) / 180) * CANVAS_H;
                                return (
                                    <g key={`lat-${lat}`}>
                                        <line x1={0} y1={y} x2={CANVAS_W} y2={y}
                                            stroke={lat === 0 ? '#CFE0F5' : '#E5E7EB'} strokeWidth={0.8} strokeDasharray="4 8" />
                                        <text x={6} y={y - 5} fontSize={10} fill="#9CA3AF">{lat}°</text>
                                    </g>
                                );
                            })}
                        </g>

                        {/* 上一桶淡出并轻微东移扩散，当前桶淡入并轻微收缩归位 */}
                        <CloudLayer blobs={previousBlobs} uid={uid} layerRef={previousRef} initialOpacity={0.2} />
                        <CloudLayer blobs={currentBlobs} uid={uid} layerRef={currentRef} initialOpacity={0.8} />
                    </svg>

                    {hasData && (
                        <div className="evolution-stage-tag">
                            <Waves size={13} strokeWidth={1.8} />
                            {current?.label ?? '--'} · 云团推演
                        </div>
                    )}
                    {!hasData && (
                        <div className="evolution-empty">
                            <CloudRain className="evolution-empty-icon" size={26} strokeWidth={1.5} />
                            <strong>暂无推演数据</strong>
                            <span>{loading ? '正在加载时间桶序列…' : (failure || '暂无推演数据')}</span>
                        </div>
                    )}
                </div>

                <div className="evolution-controls">
                    <button
                        className="btn btn-outline btn-sm evolution-play"
                        onClick={() => setPlaying((prev) => !prev)}
                        disabled={!hasData}
                        aria-label={running ? '暂停推演' : '播放推演'}
                    >
                        {running ? <Pause size={13} strokeWidth={2} /> : <Play size={13} strokeWidth={2} />}
                        {running ? '暂停' : '播放'}
                    </button>
                    <input
                        className="evolution-timeline"
                        type="range"
                        min={0}
                        max={Math.max(0, buckets.length - 1)}
                        step={1}
                        value={hasData ? frame : 0}
                        onChange={onScrub}
                        disabled={!hasData}
                        style={sliderStyle}
                        aria-label="推演时间轴"
                    />
                    <div className="evolution-speed">
                        <FastForward size={13} strokeWidth={1.8} />
                        <div className="evolution-speed-btns">
                            {SPEEDS.map((value) => (
                                <button
                                    key={value}
                                    className={`evolution-speed-btn${speed === value ? ' is-active' : ''}`}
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

                <div className="evolution-legend">
                    {LEVELS.map((level) => (
                        <span className="evolution-legend-item" key={level}>
                            <span className="evolution-legend-dot" style={{ background: mutedColor(RISK_COLORS[level]) }} />
                            {RISK_LABELS[level]}
                        </span>
                    ))}
                    <span className="evolution-legend-note">云团大小由传播热度与风险等级加权，仅使用真实经纬度线索</span>
                </div>
            </div>
        </section>
    );
}

export default EvolutionPlayback;
