import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Layout } from '../components/Layout';
import { StatCard } from '../components/StatCard';
import { GeoMap } from '../components/GeoMap';
import type { GeoPoint } from '../components/GeoMap';
import { api } from '../api/client';
import type { StatsResponse, CrawlerStatusResponse } from '../api/client';
import { useAuthStore } from '../store/auth';
import { Globe, ShieldCheck, FilterX, Clock, TrendingUp, Cpu, Search, Activity, AlertTriangle, FileText, Map as MapIcon, Radio } from 'lucide-react';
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

// Mock trend data (replace with real time-series endpoint if available)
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

function MonitorField({ label, value }: { label: string; value: string }) {
    return (
        <div>
            <div style={{ fontSize: 11, color: '#9CA3AF', marginBottom: 4 }}>{label}</div>
            <div style={{ fontSize: 14, fontWeight: 600, color: '#111827' }}>{value}</div>
        </div>
    );
}

export default function Dashboard() {
    const { role } = useAuthStore();
    const navigate = useNavigate();
    const [stats, setStats] = useState<StatsResponse | null>(null);
    const [crawlerStatus, setCrawlerStatus] = useState<CrawlerStatusResponse | null>(null);
    const [eventStats, setEventStats] = useState<any>(null);
    const [warningStats, setWarningStats] = useState<any>(null);
    const [recentEvents, setRecentEvents] = useState<any[]>([]);
    const [geoPoints, setGeoPoints] = useState<GeoPoint[]>([]);
    const [monitorStatus, setMonitorStatus] = useState<MonitorStatus | null>(null);
    const [loading, setLoading] = useState(true);
    const [triggerKw, setTriggerKw] = useState('');
    const [triggerPlatform, setTriggerPlatform] = useState('all');
    const [triggering, setTriggering] = useState(false);

    const fetchData = async () => {
        try {
            const [sRes, cRes, eRes, wRes, eventsRes, geoRes, monitorRes] = await Promise.all([
                api.getStats(),
                api.getCrawlerStatus(),
                apiClient.get('/api/events/statistics').catch(() => ({ data: { success: false } })),
                apiClient.get('/api/warnings/statistics').catch(() => ({ data: { success: false } })),
                apiClient.get('/api/events', { params: { skip: 0, limit: 5 } }).catch(() => ({ data: { success: false } })),
                apiClient.get('/api/analysis/geo').catch(() => ({ data: { success: false } })),
                apiClient.get('/api/monitor/status').catch(() => ({ data: { success: false } })),
            ]);
            setStats(sRes.data);
            setCrawlerStatus(cRes.data);
            if (eRes.data.success) setEventStats(eRes.data.data);
            if (wRes.data.success) setWarningStats(wRes.data.data);
            if (eventsRes.data.success) setRecentEvents(eventsRes.data.data.items);
            setGeoPoints(geoRes.data.success && Array.isArray(geoRes.data.data?.points)
                ? geoRes.data.data.points as GeoPoint[] : []);
            setMonitorStatus(monitorRes.data.success && monitorRes.data.data
                ? monitorRes.data.data as MonitorStatus : null);
        } catch {
            // silently
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => { fetchData(); const t = setInterval(fetchData, 30_000); return () => clearInterval(t); }, []);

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

    if (loading) {
        return (
            <Layout>
                <div className="loading-center"><div className="spinner" /><span>加载中…</span></div>
            </Layout>
        );
    }

    const platformData = stats ? buildTrendData(stats) : [];
    const keywordData = stats ? buildKeywordData(stats) : [];

    return (
        <Layout>
            {/* ── V3.0 事件驾驶舱头部 ── */}
            <div style={{ marginBottom: 32 }}>
                <h1 style={{ fontSize: 28, fontWeight: 700, color: '#111827', marginBottom: 8 }}>
                    灾害应急管理决策平台
                </h1>
                <p style={{ fontSize: 14, color: '#6B7280' }}>
                    多源异构数据采集 · 智能可信度量化 · 地理叙事构建 · 分级响应决策
                </p>
            </div>

            {/* ── 核心指标 ── */}
            <div className="stat-grid">
                <StatCard 
                    icon={Activity} 
                    label="事件总数" 
                    value={eventStats?.total ?? 0} 
                    trend={{ value: `今日 +${eventStats?.today ?? 0}`, isPositive: true }}
                />
                <StatCard 
                    icon={AlertTriangle} 
                    label="高风险事件" 
                    value={eventStats?.high_risk ?? 0} 
                    trend={{ value: '需重点关注', isPositive: false }}
                />
                <StatCard 
                    icon={Clock} 
                    label="活跃事件" 
                    value={eventStats?.active ?? 0} 
                    trend={{ value: '监控中', isPositive: true }}
                />
                <StatCard 
                    icon={FileText} 
                    label="待处置预警" 
                    value={warningStats?.new ?? 0} 
                    trend={{ value: `处理中 ${warningStats?.handling ?? 0}`, isPositive: true }}
                />
            </div>

            {/* ── 文章数据 ── */}
            <div className="stat-grid" style={{ marginTop: 24 }}>
                <StatCard 
                    icon={Globe} 
                    label="总文章数" 
                    value={stats?.total_articles ?? 0} 
                    trend={{ value: '数据源', isPositive: true }}
                />
                <StatCard 
                    icon={ShieldCheck} 
                    label="AI过滤通过" 
                    value={stats?.ai_passed ?? 0} 
                    trend={{ value: '有效数据', isPositive: true }}
                />
                <StatCard 
                    icon={FilterX} 
                    label="噪声过滤" 
                    value={stats?.ai_filtered ?? 0} 
                    trend={{ value: '噪声', isPositive: false }}
                />
                <StatCard 
                    icon={TrendingUp} 
                    label="24小时新增" 
                    value={stats?.recent_24h ?? 0} 
                    trend={{ value: '实时监测', isPositive: true }}
                />
            </div>

            {/* ── 全局态势地图 ── */}
            <div className="card" style={{ marginTop: 32, marginBottom: 24 }}>
                <div className="card-header" style={{ borderBottom: '1px solid #F3F4F6', paddingBottom: 16 }}>
                    <h3 className="card-title">
                        <MapIcon size={16} strokeWidth={2} />
                        全局态势地图
                    </h3>
                    <button
                        onClick={() => navigate('/map')}
                        style={{
                            padding: '6px 12px', fontSize: 13, color: '#3B82F6',
                            background: 'transparent', border: '1px solid #3B82F6',
                            borderRadius: 4, cursor: 'pointer',
                        }}
                    >
                        查看大图 →
                    </button>
                </div>
                <GeoMap
                    points={geoPoints}
                    height={380}
                    showLegend
                    onSelect={(point) => navigate(`/events/${point.id}`)}
                />
            </div>

            {/* ── 最新高风险事件流 ── */}
            {recentEvents.length > 0 && (
                <div className="card" style={{ marginTop: 32, marginBottom: 24 }}>
                    <div className="card-header" style={{ borderBottom: '1px solid #F3F4F6', paddingBottom: 16, marginBottom: 24 }}>
                        <h3 className="card-title">
                            <Activity size={16} strokeWidth={2} />
                            最新事件动态
                        </h3>
                        <button 
                            onClick={() => navigate('/events')}
                            style={{ 
                                padding: '6px 12px', 
                                fontSize: 13, 
                                color: '#3B82F6', 
                                background: 'transparent',
                                border: '1px solid #3B82F6',
                                borderRadius: 4,
                                cursor: 'pointer'
                            }}
                        >
                            查看全部 →
                        </button>
                    </div>
                    <div className="card-body">
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                            {recentEvents.map((event: any) => (
                                <div 
                                    key={event.id}
                                    onClick={() => navigate(`/events/${event.id}`)}
                                    style={{ 
                                        padding: 16, 
                                        border: '1px solid #E5E7EB', 
                                        borderRadius: 8,
                                        cursor: 'pointer',
                                        transition: 'all 0.2s',
                                    }}
                                    onMouseEnter={(e) => e.currentTarget.style.borderColor = '#3B82F6'}
                                    onMouseLeave={(e) => e.currentTarget.style.borderColor = '#E5E7EB'}
                                >
                                    <div style={{ display: 'flex', alignItems: 'start', justifyContent: 'space-between', marginBottom: 8 }}>
                                        <h4 style={{ fontSize: 15, fontWeight: 600, color: '#111827', margin: 0 }}>
                                            {event.title}
                                        </h4>
                                        <span style={{ 
                                            padding: '2px 8px', 
                                            fontSize: 11, 
                                            borderRadius: 12,
                                            background: event.risk_level === 'critical' ? '#FEE2E2' : event.risk_level === 'high' ? '#FED7AA' : event.risk_level === 'medium' ? '#FEF3C7' : '#D1FAE5',
                                            color: event.risk_level === 'critical' ? '#991B1B' : event.risk_level === 'high' ? '#9A3412' : event.risk_level === 'medium' ? '#92400E' : '#065F46'
                                        }}>
                                            {event.risk_level === 'critical' ? '重大' : event.risk_level === 'high' ? '高风险' : event.risk_level === 'medium' ? '中风险' : '低风险'}
                                        </span>
                                    </div>
                                    {event.summary && (
                                        <p style={{ fontSize: 13, color: '#6B7280', margin: '8px 0', lineHeight: 1.5 }}>
                                            {event.summary.length > 100 ? event.summary.substring(0, 100) + '...' : event.summary}
                                        </p>
                                    )}
                                    <div style={{ display: 'flex', gap: 16, fontSize: 12, color: '#9CA3AF', marginTop: 8 }}>
                                        <span>文章: {event.article_count}</span>
                                        <span>热度: {event.heat_score?.toFixed(1) || '0.0'}</span>
                                        <span>{formatDateTimeInBeijing(event.last_seen_at || event.created_at)}</span>
                                    </div>
                                </div>
                            ))}
                        </div>
                    </div>
                </div>
            )}

            {/* ── Charts Grid ── */}
            <div className="grid-2" style={{ marginBottom: 24 }}>
                {/* Risk Distribution */}
                <div className="card">
                    <div className="card-header" style={{ borderBottom: '1px solid #F3F4F6', paddingBottom: 16, marginBottom: 32 }}>
                        <h3 className="card-title">
                            <AlertTriangle size={16} strokeWidth={2} />
                            风险等级分布
                        </h3>
                    </div>
                    <div className="card-body">
                        {eventStats?.risk_distribution ? (
                            <div style={{ width: '100%', height: 300, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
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
                                            outerRadius={100}
                                            dataKey="value"
                                        />
                                        <Tooltip />
                                    </PieChart>
                                </ResponsiveContainer>
                            </div>
                        ) : (
                            <div style={{ textAlign: 'center', padding: 60, color: '#9CA3AF' }}>暂无数据</div>
                        )}
                    </div>
                </div>

                {/* Platform Distribution */}
                <div className="card">
                    <div className="card-header" style={{ borderBottom: '1px solid #F3F4F6', paddingBottom: 16, marginBottom: 32 }}>
                        <h3 className="card-title">
                            <Globe size={16} strokeWidth={2} />
                            源头分布
                        </h3>
                    </div>
                    <div className="card-body">
                        <div style={{ width: '100%', height: 300 }}>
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
                    </div>
                </div>

                {/* Keyword Trends */}
                <div className="card">
                    <div className="card-header" style={{ borderBottom: '1px solid #F3F4F6', paddingBottom: 16, marginBottom: 32 }}>
                        <h3 className="card-title">
                            <TrendingUp size={16} strokeWidth={2} />
                            关键词趋势
                        </h3>
                    </div>
                    <div className="card-body">
                        <div style={{ width: '100%', height: 300 }}>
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
                    </div>
                </div>

                {/* 热点监控状态 */}
                <div className="card">
                    <div className="card-header" style={{ borderBottom: '1px solid #F3F4F6', paddingBottom: 16, marginBottom: 32 }}>
                        <h3 className="card-title">
                            <Radio size={16} strokeWidth={2} />
                            热点监控
                        </h3>
                        <span style={{
                            padding: '2px 8px', fontSize: 11, borderRadius: 12,
                            background: monitorStatus?.enabled ? '#ECFDF5' : '#F3F4F6',
                            color: monitorStatus?.enabled ? '#047857' : '#6B7280',
                        }}>
                            {monitorStatus?.enabled ? '已启用' : '未启用'}
                        </span>
                    </div>
                    <div className="card-body">
                        {monitorStatus ? (
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 20 }}>
                                <MonitorField label="运行状态" value={monitorStatus.running ? '巡检中' : '空闲'} />
                                <MonitorField label="巡检间隔" value={`${monitorStatus.interval_minutes ?? 0} 分钟`} />
                                <MonitorField label="触发阈值" value={`${monitorStatus.threshold ?? 0}`} />
                                <MonitorField
                                    label="最近巡检"
                                    value={monitorStatus.last_check ? formatDateTimeInBeijing(monitorStatus.last_check) : '暂无记录'}
                                />
                                <MonitorField label="命中 / 触发" value={`${monitorStatus.hits?.length ?? 0} / ${monitorStatus.triggers?.length ?? 0}`} />
                                <MonitorField label="阈值触发" value={monitorStatus.enabled && monitorStatus.running ? '持续监测中' : '暂未启动'} />
                                {monitorStatus.last_error && (
                                    <div style={{ gridColumn: '1 / -1', fontSize: 12, color: '#B91C1C' }}>
                                        最近异常：{monitorStatus.last_error}
                                    </div>
                                )}
                            </div>
                        ) : (
                            <div style={{ textAlign: 'center', padding: 60, color: '#9CA3AF' }}>监控状态暂不可用</div>
                        )}
                    </div>
                </div>
            </div>

            {/* ── Crawler Control (Admin only) ── */}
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
        </Layout>
    );
}
