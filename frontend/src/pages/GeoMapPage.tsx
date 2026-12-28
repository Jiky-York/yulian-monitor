import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Layout } from '../components/Layout';
import { StreamStatus } from '../components/StreamStatus';
import type { StreamMode } from '../components/StreamStatus';
import { GeoMap, RISK_COLORS, RISK_LABELS } from '../components/GeoMap';
import type { GeoPoint, MapScope } from '../components/GeoMap';
import { EvolutionPlayback } from '../components/EvolutionPlayback';
import apiClient from '../api/client';
import { Activity, RefreshCw, ArrowRight, Layers, Info, Globe2, List, MapPin } from 'lucide-react';

// /api/analysis/geo?scope=global|china&limit=1000 的真实返回结构
interface GeoSummary {
    total: number;
    domestic: number;
    overseas: number;
    provinces: number;
    high_risk: number;
    events_scanned: number;
    events_total: number;
    points_available?: number;
}
interface GeoResponse {
    success: boolean;
    data?: { points?: GeoPoint[]; summary?: Partial<GeoSummary> };
}

const EMPTY_SUMMARY: GeoSummary = {
    total: 0, domestic: 0, overseas: 0, provinces: 0, high_risk: 0,
    events_scanned: 0, events_total: 0,
};
const MAX_LIST_ITEMS = 60;
const SCOPE_OPTIONS: { value: MapScope; label: string }[] = [
    { value: 'china', label: '中国' },
    { value: 'global', label: '全球' },
];
const CALIBER_TEXT = '全库扫描；落点只来自官方速报正文的真实经纬度或事件与关联文章正文里的真实中文地名，境内/境外按真实省级边界判定，未标注不造点';

function KpiItem({ label, value, hint, tone }: {
    label: string; value: number; hint: string; tone?: 'alert' | 'accent';
}) {
    return (
        <div className={`kpi-item${tone ? ` is-${tone}` : ''}`}>
            <div className="kpi-label">{label}</div>
            <div className="kpi-value">{value.toLocaleString()}</div>
            <div className="kpi-hint">{hint}</div>
        </div>
    );
}

// 缩略图加载失败直接隐藏，不留破图占位
function PointThumb({ src, alt }: { src?: string | null; alt: string }) {
    const [failed, setFailed] = useState(false);
    useEffect(() => { setFailed(false); }, [src]);
    if (!src || failed) return null;
    return (
        <div className="geo-thumb">
            <img src={src} alt={alt} loading="lazy" onError={() => setFailed(true)} />
        </div>
    );
}

function shortTitle(title: string) {
    return title.length > 42 ? `${title.slice(0, 42)}…` : title;
}

// 官方速报时间以相对时间为主，超过一周退回日期，避免长串 ISO 文本撑破列表
function formatPointTime(value?: string) {
    if (!value) return '';
    const ts = Date.parse(value);
    if (!Number.isFinite(ts)) return value;
    const diff = Date.now() - ts;
    if (diff < 0) {
        return new Date(ts).toLocaleString('zh-CN', {
            hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
        });
    }
    const minutes = Math.floor(diff / 60_000);
    if (minutes < 1) return '刚刚';
    if (minutes < 60) return `${minutes} 分钟前`;
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return `${hours} 小时前`;
    const days = Math.floor(hours / 24);
    if (days < 7) return `${days} 天前`;
    return new Date(ts).toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' });
}

function scopeLabel(point: GeoPoint) {
    if (point.scope === 'overseas') return '境外落点';
    return point.location || '中国境内落点';
}

export default function GeoMapPage() {
    const navigate = useNavigate();
    // 真实落点以境外为主，默认全球视图才有内容
    const [scope, setScope] = useState<MapScope>('global');
    const [points, setPoints] = useState<GeoPoint[]>([]);
    const [summary, setSummary] = useState<GeoSummary>(EMPTY_SUMMARY);
    const [activeId, setActiveId] = useState<number | string | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');
    const [updatedAt, setUpdatedAt] = useState('');
    const [refreshMs, setRefreshMs] = useState(30_000);
    const inFlightScope = useRef<MapScope | null>(null);
    const latestScope = useRef<MapScope>('global');

    // SSE 快照进入实时态时把 30 秒刷新加速到实时间隔，回到 polling 恢复
    const handleModeChange = useCallback((mode: StreamMode, intervalSeconds: number) => {
        setRefreshMs(mode === 'realtime'
            ? Math.min(5_000, Math.max(2_000, intervalSeconds * 1_000))
            : 30_000);
    }, []);

    const fetchData = useCallback(async () => {
        const targetScope = scope;
        // 同一视图不叠加请求；切换视图允许并发新请求，旧响应按 latestScope 丢弃
        if (inFlightScope.current === targetScope) return;
        inFlightScope.current = targetScope;
        try {
            const res = await apiClient.get<GeoResponse>(`/api/analysis/geo?scope=${targetScope}&limit=1000`);
            if (latestScope.current !== targetScope) return;
            const payload = res.data?.data;
            if (!res.data?.success || !payload) {
                setPoints([]);
                setSummary(EMPTY_SUMMARY);
                setError('地理数据返回异常，已切换为空态展示');
                return;
            }
            const list = Array.isArray(payload.points) ? payload.points : [];
            const s = payload.summary ?? {};
            setPoints(list);
            setSummary({
                total: s.total ?? list.length,
                domestic: s.domestic ?? list.filter((p) => p.scope === 'domestic').length,
                overseas: s.overseas ?? list.filter((p) => p.scope === 'overseas').length,
                provinces: s.provinces ?? 0,
                high_risk: s.high_risk ?? list.filter((p) => p.risk_level === 'critical' || p.risk_level === 'high').length,
                events_scanned: s.events_scanned ?? 0,
                events_total: s.events_total ?? 0,
            });
            setError('');
            setUpdatedAt(new Date().toLocaleTimeString('zh-CN', { hour12: false }));
        } catch {
            if (latestScope.current !== targetScope) return;
            // 接口不可用时降级为空态，避免页面白屏
            setPoints([]);
            setSummary(EMPTY_SUMMARY);
            setError('地理数据加载失败，已切换为空态展示，请稍后重试');
        } finally {
            if (inFlightScope.current === targetScope) inFlightScope.current = null;
            if (latestScope.current === targetScope) setLoading(false);
        }
    }, [scope]);

    useEffect(() => {
        latestScope.current = scope;
        fetchData();
        const timer = setInterval(fetchData, refreshMs);
        return () => clearInterval(timer);
    }, [scope, fetchData, refreshMs]);

    const changeScope = useCallback((next: MapScope) => {
        if (next === scope) return;
        setActiveId(null);
        setScope(next);
    }, [scope]);

    const active = points.find((point) => String(point.id) === String(activeId)) ?? null;
    const sortedPoints = [...points].sort((a, b) => (Number(b.heat_score) || 0) - (Number(a.heat_score) || 0));
    const visiblePoints = sortedPoints.slice(0, MAX_LIST_ITEMS);
    const available = Number(summary.points_available ?? summary.total);
    const scanHint = summary.events_total > 0
        ? `全库扫描 ${summary.events_scanned.toLocaleString()} 个事件 · 有真实落点 ${available.toLocaleString()} 个`
        : '扫描口径随接口返回，暂未取到不代表无数据';
    // 省级区域为 0 时说明原因，避免页面出现无解释的 0
    const provinceText = summary.provinces > 0
        ? `覆盖 ${summary.provinces.toLocaleString()} 个省级区域`
        : '境内落点暂未细化到省级区域';

    return (
        <Layout title="全局态势">
            <div className="page-inner">
                {/* ── 页面头部 ── */}
                <div className="page-heading">
                    <div>
                        <div className="panel-kicker">全局态势 · 地理视角</div>
                        <h1>全局态势地图</h1>
                        <p>以地理视角汇聚事件分布、风险等级与传播热度，支撑二维指挥沙盘的全局研判</p>
                    </div>
                    <button className="btn btn-outline" onClick={fetchData} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                        <RefreshCw size={14} strokeWidth={1.8} />
                        刷新态势
                    </button>
                </div>

                {/* ── 页面头部下方：数据流实时监控条 ── */}
                <div className="stream-slot">
                    <StreamStatus onModeChange={handleModeChange} />
                </div>

                {/* ── 关键指标：4 项口径明确的紧凑 KPI 条 ── */}
                <div className="kpi-strip is-quad">
                    <KpiItem label="地理标注事件" value={summary.total} hint={scanHint} tone="accent" />
                    <KpiItem label="中国境内落点" value={summary.domestic} hint={provinceText} />
                    <KpiItem label="境外落点" value={summary.overseas} hint="官方速报正文真实经纬度" />
                    <KpiItem label="高风险落点" value={summary.high_risk} hint="本视图落点中重大与高风险合计" tone="alert" />
                </div>

                {/* ── 常驻口径说明：解释 0 与「已扫描 / 全库」的关系 ── */}
                <div className="geo-caliber">
                    <Info size={13} strokeWidth={1.8} />
                    <span>
                        口径说明：{CALIBER_TEXT}。当前{scope === 'global' ? '全球' : '中国'}视图，{provinceText}
                        {available > summary.total ? `；落点较多，按热度展示前 ${summary.total.toLocaleString()} 个` : ''}。
                    </span>
                </div>

                {/* ── 失败提示：不阻断页面其余内容 ── */}
                {error && (
                    <div style={{
                        padding: '12px 16px', marginBottom: 16, background: '#FEF2F2',
                        border: '1px solid #FECACA', borderRadius: 4, color: '#B91C1C', fontSize: 13,
                    }}>
                        {error}
                    </div>
                )}

                {/* ── 地图 + 事件清单：驾驶舱栅格 ── */}
                <div className="cockpit-grid">
                    <div className="panel cockpit-main">
                        <div className="panel-header geo-panel-header">
                            <h3 className="panel-title"><Activity size={16} strokeWidth={2} />{scope === 'global' ? '全球坐标 · 事件分布' : '中国行政区划 · 事件分布'}</h3>
                            <div className="geo-scope-switch" role="group" aria-label="态势视图口径">
                                <span className="geo-scope-caption">视图口径</span>
                                {SCOPE_OPTIONS.map((option) => (
                                    <button
                                        key={option.value}
                                        type="button"
                                        className={`geo-scope-btn${scope === option.value ? ' is-active' : ''}`}
                                        aria-pressed={scope === option.value}
                                        onClick={() => changeScope(option.value)}
                                    >
                                        {option.label}
                                    </button>
                                ))}
                            </div>
                            <span className="map-layer-hint"><Layers size={13} strokeWidth={1.8} />图层切换：行政轮廓 / 卫星影像 / 地形晕渲；右侧按钮或 Ctrl/⌘ + 滚轮缩放 · 拖动平移</span>
                            <span className="panel-subtitle">
                                {updatedAt ? `更新于 ${updatedAt} · ` : ''}每 {refreshMs / 1_000} 秒自动刷新 · {provinceText}
                            </span>
                        </div>
                        {loading ? (
                            <div className="loading-center"><div className="spinner" /><span>加载中…</span></div>
                        ) : (
                            <>
                                <div className="panel-body flush">
                                    <GeoMap points={points} height={520} activeId={activeId} onSelect={(p) => setActiveId(p.id)} scope={scope} showScopeSwitch={false} />
                                </div>
                                <div className="panel-header" style={{ borderBottom: 'none', borderTop: '1px solid var(--gray-100)' }}>
                                    {active ? (
                                        <>
                                            <div style={{ minWidth: 0 }}>
                                                <div style={{ fontSize: 13, fontWeight: 600, color: '#111827', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                                    {active.title}
                                                </div>
                                                <div style={{ fontSize: 12, color: '#9CA3AF' }}>
                                                    {active.location || '位置未标注'} · 热度 {Number(active.heat_score ?? 0).toFixed(1)} · 文章 {active.article_count ?? 0} · 可信度 {Number(active.credibility_score ?? 0).toFixed(1)}
                                                </div>
                                            </div>
                                            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
                                                {active.source_url && (
                                                    <a className="geo-source-link" href={active.source_url}
                                                        target="_blank" rel="noreferrer" title={`查看原文：${active.source_url}`}>
                                                        查看原文 ↗
                                                    </a>
                                                )}
                                                <button
                                                    className="btn btn-outline btn-sm"
                                                    onClick={() => navigate(`/events/${active.id}`)}
                                                >
                                                    查看事件详情 →
                                                </button>
                                            </div>
                                        </>
                                    ) : (
                                        <span style={{ fontSize: 12, color: '#9CA3AF' }}>点击地图圆点或右侧列表可在地图上定位事件</span>
                                    )}
                                </div>
                            </>
                        )}
                    </div>

                    <div className="panel event-panel">
                        <div className="panel-header">
                            <h3 className="panel-title"><Layers size={16} strokeWidth={2} />事件清单</h3>
                            <span className="panel-subtitle">共 {sortedPoints.length} 条 · 显示 {visiblePoints.length} 条</span>
                        </div>
                        {sortedPoints.length > MAX_LIST_ITEMS && (
                            <div className="geo-list-cap">按传播热度排序，仅显示前 {MAX_LIST_ITEMS} 条</div>
                        )}
                        <div className="event-scroll">
                            {sortedPoints.length === 0 ? (
                                <div className="geo-empty">
                                    <MapPin size={22} strokeWidth={1.5} color="#9CA3AF" />
                                    <div className="geo-empty-title">当前视图无真实坐标落点</div>
                                    <div className="geo-empty-desc">不是事件为空：可切换视图、刷新态势，或直接查看全量事件清单。</div>
                                    <div className="geo-empty-actions">
                                        <button
                                            className="btn btn-outline btn-sm geo-empty-btn is-primary"
                                            disabled={scope === 'global'}
                                            title={scope === 'global' ? '当前已是全球视图' : undefined}
                                            onClick={() => changeScope('global')}
                                        >
                                            <Globe2 size={12} strokeWidth={1.8} />切换到全球视图
                                        </button>
                                        <button className="btn btn-outline btn-sm geo-empty-btn" onClick={fetchData}>
                                            <RefreshCw size={12} strokeWidth={1.8} />刷新态势
                                        </button>
                                        <button className="btn btn-outline btn-sm geo-empty-btn" onClick={() => navigate('/events')}>
                                            <List size={12} strokeWidth={1.8} />查看事件清单
                                        </button>
                                    </div>
                                    <div className="geo-empty-note">数据口径：{CALIBER_TEXT}</div>
                                </div>
                            ) : visiblePoints.map((point) => {
                                const isActive = String(point.id) === String(activeId);
                                const color = RISK_COLORS[point.risk_level] ?? '#6B7280';
                                const time = formatPointTime(point.time);
                                return (
                                    <div
                                        key={point.id}
                                        className={`event-row geo-event-row${isActive ? ' is-active' : ''}`}
                                        onClick={() => { setActiveId(point.id); navigate(`/events/${point.id}`); }}
                                        title="点击查看事件详情"
                                        style={{ borderLeft: isActive ? `3px solid ${color}` : '3px solid transparent', cursor: 'pointer' }}
                                    >
                                        <PointThumb src={point.image_url} alt={point.category || '类别示意图'} />
                                        <div className="geo-event-body">
                                            <div className="feed-row">
                                                <span className="feed-title" title={point.title}>{shortTitle(point.title)}</span>
                                                <span className="risk-chip" style={{ color, background: `${color}1A` }}>
                                                    {RISK_LABELS[point.risk_level] ?? point.risk_level}
                                                </span>
                                            </div>
                                            <div className="geo-event-tags">
                                                {point.category && <span className="category-chip">{point.category}</span>}
                                                <span className={`geo-scope-tag${point.scope === 'overseas' ? ' is-overseas' : ''}`}>
                                                    {scopeLabel(point)}
                                                </span>
                                                {time && <span className="geo-time">{time}</span>}
                                            </div>
                                            <div className="feed-meta">
                                                <span>{point.location || '位置未标注'}</span>
                                                <span>热度 {Number(point.heat_score ?? 0).toFixed(1)}</span>
                                                <span>文章 {point.article_count ?? 0}</span>
                                            </div>
                                            <button
                                                className="geo-event-link"
                                                onClick={(e) => { e.stopPropagation(); setActiveId(point.id); }}
                                            >
                                                在地图中定位 <ArrowRight size={12} strokeWidth={2} />
                                            </button>
                                        </div>
                                    </div>
                                );
                            })}
                        </div>
                    </div>
                </div>

                {/* ── 态势动态推演：降水云式时间桶演进 ── */}
                <EvolutionPlayback />
            </div>
        </Layout>
    );
}
