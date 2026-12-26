import { useEffect, useState, useCallback } from 'react';
import { Layout } from '../components/Layout';
import { PlatformBadge } from '../components/PlatformBadge';
import { AIFilterTag } from '../components/AIFilterTag';
import { api } from '../api/client';
import type { ArticleOut } from '../api/client';
import { Search } from 'lucide-react';
import { useAuthStore } from '../store/auth';

const PAGE_SIZE = 20;

export default function Articles() {
    const { role } = useAuthStore();
    const [items, setItems] = useState<ArticleOut[]>([]);
    const [total, setTotal] = useState(0);
    const [page, setPage] = useState(1);
    const [loading, setLoading] = useState(true);
    const [crawlerRunning, setCrawlerRunning] = useState(false);
    const [triggerKw, setTriggerKw] = useState('');
    const [triggerPlatform, setTriggerPlatform] = useState('all');
    const [triggering, setTriggering] = useState(false);
    const [opMsg, setOpMsg] = useState('');

    const [platform, setPlatform] = useState('');
    const [keyword, setKeyword] = useState('');
    const [aiFilter, setAiFilter] = useState<'' | 'true' | 'false'>('');

    const [selected, setSelected] = useState<ArticleOut | null>(null);

    const fetch = useCallback(async (p = 1) => {
        setLoading(true);
        try {
            const params: Record<string, unknown> = { page: p, page_size: PAGE_SIZE };
            if (platform) params.platform = platform;
            if (keyword) params.keyword = keyword;
            if (aiFilter !== '') params.ai_passed = aiFilter === 'true';
            const [articleRes, crawlerRes] = await Promise.all([
                api.getArticles(params as Parameters<typeof api.getArticles>[0]),
                role === 'admin' ? api.getCrawlerStatus().catch(() => null) : Promise.resolve(null),
            ]);
            const { data } = articleRes;
            setItems(data.items);
            setTotal(data.total);
            setPage(p);
            if (crawlerRes?.data) {
                setCrawlerRunning(crawlerRes.data.running);
            }
        } finally {
            setLoading(false);
        }
    }, [platform, keyword, aiFilter, role]);

    const showMsg = (text: string) => {
        setOpMsg(text);
        window.setTimeout(() => setOpMsg(''), 4000);
    };

    const handleTriggerCrawler = async () => {
        if (!triggerKw.trim()) {
            showMsg('⚠ 请先输入采集关键词');
            return;
        }
        setTriggering(true);
        try {
            await api.triggerCrawler({ keyword: triggerKw.trim(), platform: triggerPlatform, max_results: 50 });
            setCrawlerRunning(true);
            showMsg('✓ 爬虫任务已启动，稍后刷新即可看到数据');
        } catch (e: unknown) {
            const d = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
            showMsg('⚠ ' + (d ?? '触发爬虫失败'));
        } finally {
            setTriggering(false);
        }
    };

    useEffect(() => { fetch(1); }, [fetch]);

    const totalPages = Math.ceil(total / PAGE_SIZE) || 1;

    return (
        <Layout title="数据采集">
            {opMsg && (
                <div className="toast-container">
                    <div className={`toast ${opMsg.startsWith('⚠') ? 'toast-error' : 'toast-success'}`}>{opMsg}</div>
                </div>
            )}

            {role === 'admin' && (
                <div className="card" style={{ marginBottom: 16 }}>
                    <div className="card-body" style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center' }}>
                        <input
                            className="form-input"
                            style={{ minWidth: 240, flex: 1 }}
                            placeholder="输入采集关键词（如：暴雨、地震、某地名）"
                            value={triggerKw}
                            onChange={(e) => setTriggerKw(e.target.value)}
                            onKeyDown={(e) => e.key === 'Enter' && void handleTriggerCrawler()}
                        />
                        <select className="form-input" style={{ width: 140 }} value={triggerPlatform} onChange={(e) => setTriggerPlatform(e.target.value)}>
                            <option value="all">全部平台</option>
                            <option value="微博">微博</option>
                            <option value="抖音">抖音</option>
                            <option value="小红书">小红书</option>
                        </select>
                        <button className="btn btn-primary" onClick={() => void handleTriggerCrawler()} disabled={triggering || crawlerRunning}>
                            {triggering ? '启动中…' : crawlerRunning ? '采集中…' : '启动爬虫采集'}
                        </button>
                        <button className="btn btn-outline" onClick={() => void fetch(1)}>
                            刷新列表
                        </button>
                    </div>
                </div>
            )}

            {/* ── Search Header ── */}
            <div className="search-header">
                <h2 className="search-title">情报流</h2>
                <div className="search-controls">
                    <div className="search-input-wrapper">
                        <Search className="search-input-icon" />
                        <input
                            placeholder="查询实体..."
                            value={keyword}
                            onChange={(e) => setKeyword(e.target.value)}
                            onKeyDown={(e) => e.key === 'Enter' && fetch(1)}
                        />
                    </div>
                    <select className="form-input" style={{ width: 140 }} value={platform} onChange={(e) => setPlatform(e.target.value)}>
                        <option value="">平台：全部</option>
                        <option value="微博">平台：微博</option>
                        <option value="抖音">平台：抖音</option>
                        <option value="小红书">平台：小红书</option>
                    </select>
                    <select className="form-input" style={{ width: 150 }} value={aiFilter} onChange={(e) => setAiFilter(e.target.value as '' | 'true' | 'false')}>
                        <option value="">状态：全部</option>
                        <option value="true">状态：重要</option>
                        <option value="false">状态：正向</option>
                    </select>
                </div>
            </div>

            {/* ── Table Card ── */}
            <div className="card" style={{ marginBottom: 0 }}>

                {loading ? (
                    <div className="loading-center"><div className="spinner" /><span>加载中…</span></div>
                ) : items.length === 0 ? (
                    <div className="empty-state">
                        <div className="empty-icon">📭</div>
                        <div className="empty-title">暂无数据</div>
                        <div className="empty-desc">请先触发爬虫任务或调整筛选条件</div>
                    </div>
                ) : (
                    <>
                        <div className="table-wrap">
                            <table>
                                <thead>
                                    <tr>
                                        <th style={{ width: '80px' }}>编号</th>
                                        <th style={{ width: '50%' }}>摘要 / 标题</th>
                                        <th style={{ width: '120px', textAlign: 'center' }}>来源</th>
                                        <th style={{ width: '150px', textAlign: 'center' }}>AI分类</th>
                                        <th style={{ width: '120px', textAlign: 'right' }}>时间戳</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {items.map((item) => (
                                        <tr
                                            key={item.id}
                                            style={{ cursor: 'pointer' }}
                                            onClick={() => setSelected(item)}
                                        >
                                            <td style={{ fontFamily: 'monospace', fontSize: 12, color: '#9CA3AF' }}>
                                                #{String(item.id).padStart(5, '0')}
                                            </td>
                                            <td style={{ paddingRight: 16 }}>
                                                <h4 style={{ 
                                                    color: '#111827', 
                                                    fontWeight: 500, 
                                                    fontSize: 14, 
                                                    lineHeight: 1.4,
                                                    marginBottom: 4
                                                }}>
                                                    {item.content.length > 100 ? item.content.slice(0, 100) + '...' : item.content}
                                                </h4>
                                                <div style={{ fontSize: 11, color: '#6B7280', fontWeight: 500 }}>
                                                    影响分数：{item.likes + item.comments + item.shares}
                                                </div>
                                            </td>
                                            <td style={{ textAlign: 'center' }}>
                                                <PlatformBadge platform={item.platform} />
                                            </td>
                                            <td style={{ textAlign: 'center' }}>
                                                <AIFilterTag passed={item.ai_passed} reason={item.ai_filter_reason} />
                                            </td>
                                            <td style={{ textAlign: 'right', fontSize: 12, fontWeight: 500, color: '#9CA3AF' }}>
                                                {item.crawl_time?.slice(5, 16).replace(' ', ' ') ?? '-'}
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>

                        {/* ── Pagination ── */}
                        <div className="pagination">
                            <span className="page-info">显示 <strong style={{ color: '#111827', fontWeight: 700 }}>{items.length}</strong> / {total} 条结果</span>
                            <div className="page-buttons">
                                <button className="btn btn-outline" onClick={() => fetch(page - 1)} disabled={page <= 1}>上一页</button>
                                <button className={`btn ${page === 1 ? 'active' : 'btn-outline'}`} onClick={() => fetch(1)}>1</button>
                                {totalPages > 1 && <button className={`btn ${page === 2 ? 'active' : 'btn-outline'}`} onClick={() => fetch(2)}>2</button>}
                                {totalPages > 2 && <button className={`btn ${page === 3 ? 'active' : 'btn-outline'}`} onClick={() => fetch(3)}>3</button>}
                                <button className="btn btn-outline" onClick={() => fetch(page + 1)} disabled={page >= totalPages}>下一页</button>
                            </div>
                        </div>
                    </>
                )}
            </div>

            {/* ── Detail Modal ── */}
            {selected && (
                <div className="modal-overlay" onClick={() => setSelected(null)}>
                    <div className="modal" onClick={(e) => e.stopPropagation()}>
                        <div className="modal-header">
                            <span className="modal-title">文章详情 #{selected.id}</span>
                            <button className="modal-close btn" onClick={() => setSelected(null)}>✕</button>
                        </div>
                        <div className="modal-body">
                            <div className="flex gap-8" style={{ flexWrap: 'wrap' }}>
                                <PlatformBadge platform={selected.platform} />
                                <AIFilterTag passed={selected.ai_passed} reason={selected.ai_filter_reason} />
                                <span className="tag">{selected.keyword}</span>
                            </div>
                            <p style={{ lineHeight: 1.8, color: 'var(--text-primary)', fontSize: 13, background: 'var(--bg-base)', padding: 14, borderRadius: 8 }}>
                                {selected.content}
                            </p>
                            <div className="grid-2 text-sm">
                                <div><span className="text-muted">发布时间：</span>{selected.publish_time ?? '-'}</div>
                                <div><span className="text-muted">抓取时间：</span>{selected.crawl_time ?? '-'}</div>
                                <div><span className="text-muted">❤️ 点赞：</span>{selected.likes}</div>
                                <div><span className="text-muted">💬 评论：</span>{selected.comments}</div>
                                <div><span className="text-muted">🔃 转发：</span>{selected.shares}</div>
                                {selected.ai_filter_reason && (
                                    <div style={{ gridColumn: '1/-1' }}>
                                        <span className="text-muted">过滤原因：</span>{selected.ai_filter_reason}
                                    </div>
                                )}
                            </div>
                            {selected.source_url && (
                                <a href={selected.source_url} target="_blank" rel="noreferrer"
                                    className="btn btn-outline btn-sm" style={{ alignSelf: 'flex-start' }}>
                                    🔗 原文链接
                                </a>
                            )}
                        </div>
                    </div>
                </div>
            )}
        </Layout>
    );
}
