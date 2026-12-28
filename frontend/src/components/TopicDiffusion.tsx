import { useCallback, useEffect, useMemo, useState } from 'react';
import { Activity, Pause, Play, Radar, Tag } from 'lucide-react';
import apiClient from '../api/client';
import './TopicDiffusion.css';

// 话题看板 / 话题扩散都只读真实入库文章，接口不生成话题、平台或时间
interface TopicItem {
    topic: string;
    article_count: number;
    heat: number;
    platforms: string[];
    samples: string[];
    first_seen: string;
    last_seen: string;
}
interface HotlistItem {
    topic: string;
    platform: string;
    keyword: string;
    traffic_index: number;
    rank: number;
    url: string;
    checked_at: string;
}
interface SourceItem { name: string; url: string; kind: string }
interface BoardResponse {
    success: boolean;
    data?: {
        topics?: TopicItem[]; categories?: string[]; articles_scanned?: number;
        hotlist?: HotlistItem[]; sources?: SourceItem[]; checked_at?: string;
    };
}
interface DiffusionStep {
    index: number;
    start: string;
    end: string;
    label: string;
    count: number;
    heat: number;
    new_platforms: string[];
    platforms: string[];
    keywords: string[];
}
interface DiffusionResponse {
    success: boolean;
    data?: {
        topic?: string; steps?: DiffusionStep[]; total_articles?: number;
        platforms?: string[]; topics?: string[]; range?: { start: string; end: string };
    };
}

const STEPS_PARAM = 12;
const FRAME_MS = 2200;
const SPEEDS = [1, 2, 4] as const;
type Speed = typeof SPEEDS[number];

export function TopicDiffusion({ days }: { days: number }) {
    const [topics, setTopics] = useState<TopicItem[]>([]);
    const [scanned, setScanned] = useState(0);
    const [hotlist, setHotlist] = useState<HotlistItem[]>([]);
    const [checkedAt, setCheckedAt] = useState('');
    const [sources, setSources] = useState<SourceItem[]>([]);
    const [selected, setSelected] = useState('');
    const [steps, setSteps] = useState<DiffusionStep[]>([]);
    const [platforms, setPlatforms] = useState<string[]>([]);
    const [range, setRange] = useState<{ start: string; end: string }>({ start: '', end: '' });
    const [total, setTotal] = useState(0);
    const [index, setIndex] = useState(0);
    const [playing, setPlaying] = useState(false);
    const [speed, setSpeed] = useState<Speed>(1);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');

    const loadBoard = useCallback(async () => {
        setLoading(true);
        try {
            const res = await apiClient.get<BoardResponse>('/api/analysis/topic-board?limit=2000');
            const list = res.data?.data?.topics ?? [];
            setTopics(list);
            setScanned(res.data?.data?.articles_scanned ?? 0);
            setHotlist(res.data?.data?.hotlist ?? []);
            setCheckedAt(res.data?.data?.checked_at ?? '');
            setSources(res.data?.data?.sources ?? []);
            setSelected((prev) => (prev && list.some((t) => t.topic === prev) ? prev : (list[0]?.topic ?? '')));
            setError('');
        } catch {
            setError('话题看板暂不可用，请稍后重试或刷新页面');
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => { loadBoard(); }, [loadBoard, days]);

    useEffect(() => {
        if (!selected) { setSteps([]); return; }
        let alive = true;
        apiClient.get<DiffusionResponse>(
            `/api/analysis/topic-diffusion?topic=${encodeURIComponent(selected)}&steps=${STEPS_PARAM}&limit=3000`,
        ).then((res) => {
            if (!alive) return;
            const data = res.data?.data;
            setSteps(data?.steps ?? []);
            setPlatforms(data?.platforms ?? []);
            setTotal(data?.total_articles ?? 0);
            setRange(data?.range ?? { start: '', end: '' });
            setIndex(0);
            setPlaying(false);
        }).catch(() => { if (alive) setSteps([]); });
        return () => { alive = false; };
    }, [selected]);

    useEffect(() => {
        if (!playing || steps.length === 0) return;
        const timer = window.setInterval(() => {
            setIndex((prev) => {
                if (prev >= steps.length - 1) { setPlaying(false); return prev; }
                return prev + 1;
            });
        }, FRAME_MS / speed);
        return () => window.clearInterval(timer);
    }, [playing, speed, steps.length]);

    const current = steps[index] ?? null;
    const maxHeat = useMemo(() => Math.max(1, ...steps.map((s) => s.heat)), [steps]);
    const activeTopic = topics.find((t) => t.topic === selected);

    return (
        <div className="card topic-diffusion">
            <div className="card-header topic-diffusion-header">
                <div>
                    <h3 className="card-title"><Radar size={16} strokeWidth={2} />话题扩散推演</h3>
                    <p className="topic-diffusion-sub">按确定性规则给各平台热搜/速报分类，再按真实发布时间回放话题的跨平台扩散</p>
                </div>
                <span className="topic-diffusion-caliber">
                    <Activity size={13} strokeWidth={1.8} />已扫描 {scanned.toLocaleString()} 篇真实文章 · {topics.length} 个话题分类
                </span>
            </div>
            <div className="card-body">
                {error && <div className="topic-diffusion-error">{error}</div>}
                {loading ? (
                    <div className="loading-center"><div className="spinner" /><span>加载中…</span></div>
                ) : topics.length === 0 ? (
                    <div className="topic-diffusion-empty">
                        暂无可推演的话题，请先在数据源或热榜监控中采集真实内容。
                        <button type="button" className="btn btn-sm btn-outline" onClick={loadBoard}>重新加载</button>
                    </div>
                ) : (
                    <>
                        <div className="topic-chip-row" role="group" aria-label="话题分类">
                            {topics.map((item) => (
                                <button
                                    key={item.topic}
                                    type="button"
                                    className={`topic-chip${selected === item.topic ? ' is-active' : ''}`}
                                    aria-pressed={selected === item.topic}
                                    onClick={() => setSelected(item.topic)}
                                >
                                    <Tag size={12} strokeWidth={1.8} />{item.topic}
                                    <span className="topic-chip-count">{item.article_count}</span>
                                </button>
                            ))}
                        </div>

                        <div className="topic-diffusion-meta">
                            <span>当前话题：<strong>{selected}</strong></span>
                            <span>真实文章 <strong>{total.toLocaleString()}</strong> 篇</span>
                            <span>覆盖平台 <strong>{platforms.length}</strong> 个</span>
                            <span>时间范围 <strong>{range.start ? `${range.start.slice(5, 16)} ~ ${range.end.slice(5, 16)}` : '暂无'}</strong></span>
                        </div>

                        <div className="topic-timeline" aria-label="话题扩散时间切片">
                            {steps.map((step, i) => (
                                <button
                                    key={step.index}
                                    type="button"
                                    className={`topic-step${i === index ? ' is-active' : ''}${i < index ? ' is-past' : ''}`}
                                    title={`${step.label} · 文章 ${step.count} · 互动 ${step.heat} · 累计平台 ${step.platforms.join('/')}`}
                                    onClick={() => { setIndex(i); setPlaying(false); }}
                                >
                                    <span className="topic-step-bar" style={{ height: `${Math.max(6, step.heat / maxHeat * 56)}px` }} />
                                    <span className="topic-step-label">{step.start.slice(5, 10)}</span>
                                </button>
                            ))}
                        </div>

                        <div className="topic-controls">
                            <button
                                type="button"
                                className="btn btn-sm btn-primary"
                                disabled={steps.length === 0}
                                onClick={() => { if (index >= steps.length - 1) setIndex(0); setPlaying(!playing); }}
                            >
                                {playing ? <Pause size={13} /> : <Play size={13} />}{playing ? '暂停推演' : '播放推演'}
                            </button>
                            <input
                                type="range" min={0} max={Math.max(0, steps.length - 1)} value={index}
                                disabled={steps.length === 0} aria-label="话题推演时间轴"
                                onChange={(e) => { setIndex(Number(e.target.value)); setPlaying(false); }}
                            />
                            <span className="topic-step-text">
                                {current ? `第 ${index + 1}/${steps.length} 步 · ${current.label}` : '暂无扩散数据'}
                            </span>
                            <div className="topic-speed" role="group" aria-label="播放倍速">
                                {SPEEDS.map((value) => (
                                    <button key={value} type="button"
                                        className={`topic-speed-btn${speed === value ? ' is-active' : ''}`}
                                        aria-pressed={speed === value} onClick={() => setSpeed(value)}>{value} x</button>
                                ))}
                            </div>
                        </div>

                        <div className="topic-spread">
                            <div className="topic-spread-title">累计覆盖平台（真实来源）</div>
                            <div className="topic-platform-row">
                                {(current?.platforms ?? []).map((name) => (
                                    <span key={name} className={`topic-platform${current?.new_platforms.includes(name) ? ' is-new' : ''}`}>
                                        {name}{current?.new_platforms.includes(name) ? ' · 本步新增' : ''}
                                    </span>
                                ))}
                                {!current && <span className="topic-platform-hint">该话题暂无可回放的真实时间切片</span>}
                            </div>
                            <div className="topic-step-detail">
                                本步新增文章 <strong>{current?.count ?? 0}</strong> 篇 · 公开互动量 <strong>{(current?.heat ?? 0).toLocaleString()}</strong>
                                {activeTopic?.first_seen ? ` · 话题首见 ${activeTopic.first_seen.slice(0, 16)}` : ''}
                            </div>
                            {!!current?.keywords.length && (
                                <div className="topic-keywords">
                                    {current.keywords.map((word) => <span key={word} className="topic-keyword">{word.slice(0, 42)}</span>)}
                                </div>
                            )}
                        </div>
                        {hotlist.length > 0 && (
                            <div className="topic-hotlist">
                                <div className="topic-spread-title">
                                    各平台热搜榜实时快照（{hotlist[0].checked_at || checkedAt || '最近一轮巡检'} · 共 {hotlist.length} 条）
                                </div>
                                <div className="topic-hotlist-row">
                                    {hotlist.slice(0, 8).map((item, i) => (
                                        <a key={`${item.platform}-${item.keyword}-${i}`}
                                            className={`topic-hot-item${item.url ? ' is-link' : ''}`}
                                            href={item.url || undefined} target="_blank" rel="noreferrer"
                                            title={item.url ? `查看原文：${item.keyword}` : item.keyword}>
                                            <em>{item.topic}</em>{item.platform} · {item.keyword.slice(0, 16)}
                                            <b>{item.traffic_index.toFixed(0)}</b>
                                        </a>
                                    ))}
                                </div>
                            </div>
                        )}

                        {sources.length > 0 && (
                            <div className="topic-sources">
                                <div className="topic-spread-title">数据源入口 · 一键查看原文</div>
                                <div className="topic-source-row">
                                    {sources.map((item) => (
                                        <a key={item.url} className="topic-source-link" href={item.url}
                                            target="_blank" rel="noreferrer" title={item.url}>
                                            <span className="topic-source-kind">{item.kind}</span>{item.name} ↗
                                        </a>
                                    ))}
                                </div>
                            </div>
                        )}
                        <p className="topic-diffusion-foot">
                            口径说明：话题分类、平台、时间与互动量全部来自真实入库文章与真实热榜探测；时间切片由该话题真实首末发布时间等分得到，未推测扩散路径或坐标。
                        </p>
                    </>
                )}
            </div>
        </div>
    );
}
