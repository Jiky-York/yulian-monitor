import { useEffect, useState } from 'react';
import { Layout } from '../components/Layout';
import { api } from '../api/client';
import type { UserOut } from '../api/client';
import { formatDateInBeijing, formatDateTimeInBeijing } from '../utils/datetime';

export default function Admin() {
    const [users, setUsers] = useState<UserOut[]>([]);
    const [loading, setLoading] = useState(true);
    const [updatingId, setUpdatingId] = useState<number | null>(null);
    const [deletingId, setDeletingId] = useState<number | null>(null);
    const [msg, setMsg] = useState('');

    const fetchUsers = async () => {
        try { const { data } = await api.getUsers(); setUsers(data); }
        finally { setLoading(false); }
    };
    useEffect(() => { fetchUsers(); }, []);

    const showMsg = (m: string) => { setMsg(m); setTimeout(() => setMsg(''), 3000); };

    const handleToggleActive = async (u: UserOut) => {
        setUpdatingId(u.id);
        try {
            await api.updateUser(u.id, { is_active: !u.is_active });
            fetchUsers();
            showMsg(`✓ 用户 ${u.username} 状态已更新`);
        } finally { setUpdatingId(null); }
    };

    const handleToggleRole = async (u: UserOut) => {
        setUpdatingId(u.id);
        try {
            await api.updateUser(u.id, { role: u.role === 'admin' ? 'user' : 'admin' });
            fetchUsers();
            showMsg(`✓ 用户 ${u.username} 角色已更新`);
        } finally { setUpdatingId(null); }
    };

    const handleDelete = async (u: UserOut) => {
        if (!confirm(`确认删除用户 "${u.username}"？此操作不可恢复。`)) return;
        setDeletingId(u.id);
        try {
            await api.deleteUser(u.id);
            fetchUsers();
            showMsg(`✓ 用户 ${u.username} 已删除`);
        } catch (e: unknown) {
            const d = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
            showMsg('⚠ ' + (d ?? '删除失败'));
        } finally { setDeletingId(null); }
    };

    const handleResetPassword = async (u: UserOut) => {
        const newPassword = prompt(`为用户 ${u.username} 设置新密码（至少8位）`);
        if (!newPassword) return;
        if (newPassword.length < 8) {
            showMsg('⚠ 新密码至少8位');
            return;
        }
        setUpdatingId(u.id);
        try {
            await api.resetUserPassword(u.id, newPassword);
            showMsg(`✓ 用户 ${u.username} 密码已重置`);
        } catch (e: unknown) {
            const d = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
            showMsg('⚠ ' + (d ?? '重置密码失败'));
        } finally {
            setUpdatingId(null);
        }
    };

    return (
        <Layout title="用户管理">
            {msg && (
                <div className="toast-container">
                    <div className={`toast ${msg.startsWith('⚠') ? 'toast-error' : 'toast-success'}`}>
                        {msg}
                    </div>
                </div>
            )}

            <div className="flex-between mb-16">
                <div>
                    <h3 className="card-title">系统用户</h3>
                    <p className="text-sm text-muted mt-8">管理平台用户账号、角色与状态</p>
                </div>
                <span className="badge badge-admin">👑 管理员面板</span>
            </div>

            {loading ? (
                <div className="loading-center"><div className="spinner" /><span>加载中…</span></div>
            ) : users.length === 0 ? (
                <div className="empty-state">
                    <div className="empty-icon">👤</div>
                    <div className="empty-title">暂无用户</div>
                </div>
            ) : (
                <div className="card">
                    <div className="table-wrap">
                        <table>
                            <thead>
                                <tr>
                                    <th>#</th>
                                    <th>用户名</th>
                                    <th>邮箱</th>
                                    <th>角色</th>
                                    <th>状态</th>
                                    <th>注册时间</th>
                                    <th>最后登录</th>
                                    <th>操作</th>
                                </tr>
                            </thead>
                            <tbody>
                                {users.map((u) => (
                                    <tr key={u.id} style={{ opacity: updatingId === u.id || deletingId === u.id ? 0.5 : 1 }}>
                                        <td className="font-mono text-muted">{u.id}</td>
                                        <td style={{ fontWeight: 600 }}>{u.username}</td>
                                        <td className="text-muted text-sm">{u.email}</td>
                                        <td>
                                            <span className={`badge ${u.role === 'admin' ? 'badge-admin' : 'badge-user'}`}>
                                                {u.role === 'admin' ? '👑 管理员' : '👤 用户'}
                                            </span>
                                        </td>
                                        <td>
                                            <label className="switch">
                                                <input
                                                    type="checkbox"
                                                    checked={u.is_active}
                                                    onChange={() => handleToggleActive(u)}
                                                    disabled={updatingId === u.id}
                                                />
                                                <span className="switch-slider" />
                                            </label>
                                        </td>
                                        <td className="text-muted text-sm">{formatDateInBeijing(u.created_at)}</td>
                                        <td className="text-muted text-sm">{u.last_login ? formatDateTimeInBeijing(u.last_login) : '从未'}</td>
                                        <td>
                                            <div className="flex gap-8">
                                                <button
                                                    className={`btn btn-sm ${u.role === 'admin' ? 'btn-outline' : 'btn-outline'}`}
                                                    title={u.role === 'admin' ? '降级为普通用户' : '提升为管理员'}
                                                    onClick={() => handleToggleRole(u)}
                                                    disabled={updatingId === u.id}
                                                >
                                                    {u.role === 'admin' ? '⬇ 降级' : '⬆ 提升'}
                                                </button>
                                                <button
                                                    className="btn btn-outline btn-sm"
                                                    title="重置密码"
                                                    onClick={() => handleResetPassword(u)}
                                                    disabled={updatingId === u.id}
                                                >
                                                    🔐 重置密码
                                                </button>
                                                <button
                                                    className="btn btn-danger btn-sm btn-icon"
                                                    onClick={() => handleDelete(u)}
                                                    disabled={deletingId === u.id}
                                                >
                                                    {deletingId === u.id ? '…' : '🗑'}
                                                </button>
                                            </div>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </div>
            )}
        </Layout>
    );
}
