import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Layout } from '../components/Layout';
import { GeoMap } from '../components/GeoMap';
import type { GeoPoint } from '../components/GeoMap';
import { StreamStatus } from '../components/StreamStatus';
import type { StreamMode } from '../components/StreamStatus';
import { api } from '../api/client';
import type { StatsResponse, CrawlerStatusResponse } from '../api/client';
import { useAuthStore } from '../store/auth';
import {
    Globe, Clock, TrendingUp, Cpu, Search, Activity, AlertTriangle,
    Map as MapIcon, Radio, Database, ShieldCheck, Layers, Info, RefreshCw
} from 'lucide-react';
import {
    XAxis, YAxis, Tooltip, ResponsiveContainer,
    BarChart, Bar, Cell, CartesianGrid,
    PieChart, Pie
} from 'recharts';
import apiClient from '../api/client';
import { formatDateTimeInBeijing } from '../utils/datetime';

const PLATFORM_COLORS: Record<string, string> = {
    '微博': '#0F172A',
    '抖音': '#334155',
    '小红书': '#475569',
};

// 平台分布与关键词排行均来自 /api/stats 的真实计数
function buildTrendData(stats: StatsResponse) {
    const platforms = Object.keys(stats.platform_counts);
    return platforms.map((p) => ({
        platform: p,
        count: stats.platform_counts[p],
    }));
}

function buildKeywordData(stats: StatsResponse) {
    return Object.entries(stats.keyword_counts)
        .sort((a, b) => b[1] - a[1])
        .slice(0, 8)
        .map(([kw, count]) => ({ kw, count }));
}

const CustomTooltip = ({ active, payload, label }: {
    active?: boolean; payload?: { value: number; name: string }[]; label?: string;
}) => {
    if (!active || !payload?.length) return null;
    return (
        <div style={{
            backgroundColor: '#fff',
            border: '1px solid #E5E7EB',
            borderRadius: '2px',
            padding: '8px 12px',
            boxShadow: '0 4px 6px -1px rgba(0, 0, 0, 0.05)'
        }}>
            <div style={{ fontSize: '11px', color: '#6B7280', marginBottom: 4 }}>{label}</div>
            {payload.map((p) => (
                <div key={p.name} style={{ fontSize: '12px', fontWeight: 500, color: '#111827' }}>
                    {p.name}: <strong>{p.value}</strong>
                </div>
            ))}
        </div>
    );
};

// 热点监控状态（/api/monitor/status），接口不可用时静默降级
interface MonitorStatus {
    enabled: boolean;
    running: boolean;
    interval_minutes: number;
    threshold: number;
    last_check: string | null;
    last_error: string | null;
    hits: unknown[];
    triggers: unknown[];
}

// 采集吞吐与数据源健康指标（/api/crawler/metrics），字段缺失时按 0 / 空态处理
interface MetricsSummary {
    requests?: number;
    items?: number;
    articles_saved?: number;
    duplicates_skipped?: number;
    success_rate?: number;
    avg_ms?: number;
    tasks?: number;
}
interface MetricsSource {
    name: string;
    requests?: number;
    success?: number;
    items?: number;
    avg_ms?: number;
    success_rate?: number;
    last_error?: string;
}
interface CrawlerMetrics {
    summary?: MetricsSummary;
    sources?: MetricsSource[];
    recent_jobs?: unknown[];
    pool?: { active?: number; max_workers?: number; queued?: number };
}

function num(value: number | undefined) {
    return Number(value ?? 0).toLocaleString();
}

function successRate(source: MetricsSource) {
    if (typeof source.success_rate === 'number') return source.success_rate;
    const requests = Number(source.requests ?? 0);
    return requests > 0 ? (Number(source.success ?? 0) / requests) * 100 : 0;
}

// /api/analysis/geo?scope=global&limit=1000 的 summary 真实口径
interface GeoSummary {
    total?: number;
    domestic?: number;
    overseas?: number;
    provinces?: number;
    high_risk?: number;
    events_scanned?: number;
    events_total?: number;
    points_available?: number;
}

// /api/events 的真实事件条目：简短中文标题、7 类重分类与 Wikimedia 类别示意图
interface FeedEvent {
    id: number | string;
    title?: string;
    summary?: string;
    category?: string | null;
    image_url?: string | null;
    risk_level?: string;
    heat_score?: number;
    article_count?: number;
    last_seen_at?: string;
    created_at?: string;
}

// 类别示意图加载失败时直接隐藏图片，不留破图占位
function EventThumb({ src, alt }: { src?: string | null; alt: string }) {
    const [failed, setFailed] = useState(false);
    useEffect(() => { setFailed(false); }, [src]);
    if (!src || failed) return null;
    return (
        <div className="feed-thumb">
            <img src={src} alt={alt} loading="lazy" onError={() => setFailed(true)} />
        </div>
    );
}

function MiniField({ label, value }: { label: string; value: string }) {
    return (
        <div>
            <div className="mini-label">{label}</div>
            <div className="mini-value">{value}</div>
        </div>
    );
}

function OverviewCell({ label, value, hint }: { label: string; value: string; hint: string }) {
    return (
        <div className="overview-cell">
            <div className="overview-label">{label}</div>
            <div className="overview-value">{value}</div>
            <div className="overview-hint">{hint}</div>
        </div>
    );
}

function KpiItem({ label, value, hint, tone }: {
    label: string; value: string | number; hint: string; tone?: 'alert' | 'accent';
}) {
    return (
        <div className={`kpi-item${tone ? ` is-${tone}` : ''}`}>
            <div className="kpi-label">{label}</div>
            <div className="kpi-value">{typeof value === 'number' ? value.toLocaleString() : value}</div>
            <div className="kpi-hint">{hint}</div>
        </div>
    );
}

function riskChip(level: string) {
    const map: Record<string, { label: string; background: string; color: string }> = {
        critical: { label: '重大', background: '#FEE2E2', color: '#991B1B' },
        high: { label: '高风险', background: '#FED7AA', color: '#9A3412' },
        medium: { label: '中风险', background: '#FEF3C7', color: '#92400E' },
        low: { label: '低风险', background: '#D1FAE5', color: '#065F46' },
    };
    return map[level] ?? { label: level, background: '#F3F4F6', color: '#6B7280' };
}

export default function Dashboard() {
    const { role } = useAuthStore();
    const navigate = useNavigate();
    const [stats, setStats] = useState<StatsResponse | null>(null);
    const [crawlerStatus, setCrawlerStatus] = useState<CrawlerStatusResponse | null>(null);
    const [eventStats, setEventStats] = useState<any>(null);
    const [warningStats, setWarningStats] = useState<any>(null);
    const [recentEvents, setRecentEvents] = useState<FeedEvent[]>([]);
    const [geoPoints, setGeoPoints] = useState<GeoPoint[]>([]);
    const [geoSummary, setGeoSummary] = useState<GeoSummary | null>(null);
    const [monitorStatus, setMonitorStatus] = useState<MonitorStatus | null>(null);
    const [metrics, setMetrics] = useState<CrawlerMetrics | null>(null);
    const [loading, setLoading] = useState(true);
    const [triggerKw, setTriggerKw] = useState('');
    const [triggerPlatform, setTriggerPlatform] = useState('all');
    const [triggering, setTriggering] = useState(false);
    // 一键更新：把「巡检热榜 + 同步公开源」两步合成一次点击，省去手工调接口
    const [updating, setUpdating] = useState(false);
    const [updateMsg, setUpdateMsg] = useState('');
    // 高热事件出现时由数据流状态条把 30 秒刷新加速到实时间隔，回落后恢复
    const [refreshMs, setRefreshMs] = useState(30_000);
    const [streamMode, setStreamMode] = useState<StreamMode>('polling');
    const inFlight = useRef(false);

    const handleModeChange = useCallback((mode: StreamMode, intervalSeconds: number) => {
        setStreamMode(mode);
        setRefreshMs(mode === 'realtime'
            ? Math.min(5_000, Math.max(2_000, intervalSeconds * 1_000))
            : 30_000);
    }, []);

    const fetchData = useCallback(async () => {
        // 实时态 3 秒刷新时避免上一轮请求未结束就叠加下一轮
        if (inFlight.current) return;
        inFlight.current = true;
        try {
            const [sRes, cRes, eRes, wRes, eventsRes, geoRes, monitorRes, metricsRes] = await Promise.all([
                api.getStats(),
                api.getCrawlerStatus(),
                apiClient.get('/api/events/statistics').catch(() => ({ data: { success: false } })),
                apiClient.get('/api/warnings/statistics').catch(() => ({ data: { success: false } })),
                // 兼容 skip/limit 与 page/page_size 两种参数形态，返回均为 data.items
                apiClient.get('/api/events', { params: { page: 1, page_size: 6, skip: 0, limit: 6 } })
                    .catch(() => ({ data: { success: false } })),
                apiClient.get('/api/analysis/geo?scope=global&limit=1000').catch(() => ({ data: { success: false } })),
                apiClient.get('/api/monitor/status').catch(() => ({ data: { success: false } })),
                apiClient.get('/api/crawler/metrics').catch(() => ({ data: { success: false } })),
            ]);
            setStats(sRes.data);
            setCrawlerStatus(cRes.data);
            if (eRes.data.success) setEventStats(eRes.data.data);
            if (wRes.data.success) setWarningStats(wRes.data.data);
            if (eventsRes.data.success && Array.isArray(eventsRes.data.data?.items)) {
                setRecentEvents(eventsRes.data.data.items as FeedEvent[]);
            }
            setGeoPoints(geoRes.data.success && Array.isArray(geoRes.data.data?.points)
                ? geoRes.data.data.points as GeoPoint[] : []);
            setGeoSummary(geoRes.data.success && geoRes.data.data?.summary
                ? geoRes.data.data.summary as GeoSummary : null);
            setMonitorStatus(monitorRes.data.success && monitorRes.data.data
                ? monitorRes.data.data as MonitorStatus : null);
            setMetrics(metricsRes.data.success && metricsRes.data.data
                ? metricsRes.data.data as CrawlerMetrics : null);
        } catch {
            // silently
        } finally {
            inFlight.current = false;
            setLoading(false);
        }
    }, []);

    useEffect(() => {
        fetchData();
        const timer = setInterval(fetchData, refreshMs);
        return () => clearInterval(timer);
    }, [fetchData, refreshMs]);

    const handleTrigger = async () => {
        if (!triggerKw.trim()) return;
        setTriggering(true);
        try {
            await api.triggerCrawler({ keyword: triggerKw, platform: triggerPlatform, max_results: 20 });
            fetchData();
        } catch (e: unknown) {
            void (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
        } finally {
            setTriggering(false);
        }
    };

    const handleOneClickUpdate = async () => {
        if (updating) return;
        setUpdating(true);
        setUpdateMsg('正在巡检热榜并同步公开源…');
        try {
            const checkRes = await apiClient.post('/api/monitor/check');
            const syncRes = await apiClient.post('/api/crawler/public-sync', {});
            const check = checkRes.data?.data ?? {};
            const sync = syncRes.data?.data ?? {};
            if (sync.skipped) {
                setUpdateMsg('同步进行中，热榜已巡检；稍后数据会自动刷新');
            } else {
                setUpdateMsg(`已巡检 ${Number(check.topics ?? 0)} 个热搜话题，入库 ${Number(sync.saved ?? 0)} 条真实内容`);
            }
            fetchData();
        } catch {
            setUpdateMsg('一键更新暂不可用，请稍后重试');
        } finally {
            setUpdating(false);
        }
    };

    if (loading) {
        return (
            <Layout>
                <div className="loading-center"><div className="spinner" /><span>加载中…</span></div>
            </Layout>
        );
    }

    const platformData = stats ? buildTrendData(stats) : [];
    const keywordData = stats ? buildKeywordData(stats) : [];
    const summary = metrics?.summary;
    const sources = Array.isArray(metrics?.sources) ? metrics?.sources ?? [] : [];
    // 接口失败、返回空结构或真实计数全为 0 时，统一显示空态而非演示数字
    const hasMetrics = !!summary && (Number(summary.requests ?? 0) > 0 || sources.length > 0);

    return (
        <Layout>
            <div className="page-inner">
                {/* ── 驾驶舱标题 ── */}
                <div className="page-heading">
                    <div>
                        <div className="panel-kicker">V3.0 事件驾驶舱</div>
                        <h1>灾害应急管理决策平台</h1>
                        <p>多源异构数据采集 · 智能可信度量化 · 地理叙事构建 · 分级响应决策</p>
                    </div>
                    <div className="dash-heading-actions">
                        <button className="btn btn-outline" disabled={updating} onClick={handleOneClickUpdate}
                            title="一次点击完成热榜巡检与公开源同步" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                            <RefreshCw size={14} strokeWidth={1.8} />{updating ? '更新中…' : '一键更新数据'}
                        </button>
                        <span className="panel-subtitle">
                            {updateMsg || <>
                                {streamMode === 'realtime' && <span className="stream-live-dot" style={{ marginRight: 8, verticalAlign: 'middle' }} />}
                                数据每 {refreshMs / 1_000} 秒自动同步{streamMode === 'realtime' ? ' · 实时态' : ''}
                            </>}
                        </span>
                    </div>
                </div>

                {/* ── ① 顶部 KPI 条：核心指标紧凑横向排列 ── */}
                <div className="kpi-strip">
                    <KpiItem label="事件总数" value={eventStats?.total ?? 0} hint={`今日 +${eventStats?.today ?? 0}`} />
                    <KpiItem label="高风险事件" value={eventStats?.high_risk ?? 0} hint="需重点关注" tone="alert" />
                    <KpiItem label="活跃事件" value={eventStats?.active ?? 0} hint="监控中" />
                    <KpiItem label="待处置预警" value={warningStats?.new ?? 0} hint={`处理中 ${warningStats?.handling ?? 0}`} tone="alert" />
                    <KpiItem label="总文章数" value={stats?.total_articles ?? 0} hint={`AI 通过 ${stats?.ai_passed ?? 0}`} />
                    <KpiItem label="24小时新增" value={stats?.recent_24h ?? 0} hint="实时监测" tone="accent" />
                </div>

                {/* ── ② 数据流实时监控条：SSE 快照，高热超阈值自动转实时更新 ── */}
                <div className="stream-slot">
                    <StreamStatus onModeChange={handleModeChange} />
                </div>

                {/* ── ③ 主驾驶舱：左侧大幅态势地图，右侧实时事件流与监控状态 ── */}
                <div className="cockpit-grid">
                    <div className="panel cockpit-main cockpit-map">
                        <div className="panel-header">
                            <h3 className="panel-title"><MapIcon size={16} strokeWidth={2} />全局态势地图</h3>
                            <span className="map-layer-hint"><Layers size={13} strokeWidth={1.8} />视图 / 图层切换：地图右上角控件；右侧按钮或 Ctrl/⌘ + 滚轮缩放</span>
                            <button className="link-btn" onClick={() => navigate('/map')}>查看大图 →</button>
                        </div>
                        <div className="geo-caliber geo-map-caliber">
                            <Info size={13} strokeWidth={1.8} />
                            <span>
                                地理标注事件 <strong>{geoSummary ? Number(geoSummary.total ?? 0).toLocaleString() : '—'}</strong>
                                {geoSummary
                                    ? ` · 全库扫描 ${Number(geoSummary.events_scanned ?? 0).toLocaleString()} 个事件，有真实落点 ${Number(geoSummary.points_available ?? geoSummary.total ?? 0).toLocaleString()} 个`
                                    : ' · 扫描口径随接口返回'}
                                ；落点只来自真实经纬度或中文地名，境内/境外按真实省级边界判定，未标注不造点。
                            </span>
                        </div>
                        <div className="panel-body flush">
                            <GeoMap
                                points={geoPoints}
                                height={420}
                                showLegend
                                scope="global"
                                onSelect={(point) => navigate(`/events/${point.id}`)}
                            />
                        </div>
                    </div>

                    <div className="cockpit-side">
                        {/* 实时事件流 */}
                        <div className="panel">
                            <div className="panel-header">
                                <h3 className="panel-title"><Activity size={16} strokeWidth={2} />实时事件流</h3>
                                <button className="link-btn" onClick={() => navigate('/events')}>查看全部 →</button>
                            </div>
                            {recentEvents.length > 0 ? (
                                <div className="feed-list event-feed-list">
                                    {recentEvents.map((event) => {
                                        const chip = riskChip(event.risk_level ?? '');
                                        return (
                                            <div
                                                key={event.id}
                                                className="feed-item feed-card"
                                                onClick={() => navigate(`/events/${event.id}`)}
                                            >
                                                <EventThumb src={event.image_url} alt={event.category || '类别示意图'} />
                                                <div className="feed-card-body">
                                                    <div className="feed-row">
                                                        <span className="feed-title" title={event.title}>{event.title || `事件 ${event.id}`}</span>
                                                        <span className="risk-chip" style={{ background: chip.background, color: chip.color }}>
                                                            {chip.label}
                                                        </span>
                                                    </div>
                                                    {event.summary && (
                                                        <div className="feed-summary">
                                                            {event.summary.length > 60 ? event.summary.substring(0, 60) + '…' : event.summary}
                                                        </div>
                                                    )}
                                                    <div className="feed-card-tags">
                                                        {event.category && <span className="category-chip">{event.category}</span>}
                                                        <span>热度 {Number(event.heat_score ?? 0).toFixed(1)}</span>
                                                        <span>文章 {Number(event.article_count ?? 0).toLocaleString()}</span>
                                                    </div>
                                                    <div className="feed-meta">
                                                        <span>{formatDateTimeInBeijing(event.last_seen_at || event.created_at)}</span>
                                                    </div>
                                                </div>
                                            </div>
                                        );
                                    })}
                                </div>
                            ) : (
                                <div className="empty-hint">暂无事件动态</div>
                            )}
                        </div>

                        {/* 热点监控状态 */}
                        <div className="panel">
                            <div className="panel-header">
                                <h3 className="panel-title"><Radio size={16} strokeWidth={2} />热点监控状态</h3>
                                <span className={`tag ${monitorStatus?.enabled ? 'tag-ok' : 'tag-off'}`}>
                                    {monitorStatus?.enabled ? '已启用' : '未启用'}
                                </span>
                            </div>
                            {monitorStatus ? (
                                <div className="panel-body">
                                    <div className="mini-grid">
                                        <MiniField label="运行状态" value={monitorStatus.running ? '巡检中' : '空闲'} />
                                        <MiniField label="巡检间隔" value={`${monitorStatus.interval_minutes ?? 0} 分钟`} />
                                        <MiniField label="触发阈值" value={`${monitorStatus.threshold ?? 0}`} />
                                        <MiniField label="命中 / 触发" value={`${monitorStatus.hits?.length ?? 0} / ${monitorStatus.triggers?.length ?? 0}`} />
                                        <MiniField
                                            label="最近巡检"
                                            value={monitorStatus.last_check ? formatDateTimeInBeijing(monitorStatus.last_check) : '暂无记录'}
                                        />
                                        <MiniField label="阈值触发" value={monitorStatus.enabled && monitorStatus.running ? '持续监测中' : '暂未启动'} />
                                        {monitorStatus.last_error && (
                                            <div className="mini-error">最近异常：{monitorStatus.last_error}</div>
                                        )}
                                    </div>
                                </div>
                            ) : (
                                <div className="empty-hint">监控状态暂不可用</div>
                            )}
                        </div>

                        {/* 数据源健康度概览 */}
                        <div className="panel">
                            <div className="panel-header">
                                <h3 className="panel-title"><ShieldCheck size={16} strokeWidth={2} />数据源健康度</h3>
                                <span className="panel-subtitle">近 60 分钟真实采集</span>
                            </div>
                            {hasMetrics ? (
                                <div className="panel-body">
                                    <div className="mini-grid">
                                        <MiniField label="请求数" value={num(summary?.requests)} />
                                        <MiniField label="成功率" value={`${Number(summary?.success_rate ?? 0).toFixed(1)}%`} />
                                        <MiniField label="平均耗时" value={`${Number(summary?.avg_ms ?? 0).toFixed(1)} ms`} />
                                        <MiniField label="入库文章" value={num(summary?.articles_saved)} />
                                        <MiniField label="去重丢弃" value={num(summary?.duplicates_skipped)} />
                                        <MiniField
                                            label="并发 / 排队"
                                            value={`${num(metrics?.pool?.active)} / ${num(metrics?.pool?.queued)}`}
                                        />
                                    </div>
                                </div>
                            ) : (
                                <div className="empty-hint">暂无采集指标</div>
                            )}
                        </div>
                    </div>
                </div>

                {/* ── ④ 概览与图表栅格：真实接口计数 + 2×2 分布图 ── */}
                <div className="section-label">态势概览 · 真实接口计数</div>
                <div className="overview-grid">
                    <OverviewCell
                        label="源头覆盖"
                        value={stats ? Object.keys(stats.platform_counts ?? {}).length.toLocaleString() : '—'}
                        hint="/api/admin/stats 平台数"
                    />
                    <OverviewCell
                        label="关键词话题"
                        value={stats ? Object.keys(stats.keyword_counts ?? {}).length.toLocaleString() : '—'}
                        hint="/api/admin/stats 关键词数"
                    />
                    <OverviewCell
                        label="AI 通过率"
                        value={stats && stats.total_articles > 0
                            ? `${((stats.ai_passed / stats.total_articles) * 100).toFixed(1)}%`
                            : '—'}
                        hint="真实入库文章与 AI 通过量"
                    />
                    <OverviewCell
                        label="24 小时新增"
                        value={stats ? stats.recent_24h.toLocaleString() : '—'}
                        hint="/api/admin/stats 近 24 小时"
                    />
                </div>

                <div className="section-label">数据研判 · 分布与趋势图表栅格</div>
                <div className="chart-grid">
                    {/* 风险等级分布 */}
                    <div className="panel">
                        <div className="panel-header">
                            <h3 className="panel-title"><AlertTriangle size={16} strokeWidth={2} />风险等级分布</h3>
                        </div>
                        <div className="panel-body">
                            {eventStats?.risk_distribution ? (
                                <div className="chart-box">
                                    <ResponsiveContainer width="100%" height="100%">
                                        <PieChart>
                                            <Pie
                                                data={Object.entries(eventStats.risk_distribution).map(([level, count]) => ({
                                                    name: level === 'critical' ? '重大风险' : level === 'high' ? '高风险' : level === 'medium' ? '中风险' : '低风险',
                                                    value: count,
                                                    fill: level === 'critical' ? '#DC2626' : level === 'high' ? '#F59E0B' : level === 'medium' ? '#FBBF24' : '#10B981'
                                                }))}
                                                cx="50%"
                                                cy="50%"
                                                labelLine={false}
                                                label={({ name, percent }) => `${name} ${(percent * 100).toFixed(0)}%`}
                                                outerRadius={90}
                                                dataKey="value"
                                            />
                                            <Tooltip />
                                        </PieChart>
                                    </ResponsiveContainer>
                                </div>
                            ) : (
                                <div className="chart-empty">暂无数据</div>
                            )}
                        </div>
                    </div>

                    {/* 源头分布 */}
                    <div className="panel">
                        <div className="panel-header">
                            <h3 className="panel-title"><Globe size={16} strokeWidth={2} />源头分布</h3>
                        </div>
                        <div className="panel-body">
                            {platformData.length > 0 ? (
                                <div className="chart-box">
                                    <ResponsiveContainer width="100%" height="100%">
                                        <BarChart data={platformData} layout="vertical" margin={{ top: 0, right: 0, left: 0, bottom: 0 }}>
                                            <CartesianGrid strokeDasharray="3 3" stroke="#F3F4F6" horizontal vertical={false} />
                                            <XAxis type="number" hide />
                                            <YAxis type="category" dataKey="platform" stroke="#6B7280" fontSize={11} tickLine={false} axisLine={false} width={50} />
                                            <Tooltip content={<CustomTooltip />} cursor={{ fill: '#F9FAFB' }} />
                                            <Bar dataKey="count" radius={[0, 2, 2, 0]} barSize={24} name="数量">
                                                {platformData.map((entry, index) => (
                                                    <Cell key={`cell-${index}`} fill={PLATFORM_COLORS[entry.platform] ?? '#0F172A'} />
                                                ))}
                                            </Bar>
                                        </BarChart>
                                    </ResponsiveContainer>
                                </div>
                            ) : (
                                <div className="chart-empty">暂无数据</div>
                            )}
                        </div>
                    </div>

                    {/* 关键词趋势 */}
                    <div className="panel">
                        <div className="panel-header">
                            <h3 className="panel-title"><TrendingUp size={16} strokeWidth={2} />关键词趋势</h3>
                        </div>
                        <div className="panel-body">
                            {keywordData.length > 0 ? (
                                <div className="chart-box">
                                    <ResponsiveContainer width="100%" height="100%">
                                        <BarChart data={keywordData} layout="vertical" margin={{ top: 0, right: 0, left: 0, bottom: 0 }}>
                                            <CartesianGrid strokeDasharray="3 3" stroke="#F3F4F6" horizontal vertical={false} />
                                            <XAxis type="number" hide />
                                            <YAxis type="category" dataKey="kw" stroke="#6B7280" fontSize={11} tickLine={false} axisLine={false} width={60} />
                                            <Tooltip content={<CustomTooltip />} cursor={{ fill: '#F9FAFB' }} />
                                            <Bar dataKey="count" fill="#0F172A" radius={[0, 2, 2, 0]} barSize={24} name="数量" />
                                        </BarChart>
                                    </ResponsiveContainer>
                                </div>
                            ) : (
                                <div className="chart-empty">暂无数据</div>
                            )}
                        </div>
                    </div>

                    {/* 热点监控 / 平台对比 */}
                    <div className="panel">
                        <div className="panel-header">
                            <h3 className="panel-title"><Clock size={16} strokeWidth={2} />热点监控 · 平台对比</h3>
                            <span className={`tag ${monitorStatus?.enabled ? 'tag-ok' : 'tag-off'}`}>
                                {monitorStatus?.enabled ? '监控已启用' : '监控未启用'}
                            </span>
                        </div>
                        <div className="panel-body">
                            {platformData.length > 0 ? (
                                <div className="chart-box">
                                    <ResponsiveContainer width="100%" height="100%">
                                        <BarChart data={platformData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                                            <CartesianGrid strokeDasharray="3 3" stroke="#F3F4F6" vertical={false} />
                                            <XAxis dataKey="platform" stroke="#6B7280" fontSize={11} tickLine={false} axisLine={false} />
                                            <YAxis hide />
                                            <Tooltip content={<CustomTooltip />} cursor={{ fill: '#F9FAFB' }} />
                                            <Bar dataKey="count" fill="#3B82F6" radius={[2, 2, 0, 0]} barSize={36} name="数量" />
                                        </BarChart>
                                    </ResponsiveContainer>
                                </div>
                            ) : (
                                <div className="chart-empty">暂无数据</div>
                            )}
                            <div className="feed-meta" style={{ marginTop: 12 }}>
                                <span>巡检间隔 {monitorStatus?.interval_minutes ?? 0} 分钟</span>
                                <span>命中 {monitorStatus?.hits?.length ?? 0} / 触发 {monitorStatus?.triggers?.length ?? 0}</span>
                                <span>{monitorStatus?.last_check ? `最近巡检 ${formatDateTimeInBeijing(monitorStatus.last_check)}` : '暂无巡检记录'}</span>
                            </div>
                        </div>
                    </div>
                </div>

                {/* ── ⑤ 真实采集指标表 ── */}
                <div className="section-label">真实采集指标 · 数据源明细</div>
                <div className="panel">
                    <div className="panel-header">
                        <h3 className="panel-title"><Database size={16} strokeWidth={2} />采集指标明细</h3>
                        <span className="panel-subtitle">GET /api/crawler/metrics</span>
                    </div>
                    {hasMetrics ? (
                        <>
                            <div className="metrics-summary">
                                <span>请求数 <strong>{num(summary?.requests)}</strong></span>
                                <span>成功率 <strong>{Number(summary?.success_rate ?? 0).toFixed(1)}%</strong></span>
                                <span>平均耗时 <strong>{Number(summary?.avg_ms ?? 0).toFixed(1)} ms</strong></span>
                                <span>解析条目 <strong>{num(summary?.items)}</strong></span>
                                <span>去重丢弃 <strong>{num(summary?.duplicates_skipped)}</strong></span>
                                <span>并发 <strong>{num(metrics?.pool?.active)} / {num(metrics?.pool?.max_workers)}</strong></span>
                            </div>
                            {sources.length > 0 ? (
                                <div className="metrics-wrap">
                                    <table className="metrics-table">
                                        <thead>
                                            <tr>
                                                <th>数据源</th>
                                                <th>请求数</th>
                                                <th>成功</th>
                                                <th>成功率</th>
                                                <th>解析条目</th>
                                                <th>平均耗时</th>
                                                <th>最近错误</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            {sources.map((source) => (
                                                <tr key={source.name}>
                                                    <td>{source.name}</td>
                                                    <td className="num">{num(source.requests)}</td>
                                                    <td className="num">{num(source.success)}</td>
                                                    <td className="num">{successRate(source).toFixed(1)}%</td>
                                                    <td className="num">{num(source.items)}</td>
                                                    <td className="num">{Number(source.avg_ms ?? 0).toFixed(1)} ms</td>
                                                    <td className="error">{source.last_error || '—'}</td>
                                                </tr>
                                            ))}
                                        </tbody>
                                    </table>
                                </div>
                            ) : (
                                <div className="empty-hint">暂无数据源级指标</div>
                            )}
                        </>
                    ) : (
                        <div className="empty-hint">暂无采集指标</div>
                    )}
                </div>

                {/* ── 采集控制（仅管理员） ── */}
                {role === 'admin' && (
                    <div className="crawler-control" style={{ display: 'flex', flexDirection: 'column', marginTop: 24 }}>
                        <div style={{ display: 'flex', alignItems: 'center' }}>
                            <div className="crawler-header">
                                <Cpu className="crawler-header-icon" />
                                <span className="crawler-header-title">执行核心</span>
                            </div>
                            <div className="crawler-input-area">
                                <Search className="crawler-input-icon" />
                                <input
                                    className="crawler-input"
                                    placeholder="输入深度提取参数（例：目标：实体A）..."
                                    value={triggerKw}
                                    onChange={(e) => setTriggerKw(e.target.value)}
                                    onKeyDown={(e) => e.key === 'Enter' && handleTrigger()}
                                />
                            </div>
                            <div className="crawler-select-wrapper">
                                <select
                                    className="crawler-select"
                                    value={triggerPlatform}
                                    onChange={(e) => setTriggerPlatform(e.target.value)}
                                >
                                    <option value="all">源头：全部</option>
                                    <option value="微博">源头：微博</option>
                                    <option value="抖音">源头：抖音</option>
                                    <option value="小红书">源头：小红书</option>
                                </select>
                            </div>
                            <button
                                className="crawler-button"
                                onClick={handleTrigger}
                                disabled={triggering || !triggerKw.trim() || crawlerStatus?.running}
                            >
                                {triggering ? (
                                    <>
                                        <svg className="spinner" style={{ width: 16, height: 16 }} xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
                                            <circle style={{ opacity: 0.25 }} cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
                                            <path style={{ opacity: 0.75 }} fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
                                        </svg>
                                        执行中
                                    </>
                                ) : (
                                    '强制运行'
                                )}
                            </button>
                        </div>
                    </div>
                )}
            </div>
        </Layout>
    );
}
