import { useEffect, useState } from 'react';
import { Layout } from '../components/Layout';
import { TrendingUp, TrendingDown, Activity, Globe2, BarChart3 } from 'lucide-react';
import apiClient from '../api/client';
import { TopicDiffusion } from '../components/TopicDiffusion';
import {
    ResponsiveContainer,
    PieChart,
    Pie,
    Cell,
    AreaChart,
    Area,
    BarChart,
    Bar,
    XAxis,
    YAxis,
    CartesianGrid,
    Tooltip,
    Legend,
} from 'recharts';

export default function Analysis() {
    const [sentiment, setSentiment] = useState<any>(null);
    const [trend, setTrend] = useState<any[]>([]);
    const [platforms, setPlatforms] = useState<any[]>([]);
    const [loading, setLoading] = useState(true);
    const [days, setDays] = useState(7);

    const fetchData = async () => {
        setLoading(true);
        try {
            const [sentimentRes, trendRes, platformRes] = await Promise.all([
                apiClient.get(`/api/analysis/sentiment?days=${days}`),
                apiClient.get(`/api/analysis/trend?days=${days}`),
                apiClient.get(`/api/analysis/platform-comparison?days=${days}`)
            ]);
            setSentiment(sentimentRes.data);
            setTrend(trendRes.data.data || []);
            setPlatforms(platformRes.data.platforms || []);
        } catch (error) {
            console.error('Failed to fetch analysis data:', error);
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        fetchData();
    }, [days]);

    const COLORS = ['#16A34A', '#DC2626', '#6B7280'];

    const pieData = sentiment ? [
        { name: '正向舆情', value: sentiment.positive },
        { name: '负向舆情', value: sentiment.negative },
    ] : [];

    return (
        <Layout title="多源数据">
            <div style={{ marginBottom: 24, display: 'flex', gap: 12, alignItems: 'center' }}>
                <span style={{ fontSize: 14, fontWeight: 600, color: '#6B7280' }}>时间范围：</span>
                {[7, 14, 30].map(d => (
                    <button
                        key={d}
                        className={`btn btn-sm ${days === d ? 'btn-primary' : 'btn-outline'}`}
                        onClick={() => setDays(d)}
                    >
                        近{d}天
                    </button>
                ))}
            </div>

            {loading ? (
                <div className="loading-center"><div className="spinner" /><span>加载中…</span></div>
            ) : (
                <>
                    {/* 情感分析卡片 */}
                    <div className="stat-grid">
                        <div className="card">
                            <div className="card-header" style={{ borderBottom: '1px solid #F3F4F6', paddingBottom: 16, marginBottom: 32 }}>
                                <h3 className="card-title">
                                    <Activity size={16} strokeWidth={2} />
                                    情感分布
                                </h3>
                            </div>
                            <div className="card-body">
                                <div style={{ display: 'flex', justifyContent: 'space-around', alignItems: 'center' }}>
                                    <div style={{ textAlign: 'center' }}>
                                        <TrendingUp size={32} style={{ color: '#10B981', marginBottom: 8 }} />
                                        <div style={{ fontSize: 32, fontWeight: 300, color: '#10B981' }}>{sentiment?.positive || 0}</div>
                                        <div style={{ fontSize: 12, color: '#6B7280', marginTop: 4 }}>正向舆情</div>
                                        <div style={{ fontSize: 14, fontWeight: 700, color: '#10B981', marginTop: 8 }}>{sentiment?.positive_rate || 0}%</div>
                                    </div>
                                    <div style={{ width: 200, height: 200 }}>
                                        <ResponsiveContainer width="100%" height="100%">
                                            <PieChart>
                                                <Pie
                                                    data={pieData}
                                                    cx="50%"
                                                    cy="50%"
                                                    innerRadius={60}
                                                    outerRadius={80}
                                                    paddingAngle={5}
                                                    dataKey="value"
                                                >
                                                    {pieData.map((_, index) => (
                                                        <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                                                    ))}
                                                </Pie>
                                            </PieChart>
                                        </ResponsiveContainer>
                                    </div>
                                    <div style={{ textAlign: 'center' }}>
                                        <TrendingDown size={32} style={{ color: '#DC2626', marginBottom: 8 }} />
                                        <div style={{ fontSize: 32, fontWeight: 300, color: '#DC2626' }}>{sentiment?.negative || 0}</div>
                                        <div style={{ fontSize: 12, color: '#6B7280', marginTop: 4 }}>负向舆情</div>
                                        <div style={{ fontSize: 14, fontWeight: 700, color: '#DC2626', marginTop: 8 }}>{sentiment?.negative_rate || 0}%</div>
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>

                    {/* 趋势图表 */}
                    <div className="card" style={{ marginTop: 24 }}>
                        <div className="card-header" style={{ borderBottom: '1px solid #F3F4F6', paddingBottom: 16, marginBottom: 32 }}>
                            <h3 className="card-title">
                                <TrendingUp size={16} strokeWidth={2} />
                                舆情趋势分析
                            </h3>
                        </div>
                        <div className="card-body">
                            <div style={{ width: '100%', height: 400 }}>
                                <ResponsiveContainer width="100%" height="100%">
                                    <AreaChart data={trend} margin={{ top: 5, right: 30, left: 0, bottom: 5 }}>
                                        <CartesianGrid strokeDasharray="3 3" stroke="#F3F4F6" />
                                        <XAxis dataKey="date" stroke="#6B7280" fontSize={11} />
                                        <YAxis stroke="#6B7280" fontSize={11} />
                                        <Tooltip contentStyle={{ backgroundColor: '#fff', border: '1px solid #E5E7EB', borderRadius: '8px' }} />
                                        <Legend />
                                        <Area type="monotone" dataKey="total" stroke="#0F172A" fill="#CBD5E1" fillOpacity={0.4} strokeWidth={2} name="总量" />
                                        <Area type="monotone" dataKey="positive" stroke="#16A34A" fill="#BBF7D0" fillOpacity={0.45} strokeWidth={2} name="正向" />
                                        <Area type="monotone" dataKey="negative" stroke="#DC2626" fill="#FECACA" fillOpacity={0.35} strokeWidth={2} name="负向" />
                                    </AreaChart>
                                </ResponsiveContainer>
                            </div>
                        </div>
                    </div>

                    {/* 平台对比 */}
                    <div className="grid-2" style={{ marginTop: 24 }}>
                        <div className="card">
                            <div className="card-header" style={{ borderBottom: '1px solid #F3F4F6', paddingBottom: 16, marginBottom: 24 }}>
                                <h3 className="card-title">
                                    <Globe2 size={16} strokeWidth={2} />
                                    平台正向率对比
                                </h3>
                            </div>
                            <div className="card-body">
                                <div style={{ width: '100%', height: 320 }}>
                                    <ResponsiveContainer width="100%" height="100%">
                                        <BarChart data={platforms} margin={{ top: 5, right: 10, left: -10, bottom: 5 }}>
                                            <CartesianGrid strokeDasharray="3 3" stroke="#F3F4F6" />
                                            <XAxis dataKey="platform" stroke="#6B7280" fontSize={11} />
                                            <YAxis stroke="#6B7280" fontSize={11} unit="%" domain={[0, 100]} />
                                            <Tooltip contentStyle={{ backgroundColor: '#fff', border: '1px solid #E5E7EB', borderRadius: '8px' }} />
                                            <Bar dataKey="positive_rate" fill="#0F172A" radius={[8, 8, 0, 0]} name="正向率" />
                                        </BarChart>
                                    </ResponsiveContainer>
                                </div>
                            </div>
                        </div>

                        <div className="card" style={{ marginTop: 24 }}>
                            <div className="card-header" style={{ borderBottom: '1px solid #F3F4F6', paddingBottom: 16, marginBottom: 24 }}>
                                <h3 className="card-title">
                                    <BarChart3 size={16} strokeWidth={2} />
                                    平台详情指标
                                </h3>
                            </div>
                            <div className="card-body">
                                <div className="table-wrap">
                                    <table>
                                        <thead>
                                            <tr>
                                                <th>平台</th>
                                                <th>文章数</th>
                                                <th>平均点赞</th>
                                                <th>平均评论</th>
                                                <th>平均转发</th>
                                                <th>正向率</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            {platforms.map((p, idx) => (
                                                <tr key={idx}>
                                                    <td><span className="badge badge-weibo">{p.platform}</span></td>
                                                    <td>{p.count}</td>
                                                    <td>{p.avg_likes}</td>
                                                    <td>{p.avg_comments}</td>
                                                    <td>{p.avg_shares}</td>
                                                    <td>
                                                        <span style={{ color: p.positive_rate >= 50 ? '#16A34A' : '#DC2626', fontWeight: 700 }}>
                                                            {p.positive_rate}%
                                                        </span>
                                                    </td>
                                                </tr>
                                            ))}
                                        </tbody>
                                    </table>
                                </div>
                            </div>
                        </div>
                    </div>

                    {/* 话题分类与跨平台扩散推演：不限于灾害，全部取真实入库文章 */}
                    <TopicDiffusion days={days} />
                </>
            )}
        </Layout>
    );
}
