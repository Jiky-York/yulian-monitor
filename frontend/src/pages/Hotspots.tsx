import { useEffect, useState } from 'react';
import { Layout } from '../components/Layout';
import { Flame, TrendingUp, MessageCircle, Heart, Share2 } from 'lucide-react';
import apiClient from '../api/client';
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Cell } from 'recharts';

export default function Hotspots() {
    const [hotspots, setHotspots] = useState<any>(null);
    const [loading, setLoading] = useState(true);
    const [days, setDays] = useState(7);

    const fetchData = async () => {
        setLoading(true);
        try {
            const res = await apiClient.get(`/api/analysis/hotspots?days=${days}&limit=15`);
            setHotspots(res.data);
        } catch (error) {
            console.error('Failed to fetch hotspots:', error);
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        fetchData();
    }, [days]);

    const COLORS = ['#0F172A', '#334155', '#475569', '#64748b', '#94a3b8'];

    return (
        <Layout title="无人机巡航">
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
                    {/* 热门关键词 */}
                    <div className="card">
                        <div className="card-header" style={{ borderBottom: '1px solid #F3F4F6', paddingBottom: 16, marginBottom: 32 }}>
                            <h3 className="card-title">
                                <Flame size={16} strokeWidth={2} />
                                热门关键词 Top 15
                            </h3>
                        </div>
                        <div className="card-body">
                            <div style={{ width: '100%', height: 500 }}>
                                <ResponsiveContainer width="100%" height="100%">
                                    <BarChart data={hotspots?.keywords || []} layout="horizontal" margin={{ top: 5, right: 30, left: 0, bottom: 5 }}>
                                        <CartesianGrid strokeDasharray="3 3" stroke="#F3F4F6" />
                                        <XAxis dataKey="keyword" stroke="#6B7280" fontSize={11} angle={-45} textAnchor="end" height={100} />
                                        <YAxis stroke="#6B7280" fontSize={11} />
                                        <Tooltip contentStyle={{ backgroundColor: '#fff', border: '1px solid #E5E7EB', borderRadius: '2px' }} />
                                        <Bar dataKey="count" fill="#0F172A" radius={[4, 4, 0, 0]} name="提及次数">
                                            {(hotspots?.keywords || []).map((_: any, index: number) => (
                                                <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                                            ))}
                                        </Bar>
                                    </BarChart>
                                </ResponsiveContainer>
                            </div>
                        </div>
                    </div>

                    {/* 高互动文章 */}
                    <div className="card" style={{ marginTop: 24 }}>
                        <div className="card-header" style={{ borderBottom: '1px solid #F3F4F6', paddingBottom: 16, marginBottom: 32 }}>
                            <h3 className="card-title">
                                <TrendingUp size={16} strokeWidth={2} />
                                高互动文章 Top 10
                            </h3>
                        </div>
                        <div className="card-body">
                            <div className="table-wrap">
                                <table>
                                    <thead>
                                        <tr>
                                            <th style={{ width: '60px' }}>排名</th>
                                            <th style={{ width: '100px' }}>平台</th>
                                            <th style={{ width: '45%' }}>内容摘要</th>
                                            <th style={{ width: '100px' }}>关键词</th>
                                            <th style={{ width: '120px', textAlign: 'center' }}>互动指标</th>
                                            <th style={{ width: '100px', textAlign: 'right' }}>总互动</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {(hotspots?.hot_articles || []).map((article: any, idx: number) => (
                                            <tr key={article.id}>
                                                <td>
                                                    <div style={{
                                                        width: 32,
                                                        height: 32,
                                                        borderRadius: '50%',
                                                        background: idx < 3 ? '#FEF3C7' : '#F3F4F6',
                                                        color: idx < 3 ? '#92400E' : '#6B7280',
                                                        display: 'flex',
                                                        alignItems: 'center',
                                                        justifyContent: 'center',
                                                        fontWeight: 700,
                                                        fontSize: 14
                                                    }}>
                                                        {idx + 1}
                                                    </div>
                                                </td>
                                                <td><span className="badge badge-weibo">{article.platform}</span></td>
                                                <td>
                                                    <div style={{ fontSize: 13, color: '#111827', lineHeight: 1.4 }}>
                                                        {article.content}
                                                    </div>
                                                </td>
                                                <td><span className="tag">{article.keyword}</span></td>
                                                <td style={{ textAlign: 'center' }}>
                                                    <div style={{ display: 'flex', gap: 8, justifyContent: 'center', fontSize: 12, color: '#6B7280' }}>
                                                        <span style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                                                            <Heart size={12} /> {article.likes}
                                                        </span>
                                                        <span style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                                                            <MessageCircle size={12} /> {article.comments}
                                                        </span>
                                                        <span style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                                                            <Share2 size={12} /> {article.shares}
                                                        </span>
                                                    </div>
                                                </td>
                                                <td style={{ textAlign: 'right', fontSize: 16, fontWeight: 700, color: '#0F172A' }}>
                                                    {article.engagement.toLocaleString()}
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        </div>
                    </div>
                </>
            )}
        </Layout>
    );
}
