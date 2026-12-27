import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Activity, Radio } from 'lucide-react';
import { useAuthStore } from '../store/auth';
import { formatDateTimeInBeijing } from '../utils/datetime';
import './StreamStatus.css';

export type StreamMode = 'polling' | 'realtime';

interface HotEvent {
    id: number | string;
    title?: string;
    category?: string | null;
    heat_score?: number;
    risk_level?: string;
}

interface CategoryCount {
    category?: string;
    count?: number;
}

interface StreamSnapshot {
    generated_at?: string;
    mode: StreamMode;
    interval_seconds: number;
    threshold: number;
    articles: number;
    events: number;
    new_articles: number;
    new_events: number;
    hot_events: HotEvent[];
    top_categories: CategoryCount[];
    metrics: Record<string, unknown>;
}

type Channel = 'connecting' | 'stream' | 'fallback' | 'offline';

const STREAM_PATH = '/api/monitor/stream';
const STATUS_PATH = '/api/monitor/stream-status';
const MIN_INTERVAL_MS = 2_000;
const MAX_FALLBACK_MS = 30_000;
// 与 apiClient 的 baseURL 保持一致，未配置 VITE_API_URL 时同样指向本地后端
const API_ORIGIN = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';

const RISK_TONE: Record<string, string> = {
    critical: '#DC2626',
    high: '#EA580C',
    medium: '#CA8A04',
    low: '#10B981',
};

function toNumber(value: unknown) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : 0;
}

function isRecord(value: unknown): value is Record<string, unknown> {
    return !!value && typeof value === 'object' && !Array.isArray(value);
}

// 只接受真实快照：错误帧（event: error）没有合法 mode，直接忽略
function normalize(raw: unknown): StreamSnapshot | null {
    if (!isRecord(raw)) return null;
    if (raw.mode !== 'polling' && raw.mode !== 'realtime') return null;
    const interval = toNumber(raw.interval_seconds) || 30;
    return {
        generated_at: typeof raw.generated_at === 'string' ? raw.generated_at : undefined,
        mode: raw.mode,
        interval_seconds: interval,
        threshold: toNumber(raw.threshold),
        articles: toNumber(raw.articles),
        events: toNumber(raw.events),
        new_articles: toNumber(raw.new_articles),
        new_events: toNumber(raw.new_events),
        hot_events: Array.isArray(raw.hot_events)
            ? raw.hot_events.filter(isRecord).map((item): HotEvent => ({
                id: (item.id ?? '') as number | string,
                title: typeof item.title === 'string' ? item.title : undefined,
                category: typeof item.category === 'string' ? item.category : null,
                heat_score: toNumber(item.heat_score),
                risk_level: typeof item.risk_level === 'string' ? item.risk_level : undefined,
            }))
            : [],
        top_categories: Array.isArray(raw.top_categories)
            ? raw.top_categories.filter(isRecord).map((item): CategoryCount => ({
                category: typeof item.category === 'string' ? item.category : undefined,
                count: toNumber(item.count),
            }))
            : [],
        metrics: isRecord(raw.metrics) ? raw.metrics : {},
    };
}

function StatCell({ label, value, hint }: { label: string; value: string; hint?: string }) {
    return (
        <div className="stream-stat">
            <div className="stream-stat-label">{label}</div>
            <div className="stream-stat-value">{value}</div>
            {hint && <div className="stream-stat-hint">{hint}</div>}
        </div>
    );
}

export interface StreamStatusProps {
    onModeChange?: (mode: StreamMode, intervalSeconds: number) => void;
}

export function StreamStatus({ onModeChange }: StreamStatusProps) {
    const token = useAuthStore((state) => state.token);
    const navigate = useNavigate();
    const [snapshot, setSnapshot] = useState<StreamSnapshot | null>(null);
    const [channel, setChannel] = useState<Channel>('connecting');
    const callbackRef = useRef(onModeChange);
    const modeKeyRef = useRef('');

    useEffect(() => { callbackRef.current = onModeChange; }, [onModeChange]);

    useEffect(() => {
        if (!token) {
            setChannel('offline');
            return;
        }
        let disposed = false;
        const controller = new AbortController();
        let reader: ReadableStreamDefaultReader<Uint8Array> | null = null;
        let fallbackTimer: ReturnType<typeof setTimeout> | null = null;
        let fallbackIntervalMs = 5_000;

        const applySnapshot = (raw: unknown) => {
            const next = normalize(raw);
            if (!next || disposed) return;
            setSnapshot(next);
            // 无论流式还是降级轮询，后续请求间隔都不低于 2 秒
            fallbackIntervalMs = Math.min(
                MAX_FALLBACK_MS,
                Math.max(MIN_INTERVAL_MS, next.interval_seconds * 1_000),
            );
            const key = `${next.mode}|${next.interval_seconds}`;
            if (modeKeyRef.current !== key) {
                modeKeyRef.current = key;
                callbackRef.current?.(next.mode, next.interval_seconds);
            }
        };

        const scheduleFallback = () => {
            if (disposed || fallbackTimer) return;
            fallbackTimer = setTimeout(() => {
                fallbackTimer = null;
                void pollStatus();
            }, fallbackIntervalMs);
        };

        const pollStatus = async () => {
            if (disposed) return;
            try {
                const response = await fetch(`${API_ORIGIN}${STATUS_PATH}`, {
                    headers: {
                        Authorization: `Bearer ${token}`,
                        Accept: 'application/json',
                    },
                    signal: controller.signal,
                    cache: 'no-store',
                });
                if (!response.ok) throw new Error(`stream-status ${response.status}`);
                const body = await response.json() as { success?: boolean; data?: unknown };
                if (body?.success !== true) throw new Error('invalid stream-status payload');
                applySnapshot(body.data);
                setChannel('fallback');
            } catch {
                if (disposed || controller.signal.aborted) return;
                setChannel('offline');
                // 失败时放慢重试，避免接口不可用时形成请求风暴
                fallbackIntervalMs = Math.max(5_000, fallbackIntervalMs);
            } finally {
                scheduleFallback();
            }
        };

        const startStream = async () => {
            try {
                const response = await fetch(`${API_ORIGIN}${STREAM_PATH}`, {
                    headers: {
                        Authorization: `Bearer ${token}`,
                        Accept: 'text/event-stream',
                    },
                    signal: controller.signal,
                    cache: 'no-store',
                });
                if (!response.ok || !response.body) throw new Error('stream unavailable');
                if (disposed) {
                    void response.body.cancel();
                    return;
                }
                setChannel('stream');
                reader = response.body.getReader();
                const decoder = new TextDecoder();
                let buffer = '';
                while (!disposed) {
                    const { done, value } = await reader.read();
                    if (done) break;
                    buffer += decoder.decode(value, { stream: true });
                    // SSE 帧以空行分隔；data: 行可能跨 chunk，未闭合部分保留在缓冲中
                    const frames = buffer.split(/\r?\n\r?\n/);
                    buffer = frames.pop() ?? '';
                    for (const frame of frames) {
                        for (const line of frame.split(/\r?\n/)) {
                            if (!line.startsWith('data:')) continue;
                            const payload = line.slice(5).trim();
                            if (!payload) continue;
                            try {
                                applySnapshot(JSON.parse(payload) as unknown);
                            } catch {
                                // 单个非法帧不影响后续快照
                            }
                        }
                    }
                }
                if (!disposed) throw new Error('stream closed');
            } catch {
                if (disposed || controller.signal.aborted) return;
                setChannel('connecting');
                void pollStatus();
            }
        };

        void startStream();
        return () => {
            disposed = true;
            controller.abort();
            if (fallbackTimer) clearTimeout(fallbackTimer);
            if (reader) void reader.cancel().catch(() => undefined);
            modeKeyRef.current = '';
        };
    }, [token]);

    const mode = snapshot?.mode ?? 'polling';
    const isRealtime = !!snapshot && mode === 'realtime';
    const categories = snapshot?.top_categories ?? [];
    const categoryMax = categories.reduce((max, item) => Math.max(max, toNumber(item.count)), 0);
    const metrics = snapshot?.metrics ?? {};
    const hasMetrics = toNumber(metrics.requests) > 0;
    const channelLabel: Record<Channel, string> = {
        connecting: '连接中',
        stream: 'SSE 实时通道',
        fallback: '降级轮询',
        offline: '通道不可用',
    };

    return (
        <section className={`panel stream-panel${isRealtime ? ' is-realtime' : ''}`} aria-label="数据流实时监控">
            <div className="panel-header stream-head">
                <h3 className="panel-title"><Radio size={16} strokeWidth={2} />数据流实时监控</h3>
                <div className="stream-head-right">
                    <span className={`stream-mode-badge${isRealtime ? ' is-realtime' : ''}`}>
                        {isRealtime && <span className="stream-live-dot" aria-hidden="true" />}
                        {snapshot ? (isRealtime ? '实时更新' : '定时更新') : '等待数据流'}
                    </span>
                    <span className={`stream-channel is-${channel}`}>{channelLabel[channel]}</span>
                    <span className="panel-subtitle">
                        {snapshot?.generated_at ? `快照 ${formatDateTimeInBeijing(snapshot.generated_at)}` : '等待真实快照'}
                    </span>
                </div>
            </div>

            <div className="stream-stat-grid">
                <StatCell
                    label="文章总数"
                    value={snapshot ? snapshot.articles.toLocaleString() : '—'}
                    hint={snapshot ? `新增 +${snapshot.new_articles.toLocaleString()}` : undefined}
                />
                <StatCell
                    label="事件总数"
                    value={snapshot ? snapshot.events.toLocaleString() : '—'}
                    hint={snapshot ? `新增 +${snapshot.new_events.toLocaleString()}` : undefined}
                />
                <StatCell
                    label="推送间隔"
                    value={snapshot ? `${snapshot.interval_seconds} 秒` : '—'}
                    hint={isRealtime ? '高热超阈值 · 已提速' : '常规定时推送'}
                />
                <StatCell
                    label="高热阈值"
                    value={snapshot ? snapshot.threshold.toLocaleString() : '—'}
                    hint="热度达到即切换实时"
                />
            </div>

            <div className="stream-detail-grid">
                <div className="stream-block">
                    <div className="stream-block-title"><Activity size={13} strokeWidth={2} />超阈值高热事件</div>
                    {snapshot && snapshot.hot_events.length > 0 ? (
                        <div className="stream-hot-chips">
                            {snapshot.hot_events.map((event) => (
                                <button
                                    key={event.id}
                                    type="button"
                                    className="stream-hot-chip"
                                    style={{ borderLeftColor: RISK_TONE[event.risk_level ?? ''] ?? '#6B7280' }}
                                    onClick={() => navigate(`/events/${event.id}`)}
                                    title={event.title || undefined}
                                >
                                    <span className="stream-hot-title">{event.title || `事件 ${event.id}`}</span>
                                    <span className="stream-hot-meta">
                                        {event.category && <span className="category-chip">{event.category}</span>}
                                        <span>热度 {toNumber(event.heat_score).toFixed(1)}</span>
                                    </span>
                                </button>
                            ))}
                        </div>
                    ) : (
                        <div className="stream-empty">暂无超阈值高热事件</div>
                    )}
                </div>

                <div className="stream-block">
                    <div className="stream-block-title">类别分布</div>
                    {categories.length > 0 ? (
                        <div className="stream-category-bars">
                            {categories.map((item, index) => (
                                <div className="stream-category-row" key={`${item.category ?? '未知'}-${index}`}>
                                    <span className="stream-category-name">{item.category || '未分类'}</span>
                                    <span className="stream-category-track">
                                        <span
                                            className="stream-category-fill"
                                            style={{ width: `${categoryMax > 0 ? (toNumber(item.count) / categoryMax) * 100 : 0}%` }}
                                        />
                                    </span>
                                    <span className="stream-category-count">{toNumber(item.count).toLocaleString()}</span>
                                </div>
                            ))}
                        </div>
                    ) : (
                        <div className="stream-empty">暂无类别分布</div>
                    )}
                </div>
            </div>

            {hasMetrics && (
                <div className="stream-metrics-note">
                    采集请求 {toNumber(metrics.requests).toLocaleString()} · 成功率 {toNumber(metrics.success_rate).toFixed(1)}%
                </div>
            )}
        </section>
    );
}

export default StreamStatus;
