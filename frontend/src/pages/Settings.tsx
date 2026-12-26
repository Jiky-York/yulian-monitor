import { useEffect, useState } from 'react';
import Layout from '../components/Layout';
import { api } from '../api/client';
import type { SystemSettings } from '../api/client';

export default function Settings() {
    const [settings, setSettings] = useState<SystemSettings | null>(null);
    const [form, setForm] = useState({
        jwt_expire_minutes: 1440,
        ai_base_url: '',
        ai_model: '',
        log_level: 'INFO',
        cors_origins: '',
    });
    const [loading, setLoading] = useState(true);
    const [saving, setSaving] = useState(false);
    const [msg, setMsg] = useState('');

    const showMsg = (text: string) => {
        setMsg(text);
        window.setTimeout(() => setMsg(''), 3500);
    };

    const fetchSettings = async () => {
        setLoading(true);
        try {
            const { data } = await api.getSystemSettings();
            setSettings(data);
            setForm({
                jwt_expire_minutes: data.jwt_expire_minutes,
                ai_base_url: data.ai_base_url,
                ai_model: data.ai_model,
                log_level: data.log_level,
                cors_origins: data.cors_origins,
            });
        } catch (e: unknown) {
            const d = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
            showMsg('⚠ ' + (d ?? '加载系统设置失败'));
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        void fetchSettings();
    }, []);

    const handleSave = async () => {
        if (form.jwt_expire_minutes <= 0) {
            showMsg('⚠ JWT有效期需为正整数');
            return;
        }
        if (!form.ai_base_url.trim() || !form.ai_model.trim() || !form.log_level.trim() || !form.cors_origins.trim()) {
            showMsg('⚠ 请完整填写系统参数');
            return;
        }

        setSaving(true);
        try {
            const { data } = await api.updateSystemSettings({
                jwt_expire_minutes: form.jwt_expire_minutes,
                ai_base_url: form.ai_base_url.trim(),
                ai_model: form.ai_model.trim(),
                log_level: form.log_level.trim().toUpperCase(),
                cors_origins: form.cors_origins.trim(),
            });
            setSettings(data);
            showMsg('✓ 系统设置已保存（当前进程立即生效）');
        } catch (e: unknown) {
            const d = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
            showMsg('⚠ ' + (d ?? '保存失败'));
        } finally {
            setSaving(false);
        }
    };

    return (
        <Layout title="系统设置">
            {msg && (
                <div className="toast-container">
                    <div className={`toast ${msg.startsWith('⚠') ? 'toast-error' : 'toast-success'}`}>{msg}</div>
                </div>
            )}

            <div className="flex-between mb-16">
                <div>
                    <h3 className="card-title">运行参数</h3>
                    <p className="text-sm text-muted mt-8">管理JWT、AI模型、日志级别、跨域白名单等关键系统配置</p>
                </div>
                <span className="badge badge-admin">⚙ 管理员配置</span>
            </div>

            {loading ? (
                <div className="loading-center"><div className="spinner" /><span>加载中…</span></div>
            ) : (
                <div className="grid-2" style={{ alignItems: 'start' }}>
                    <div className="card">
                        <div className="card-header">
                            <h3 className="card-title">认证与访问控制</h3>
                        </div>
                        <div className="card-body">
                            <div className="form-group">
                                <label className="form-label">JWT算法（只读）</label>
                                <input className="form-input" value={settings?.jwt_algorithm ?? '-'} disabled />
                            </div>

                            <div className="form-group mt-16">
                                <label className="form-label">JWT有效期（分钟）</label>
                                <input
                                    type="number"
                                    min={1}
                                    className="form-input"
                                    value={form.jwt_expire_minutes}
                                    onChange={(e) => setForm((prev) => ({ ...prev, jwt_expire_minutes: Number(e.target.value) }))}
                                />
                            </div>

                            <div className="form-group mt-16">
                                <label className="form-label">CORS白名单（逗号分隔）</label>
                                <input
                                    className="form-input"
                                    value={form.cors_origins}
                                    onChange={(e) => setForm((prev) => ({ ...prev, cors_origins: e.target.value }))}
                                    placeholder="http://localhost:5173,http://127.0.0.1:5173"
                                />
                            </div>
                        </div>
                    </div>

                    <div className="card">
                        <div className="card-header">
                            <h3 className="card-title">AI与系统运行</h3>
                        </div>
                        <div className="card-body">
                            <div className="form-group">
                                <label className="form-label">AI Base URL</label>
                                <input
                                    className="form-input"
                                    value={form.ai_base_url}
                                    onChange={(e) => setForm((prev) => ({ ...prev, ai_base_url: e.target.value }))}
                                />
                            </div>

                            <div className="form-group mt-16">
                                <label className="form-label">AI模型</label>
                                <input
                                    className="form-input"
                                    value={form.ai_model}
                                    onChange={(e) => setForm((prev) => ({ ...prev, ai_model: e.target.value }))}
                                />
                            </div>

                            <div className="form-group mt-16">
                                <label className="form-label">日志级别</label>
                                <select
                                    className="form-input"
                                    value={form.log_level}
                                    onChange={(e) => setForm((prev) => ({ ...prev, log_level: e.target.value }))}
                                >
                                    <option value="DEBUG">DEBUG</option>
                                    <option value="INFO">INFO</option>
                                    <option value="WARNING">WARNING</option>
                                    <option value="ERROR">ERROR</option>
                                </select>
                            </div>

                            <div className="mt-16" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                                <span className="text-sm text-muted">AI API Key 状态</span>
                                <span className={`badge ${settings?.has_ai_api_key ? 'badge-active' : 'badge-inactive'}`}>
                                    {settings?.has_ai_api_key ? '已配置' : '未配置'}
                                </span>
                            </div>
                        </div>
                    </div>
                </div>
            )}

            {!loading && (
                <div className="mt-16" style={{ display: 'flex', justifyContent: 'flex-end' }}>
                    <button className="btn btn-primary" onClick={handleSave} disabled={saving}>
                        {saving ? '保存中…' : '保存设置'}
                    </button>
                </div>
            )}
        </Layout>
    );
}
