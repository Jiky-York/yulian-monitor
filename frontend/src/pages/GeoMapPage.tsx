import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Layout } from '../components/Layout';
import { GeoMap, RISK_COLORS, RISK_LABELS } from '../components/GeoMap';
import type { GeoPoint } from '../components/GeoMap';
import apiClient from '../api/client';
import { Globe2, Activity, AlertTriangle, RefreshCw, ArrowRight, Layers } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

interface GeoSummary { total: number; provinces: number; high_risk: number }
interface GeoResponse {
    success: boolean;
    data?: { points?: GeoPoint[]; summary?: Partial<GeoSummary> };
}

const EMPTY_SUMMARY: GeoSummary = { total: 0, provinces: 0, high_risk: 0 };

function MetricCard({ label, value, hint, icon: Icon, color }: {
    label: string; value: number; hint: string;
    icon: LucideIcon;
    color: string;
}) {
    return (
        <div className="card">
            <div className="card-body" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: 20 }}>
                <div>
                    <div style={{ fontSize: 11, fontWeight: 700, color: '#6B7280', letterSpacing: '0.15em' }}>{label}</div>
                    <div style={{ fontSize: 30, fontWeight: 300, color: '#111827', lineHeight: 1.3 }}>{value.toLocaleString()}</div>
                    <div style={{ fontSize: 12, color: '#9CA3AF' }}>{hint}</div>
                </div>
                <Icon size={22} strokeWidth={1.5} color={color} />
            </div>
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

    const fetchData = useCallback(async () => {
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
            setLoading(false);
        }
    }, []);

    useEffect(() => {
        fetchData();
        const timer = setInterval(fetchData, 30_000);
        return () => clearInterval(timer);
    }, [fetchData]);

    const active = points.find((point) => String(point.id) === String(activeId)) ?? null;
    const sortedPoints = [...points].sort((a, b) => (Number(b.heat_score) || 0) - (Number(a.heat_score) || 0));

    return (
        <Layout title="全局态势">
            {/* ── 页面头部 ── */}
            <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', marginBottom: 24 }}>
                <div>
                    <h1 style={{ fontSize: 26, fontWeight: 700, color: '#111827', marginBottom: 8 }}>全局态势地图</h1>
                    <p style={{ fontSize: 14, color: '#6B7280' }}>
                        以地理视角汇聚事件分布、风险等级与传播热度，支撑二维指挥沙盘的全局研判
                    </p>
                </div>
                <button className="btn btn-outline" onClick={fetchData} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <RefreshCw size={14} strokeWidth={1.8} />
                    刷新态势
                </button>
            </div>

            {/* ── 关键指标 ── */}
            <div className="stat-grid">
                <MetricCard label="地理标注事件" value={summary.total} hint="已完成经纬度落点" icon={Globe2} color="#3B82F6" />
                <MetricCard label="覆盖省级区域" value={summary.provinces} hint="事件涉及的地区数量" icon={Layers} color="#0F172A" />
                <MetricCard label="高风险事件" value={summary.high_risk} hint="重大与高风险合计" icon={AlertTriangle} color="#DC2626" />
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

            {/* ── 地图 + 事件列表 ── */}
            <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 2fr) minmax(300px, 1fr)', gap: 16, alignItems: 'start' }}>
                <div className="card">
                    <div className="card-header" style={{ paddingBottom: 16 }}>
                        <h3 className="card-title"><Activity size={16} strokeWidth={2} />中国行政区划 · 事件分布</h3>
                        <span style={{ fontSize: 12, color: '#9CA3AF' }}>
                            {updatedAt ? `更新于 ${updatedAt} · 每 30 秒自动刷新` : '每 30 秒自动刷新'}
                        </span>
                    </div>
                    {loading ? (
                        <div className="loading-center"><div className="spinner" /><span>加载中…</span></div>
                    ) : (
                        <>
                            <GeoMap points={points} height={520} activeId={activeId} onSelect={(p) => setActiveId(p.id)} />
                            <div style={{
                                padding: '14px 24px', borderTop: '1px solid #F3F4F6',
                                display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12,
                            }}>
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

                <div className="card">
                    <div className="card-header" style={{ paddingBottom: 16 }}>
                        <h3 className="card-title"><Layers size={16} strokeWidth={2} />事件清单</h3>
                        <span style={{ fontSize: 12, color: '#9CA3AF' }}>共 {sortedPoints.length} 条</span>
                    </div>
                    <div style={{ maxHeight: 580, overflowY: 'auto' }}>
                        {sortedPoints.length === 0 ? (
                            <div style={{ textAlign: 'center', padding: 60, color: '#9CA3AF', fontSize: 13 }}>暂无地理标注事件</div>
                        ) : sortedPoints.map((point) => {
                            const isActive = String(point.id) === String(activeId);
                            const color = RISK_COLORS[point.risk_level] ?? '#6B7280';
                            return (
                                <div
                                    key={point.id}
                                    onClick={() => setActiveId(point.id)}
                                    style={{
                                        padding: '14px 20px', borderBottom: '1px solid #F3F4F6',
                                        borderLeft: isActive ? `3px solid ${color}` : '3px solid transparent',
                                        background: isActive ? '#F9FAFB' : 'transparent',
                                        cursor: 'pointer',
                                    }}
                                >
                                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                                        <span style={{ fontSize: 13, fontWeight: 600, color: '#111827', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={point.title}>
                                            {point.title}
                                        </span>
                                        <span style={{
                                            flexShrink: 0, padding: '2px 8px', fontSize: 11, borderRadius: 12,
                                            color, background: `${color}1A`,
                                        }}>
                                            {RISK_LABELS[point.risk_level] ?? point.risk_level}
                                        </span>
                                    </div>
                                    <div style={{ fontSize: 12, color: '#9CA3AF', marginTop: 6 }}>
                                        {point.location || '位置未标注'} · 热度 {Number(point.heat_score ?? 0).toFixed(1)} · 文章 {point.article_count ?? 0}
                                    </div>
                                    <button
                                        onClick={(e) => { e.stopPropagation(); navigate(`/events/${point.id}`); }}
                                        style={{ display: 'flex', alignItems: 'center', gap: 4, marginTop: 8, padding: 0, fontSize: 12, color: '#3B82F6' }}
                                    >
                                        查看事件详情 <ArrowRight size={12} strokeWidth={2} />
                                    </button>
                                </div>
                            );
                        })}
                    </div>
                </div>
            </div>
        </Layout>
    );
}
