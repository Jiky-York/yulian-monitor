import { useEffect, useState } from 'react';
import { Layout } from '../components/Layout';
import { api } from '../api/client';
import type { WarningRule } from '../api/client';
import { useAuthStore } from '../store/auth';
import { formatDateInBeijing } from '../utils/datetime';

const PLATFORMS = ['微博', '抖音', '小红书'];

function RuleModal({
    rule, onClose, onSave,
}: {
    rule: Partial<WarningRule> | null;
    onClose: () => void;
    onSave: (d: Omit<WarningRule, 'id' | 'created_at'>) => Promise<void>;
}) {
    const [name, setName] = useState(rule?.name ?? '');
    const [keywords, setKeywords] = useState<string[]>(rule?.keywords ?? []);
    const [kwInput, setKwInput] = useState('');
    const [platforms, setPlatforms] = useState<string[]>(rule?.platforms ?? PLATFORMS);
    const [threshold, setThreshold] = useState(rule?.threshold ?? 1);
    const [riskThreshold, setRiskThreshold] = useState(rule?.risk_threshold ?? 0);
    const [sentimentThreshold, setSentimentThreshold] = useState(rule?.sentiment_threshold ?? 0);
    const [enabled, setEnabled] = useState(rule?.enabled ?? true);
    const [saving, setSaving] = useState(false);
    const [err, setErr] = useState('');

    const addKw = () => {
        const v = kwInput.trim();
        if (v && !keywords.includes(v)) { setKeywords([...keywords, v]); setKwInput(''); }
    };
    const removeKw = (k: string) => setKeywords(keywords.filter((x) => x !== k));
    const togglePlatform = (p: string) => {
        setPlatforms(platforms.includes(p) ? platforms.filter((x) => x !== p) : [...platforms, p]);
    };

    const handleSave = async () => {
        if (!name.trim()) { setErr('请输入规则名称'); return; }
        if (keywords.length === 0) { setErr('请至少添加一个关键词'); return; }
        setSaving(true); setErr('');
        try {
            await onSave({
                name,
                keywords,
                platforms,
                threshold,
                risk_threshold: riskThreshold,
                sentiment_threshold: sentimentThreshold,
                enabled,
            });
            onClose();
        } catch (e: unknown) {
            const msg = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
            setErr(msg ?? '保存失败');
        } finally {
            setSaving(false);
        }
    };

    return (
        <div className="modal-overlay" onClick={onClose}>
            <div className="modal" onClick={(e) => e.stopPropagation()}>
                <div className="modal-header">
                    <span className="modal-title">{rule?.id ? '编辑规则' : '新建规则'}</span>
                    <button className="modal-close btn" onClick={onClose}>✕</button>
                </div>
                <div className="modal-body">
                    {err && <div className="login-error">⚠ {err}</div>}

                    <div className="form-group">
                        <label className="form-label">规则名称</label>
                        <input className="form-input" value={name} onChange={(e) => setName(e.target.value)} placeholder="如：洪灾预警" />
                    </div>

                    <div className="form-group">
                        <label className="form-label">关键词（回车添加）</label>
                        <div className="flex gap-8">
                            <input className="form-input" value={kwInput}
                                onChange={(e) => setKwInput(e.target.value)}
                                onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), addKw())}
                                placeholder="输入关键词" />
                            <button className="btn btn-outline" onClick={addKw}>添加</button>
                        </div>
                        <div className="flex gap-8 mt-8" style={{ flexWrap: 'wrap' }}>
                            {keywords.map((k) => (
                                <span key={k} className="tag">
                                    {k} <span className="tag-remove" onClick={() => removeKw(k)}>×</span>
                                </span>
                            ))}
                        </div>
                    </div>

                    <div className="form-group">
                        <label className="form-label">监控平台</label>
                        <div className="flex gap-8">
                            {PLATFORMS.map((p) => (
                                <button
                                    key={p}
                                    className={`btn ${platforms.includes(p) ? 'btn-primary' : 'btn-outline'} btn-sm`}
                                    onClick={() => togglePlatform(p)}
                                >{p}</button>
                            ))}
                        </div>
                    </div>

                    <div className="grid-2">
                        <div className="form-group">
                            <label className="form-label">触发阈值（条）</label>
                            <input type="number" className="form-input" min={1} value={threshold}
                                onChange={(e) => setThreshold(Number(e.target.value))} />
                        </div>
                        <div className="form-group">
                            <label className="form-label">风险阈值</label>
                            <input
                                type="number"
                                className="form-input"
                                step="0.1"
                                value={riskThreshold}
                                onChange={(e) => setRiskThreshold(Number(e.target.value))}
                            />
                        </div>
                    </div>

                    <div className="grid-2">
                        <div className="form-group">
                            <label className="form-label">情绪阈值</label>
                            <input
                                type="number"
                                className="form-input"
                                step="0.1"
                                value={sentimentThreshold}
                                onChange={(e) => setSentimentThreshold(Number(e.target.value))}
                            />
                        </div>
                        <div className="form-group">
                            <label className="form-label">启用状态</label>
                            <div className="flex" style={{ alignItems: 'center', gap: 10, height: 36 }}>
                                <label className="switch">
                                    <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
                                    <span className="switch-slider" />
                                </label>
                                <span className="text-sm text-muted">{enabled ? '已启用' : '已禁用'}</span>
                            </div>
                        </div>
                    </div>
                </div>
                <div className="modal-footer">
                    <button className="btn btn-outline" onClick={onClose}>取消</button>
                    <button className="btn btn-primary" onClick={handleSave} disabled={saving}>
                        {saving ? '保存中…' : '保存规则'}
                    </button>
                </div>
            </div>
        </div>
    );
}

export default function Alerts() {
    const { role } = useAuthStore();
    const [rules, setRules] = useState<WarningRule[]>([]);
    const [loading, setLoading] = useState(true);
    const [editTarget, setEditTarget] = useState<Partial<WarningRule> | null | undefined>(undefined);
    const [deleting, setDeleting] = useState<number | null>(null);

    const fetchRules = async () => {
        try {
            const { data } = await api.getWarningRules({ skip: 0, limit: 100 });
            setRules(data.data.items);
        }
        finally { setLoading(false); }
    };

    useEffect(() => { fetchRules(); }, []);

    const handleSave = async (d: Omit<WarningRule, 'id' | 'created_at'>) => {
        if (editTarget?.id) {
            await api.updateWarningRule(editTarget.id, d);
        } else {
            await api.createWarningRule(d);
        }
        fetchRules();
    };

    const handleToggle = async (rule: WarningRule) => {
        await api.updateWarningRule(rule.id, { enabled: !rule.enabled });
        fetchRules();
    };

    const handleDelete = async (id: number) => {
        setDeleting(id);
        try { await api.deleteWarningRule(id); fetchRules(); }
        finally { setDeleting(null); }
    };

    return (
        <Layout title="预警规则">
            <div className="flex-between mb-16">
                <div>
                    <h1 className="text-2xl font-bold text-gray-900">预警规则</h1>
                    <p className="mt-1 text-sm text-gray-500">
                      配置关键词、平台范围、触发阈值，实现I-IV级响应智能建议
                    </p>
                </div>
                {role === 'admin' && (
                    <button className="btn btn-primary" onClick={() => setEditTarget(null)}>
                        ＋ 新建规则
                    </button>
                )}
            </div>

            {loading ? (
                <div className="loading-center"><div className="spinner" /><span>加载中…</span></div>
            ) : rules.length === 0 ? (
                <div className="empty-state">
                    <div className="empty-icon">🔕</div>
                    <div className="empty-title">暂无告警规则</div>
                    {role === 'admin' && <div className="empty-desc">点击右上角「新建规则」开始配置</div>}
                </div>
            ) : (
                <div className="card">
                    <div className="table-wrap">
                        <table>
                            <thead>
                                <tr>
                                    <th>规则名称</th>
                                    <th>关键词</th>
                                    <th>平台</th>
                                    <th>阈值</th>
                                    <th>状态</th>
                                    <th>创建时间</th>
                                    {role === 'admin' && <th>操作</th>}
                                </tr>
                            </thead>
                            <tbody>
                                {rules.map((rule) => (
                                    <tr key={rule.id}>
                                        <td style={{ fontWeight: 500 }}>{rule.name}</td>
                                        <td>
                                            <div className="flex gap-8" style={{ flexWrap: 'wrap' }}>
                                                {rule.keywords.map((k) => <span key={k} className="tag">{k}</span>)}
                                            </div>
                                        </td>
                                        <td>
                                            <div className="flex gap-8" style={{ flexWrap: 'wrap' }}>
                                                {rule.platforms.map((p) => (
                                                    <span key={p} className="text-sm" style={{ color: 'var(--text-secondary)' }}>{p}</span>
                                                ))}
                                            </div>
                                        </td>
                                        <td className="font-mono">{rule.threshold} 条</td>
                                        <td>
                                            {role === 'admin' ? (
                                                <label className="switch" title={rule.enabled ? '点击禁用' : '点击启用'}>
                                                    <input type="checkbox" checked={rule.enabled} onChange={() => handleToggle(rule)} />
                                                    <span className="switch-slider" />
                                                </label>
                                            ) : (
                                                <span className={`badge ${rule.enabled ? 'badge-active' : 'badge-inactive'}`}>
                                                    {rule.enabled ? '启用' : '禁用'}
                                                </span>
                                            )}
                                        </td>
                                        <td className="text-muted text-sm">{formatDateInBeijing(rule.created_at)}</td>
                                        {role === 'admin' && (
                                            <td>
                                                <div className="flex gap-8">
                                                    <button className="btn btn-outline btn-sm btn-icon" onClick={() => setEditTarget(rule)}>✏️</button>
                                                    <button
                                                        className="btn btn-danger btn-sm btn-icon"
                                                        onClick={() => handleDelete(rule.id)}
                                                        disabled={deleting === rule.id}
                                                    >
                                                        {deleting === rule.id ? '…' : '🗑'}
                                                    </button>
                                                </div>
                                            </td>
                                        )}
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </div>
            )}

            {editTarget !== undefined && (
                <RuleModal
                    rule={editTarget}
                    onClose={() => setEditTarget(undefined)}
                    onSave={handleSave}
                />
            )}
        </Layout>
    );
}
