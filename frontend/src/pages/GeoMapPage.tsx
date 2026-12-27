import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Layout } from '../components/Layout';
import { StreamStatus } from '../components/StreamStatus';
import type { StreamMode } from '../components/StreamStatus';
import { GeoMap, RISK_COLORS, RISK_LABELS } from '../components/GeoMap';
import type { GeoPoint } from '../components/GeoMap';
import { EvolutionPlayback } from '../components/EvolutionPlayback';
import apiClient from '../api/client';
import { Activity, RefreshCw, ArrowRight, Layers } from 'lucide-react';

interface GeoSummary { total: number; provinces: number; high_risk: number }
interface GeoResponse {
    success: boolean;
    data?: { points?: GeoPoint[]; summary?: Partial<GeoSummary> };
}

const EMPTY_SUMMARY: GeoSummary = { total: 0, provinces: 0, high_risk: 0 };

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

export default function GeoMapPage() {
    const navigate = useNavigate();
    const [points, setPoints] = useState<GeoPoint[]>([]);
    const [summary, setSummary] = useState<GeoSummary>(EMPTY_SUMMARY);
    const [activeId, setActiveId] = useState<number | string | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');
    const [updatedAt, setUpdatedAt] = useState('');
    const [refreshMs, setRefreshMs] = useState(30_000);
    const inFlight = useRef(false);

    // SSE 快照进入实时态时把 30 秒刷新加速到实时间隔，回到 polling 恢复
    const handleModeChange = useCallback((mode: StreamMode, intervalSeconds: number) => {
        setRefreshMs(mode === 'realtime'
            ? Math.min(5_000, Math.max(2_000, intervalSeconds * 1_000))
            : 30_000);
    }, []);

    const fetchData = useCallback(async () => {
        if (inFlight.current) return;
        inFlight.current = true;
        try {
            const res = await apiClient.get<GeoResponse>('/api/analysis/geo');
            const payload = res.data?.data;
            if (!res.data?.success || !payload) {
                setPoints([]);
                setSummary(EMPTY_SUMMARY);
                setError('地理数据返回异常，已切换为空态展示');
                return;
            }
            const list = Array.isArray(payload.points) ? payload.points : [];
            setPoints(list);
            setSummary({
                total: payload.summary?.total ?? list.length,
                provinces: payload.summary?.provinces ?? new Set(list.map((p) => p.location).filter(Boolean)).size,
                high_risk: payload.summary?.high_risk ?? list.filter((p) => p.risk_level === 'critical' || p.risk_level === 'high').length,
            });
            setError('');
            setUpdatedAt(new Date().toLocaleTimeString('zh-CN', { hour12: false }));
        } catch {
            // 接口不可用时降级为空态，避免页面白屏
            setPoints([]);
            setSummary(EMPTY_SUMMARY);
            setError('地理数据加载失败，已切换为空态展示，请稍后重试');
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

    const active = points.find((point) => String(point.id) === String(activeId)) ?? null;
    const sortedPoints = [...points].sort((a, b) => (Number(b.heat_score) || 0) - (Number(a.heat_score) || 0));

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

                {/* ── 关键指标：紧凑 KPI 条 ── */}
                <div className="kpi-strip is-triple">
                    <KpiItem label="地理标注事件" value={summary.total} hint="已完成经纬度落点" tone="accent" />
                    <KpiItem label="覆盖省级区域" value={summary.provinces} hint="事件涉及的地区数量" />
                    <KpiItem label="高风险事件" value={summary.high_risk} hint="重大与高风险合计" tone="alert" />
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
                        <div className="panel-header">
                            <h3 className="panel-title"><Activity size={16} strokeWidth={2} />中国行政区划 · 事件分布</h3>
                            <span className="map-layer-hint"><Layers size={13} strokeWidth={1.8} />图层切换：行政轮廓 / 卫星影像 / 地形晕渲（地图右上角控件）</span>
                            <span className="panel-subtitle">
                                {updatedAt ? `更新于 ${updatedAt} · 每 ${refreshMs / 1_000} 秒自动刷新` : `每 ${refreshMs / 1_000} 秒自动刷新`}
                            </span>
                        </div>
                        {loading ? (
                            <div className="loading-center"><div className="spinner" /><span>加载中…</span></div>
                        ) : (
                            <>
                                <div className="panel-body flush">
                                    <GeoMap points={points} height={520} activeId={activeId} onSelect={(p) => setActiveId(p.id)} />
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
                                            <button
                                                className="btn btn-outline btn-sm"
                                                style={{ flexShrink: 0 }}
                                                onClick={() => navigate(`/events/${active.id}`)}
                                            >
                                                查看事件详情 →
                                            </button>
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
                            <span className="panel-subtitle">共 {sortedPoints.length} 条</span>
                        </div>
                        <div className="event-scroll">
                            {sortedPoints.length === 0 ? (
                                <div className="empty-hint">暂无地理标注事件</div>
                            ) : sortedPoints.map((point) => {
                                const isActive = String(point.id) === String(activeId);
                                const color = RISK_COLORS[point.risk_level] ?? '#6B7280';
                                return (
                                    <div
                                        key={point.id}
                                        className={`event-row${isActive ? ' is-active' : ''}`}
                                        onClick={() => setActiveId(point.id)}
                                        style={{ borderLeft: isActive ? `3px solid ${color}` : '3px solid transparent' }}
                                    >
                                        <div className="feed-row">
                                            <span className="feed-title" title={point.title}>{point.title}</span>
                                            <span className="risk-chip" style={{ color, background: `${color}1A` }}>
                                                {RISK_LABELS[point.risk_level] ?? point.risk_level}
                                            </span>
                                        </div>
                                        <div className="feed-meta">
                                            <span>{point.location || '位置未标注'}</span>
                                            <span>热度 {Number(point.heat_score ?? 0).toFixed(1)}</span>
                                            <span>文章 {point.article_count ?? 0}</span>
                                        </div>
                                        <button
                                            className="link-btn"
                                            style={{ marginTop: 8, border: 'none', padding: 0, display: 'flex', alignItems: 'center', gap: 4 }}
                                            onClick={(e) => { e.stopPropagation(); navigate(`/events/${point.id}`); }}
                                        >
                                            查看事件详情 <ArrowRight size={12} strokeWidth={2} />
                                        </button>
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
