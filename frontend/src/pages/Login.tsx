import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuthStore } from '../store/auth';
import { Shield } from 'lucide-react';

export default function Login() {
    const [mode, setMode] = useState<'login' | 'register'>('login');
    const [username, setUsername] = useState('');
    const [email, setEmail] = useState('');
    const [password, setPassword] = useState('');
    const [confirmPassword, setConfirmPassword] = useState('');
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState('');
    const { login, register } = useAuthStore();
    const navigate = useNavigate();

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        if (mode === 'login' && (!username || !password)) {
            setError('请输入用户名和密码');
            return;
        }
        if (mode === 'register') {
            if (!username || !email || !password) {
                setError('请完整填写注册信息');
                return;
            }
            if (password.length < 8) {
                setError('密码至少8位');
                return;
            }
            if (password !== confirmPassword) {
                setError('两次输入密码不一致');
                return;
            }
        }
        setLoading(true); setError('');
        try {
            if (mode === 'login') {
                await login(username, password);
            } else {
                await register({ username, email, password });
            }
            navigate('/');
        } catch (err: unknown) {
            const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
            setError(msg ?? (mode === 'login' ? '登录失败，请检查用户名和密码' : '注册失败，请检查输入信息'));
        } finally {
            setLoading(false);
        }
    };

    return (
        <div style={{
            minHeight: '100vh',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            background: '#F7F8FA',
            position: 'relative'
        }}>
            {/* 背景装饰网格 */}
            <div style={{
                position: 'absolute',
                inset: 0,
                backgroundImage: 'linear-gradient(rgba(209, 213, 219, 0.3) 1px, transparent 1px), linear-gradient(90deg, rgba(209, 213, 219, 0.3) 1px, transparent 1px)',
                backgroundSize: '40px 40px',
                opacity: 0.4,
                pointerEvents: 'none'
            }} />

            <div style={{
                position: 'relative',
                width: '100%',
                maxWidth: '420px',
                margin: '0 20px',
                background: '#FFFFFF',
                borderRadius: '8px',
                border: '1px solid rgba(209, 213, 219, 0.8)',
                boxShadow: '0 8px 24px rgba(15, 23, 42, 0.08)',
                padding: '48px 40px'
            }}>
                {/* Logo */}
                <div style={{ textAlign: 'center', marginBottom: '36px' }}>
                    <div style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        width: '56px',
                        height: '56px',
                        background: '#0F172A',
                        borderRadius: '8px',
                        marginBottom: '16px'
                    }}>
                        <Shield size={28} color="white" strokeWidth={2} />
                    </div>
                    <h1 style={{
                        fontSize: '24px',
                        fontWeight: '700',
                        color: '#111827',
                        marginBottom: '6px',
                        letterSpacing: '-0.02em'
                    }}>宇澜智联</h1>
                    <p style={{
                        fontSize: '13px',
                        color: '#6B7280',
                        fontWeight: '500'
                    }}>灾害信息时空核验与分级响应系统</p>
                </div>

                {/* Tab切换 */}
                <div style={{
                    display: 'flex',
                    gap: '8px',
                    marginBottom: '28px',
                    borderBottom: '1px solid #E5E7EB'
                }}>
                    <button
                        type="button"
                        onClick={() => { setMode('login'); setError(''); }}
                        style={{
                            flex: 1,
                            padding: '12px',
                            border: 'none',
                            background: 'transparent',
                            fontSize: '14px',
                            fontWeight: '600',
                            color: mode === 'login' ? '#111827' : '#6B7280',
                            cursor: 'pointer',
                            borderBottom: mode === 'login' ? '2px solid #0F172A' : 'none',
                            marginBottom: '-1px',
                            transition: 'all 0.2s'
                        }}
                    >
                        登录
                    </button>
                    <button
                        type="button"
                        onClick={() => { setMode('register'); setError(''); }}
                        style={{
                            flex: 1,
                            padding: '12px',
                            border: 'none',
                            background: 'transparent',
                            fontSize: '14px',
                            fontWeight: '600',
                            color: mode === 'register' ? '#111827' : '#6B7280',
                            cursor: 'pointer',
                            borderBottom: mode === 'register' ? '2px solid #0F172A' : 'none',
                            marginBottom: '-1px',
                            transition: 'all 0.2s'
                        }}
                    >
                        注册
                    </button>
                </div>

                <form onSubmit={handleSubmit}>
                    {error && (
                        <div style={{
                            padding: '12px 14px',
                            background: 'rgba(220, 38, 38, 0.08)',
                            border: '1px solid rgba(220, 38, 38, 0.2)',
                            borderRadius: '8px',
                            color: '#DC2626',
                            fontSize: '13px',
                            marginBottom: '20px',
                            fontWeight: '500'
                        }}>
                            {error}
                        </div>
                    )}

                    <div style={{ marginBottom: '18px' }}>
                        <label style={{
                            display: 'block',
                            fontSize: '13px',
                            fontWeight: '600',
                            color: '#374151',
                            marginBottom: '8px'
                        }}>用户名</label>
                        <input
                            id="username"
                            value={username}
                            onChange={(e) => setUsername(e.target.value)}
                            placeholder="请输入用户名"
                            autoFocus
                            style={{
                                width: '100%',
                                padding: '12px 14px',
                                border: '1px solid rgba(209, 213, 219, 0.8)',
                                borderRadius: '8px',
                                fontSize: '14px',
                                outline: 'none',
                                transition: 'all 0.2s',
                                boxSizing: 'border-box',
                                background: '#FFFFFF'
                            }}
                            onFocus={(e) => {
                                e.target.style.borderColor = '#0F172A';
                                e.target.style.boxShadow = '0 0 0 3px rgba(15, 23, 42, 0.06)';
                            }}
                            onBlur={(e) => {
                                e.target.style.borderColor = 'rgba(209, 213, 219, 0.8)';
                                e.target.style.boxShadow = 'none';
                            }}
                        />
                    </div>

                    {mode === 'register' && (
                        <div style={{ marginBottom: '18px' }}>
                            <label style={{
                                display: 'block',
                                fontSize: '13px',
                                fontWeight: '600',
                                color: '#374151',
                                marginBottom: '8px'
                            }}>邮箱</label>
                            <input
                                id="email"
                                type="email"
                                value={email}
                                onChange={(e) => setEmail(e.target.value)}
                                placeholder="请输入邮箱"
                                style={{
                                    width: '100%',
                                    padding: '12px 14px',
                                    border: '1px solid rgba(209, 213, 219, 0.8)',
                                    borderRadius: '8px',
                                    fontSize: '14px',
                                    outline: 'none',
                                    transition: 'all 0.2s',
                                    boxSizing: 'border-box',
                                    background: '#FFFFFF'
                                }}
                                onFocus={(e) => {
                                    e.target.style.borderColor = '#0F172A';
                                    e.target.style.boxShadow = '0 0 0 3px rgba(15, 23, 42, 0.06)';
                                }}
                                onBlur={(e) => {
                                    e.target.style.borderColor = 'rgba(209, 213, 219, 0.8)';
                                    e.target.style.boxShadow = 'none';
                                }}
                            />
                        </div>
                    )}

                    <div style={{ marginBottom: '18px' }}>
                        <label style={{
                            display: 'block',
                            fontSize: '13px',
                            fontWeight: '600',
                            color: '#374151',
                            marginBottom: '8px'
                        }}>密码</label>
                        <input
                            id="password"
                            type="password"
                            value={password}
                            onChange={(e) => setPassword(e.target.value)}
                            placeholder="请输入密码"
                            style={{
                                width: '100%',
                                padding: '12px 14px',
                                border: '1px solid rgba(209, 213, 219, 0.8)',
                                borderRadius: '8px',
                                fontSize: '14px',
                                outline: 'none',
                                transition: 'all 0.2s',
                                boxSizing: 'border-box',
                                background: '#FFFFFF'
                            }}
                            onFocus={(e) => {
                                e.target.style.borderColor = '#0F172A';
                                e.target.style.boxShadow = '0 0 0 3px rgba(15, 23, 42, 0.06)';
                            }}
                            onBlur={(e) => {
                                e.target.style.borderColor = 'rgba(209, 213, 219, 0.8)';
                                e.target.style.boxShadow = 'none';
                            }}
                        />
                    </div>

                    {mode === 'register' && (
                        <div style={{ marginBottom: '18px' }}>
                            <label style={{
                                display: 'block',
                                fontSize: '13px',
                                fontWeight: '600',
                                color: '#374151',
                                marginBottom: '8px'
                            }}>确认密码</label>
                            <input
                                id="confirm-password"
                                type="password"
                                value={confirmPassword}
                                onChange={(e) => setConfirmPassword(e.target.value)}
                                placeholder="请再次输入密码"
                                style={{
                                    width: '100%',
                                    padding: '12px 14px',
                                    border: '1px solid rgba(209, 213, 219, 0.8)',
                                    borderRadius: '8px',
                                    fontSize: '14px',
                                    outline: 'none',
                                    transition: 'all 0.2s',
                                    boxSizing: 'border-box',
                                    background: '#FFFFFF'
                                }}
                                onFocus={(e) => {
                                    e.target.style.borderColor = '#0F172A';
                                    e.target.style.boxShadow = '0 0 0 3px rgba(15, 23, 42, 0.06)';
                                }}
                                onBlur={(e) => {
                                    e.target.style.borderColor = 'rgba(209, 213, 219, 0.8)';
                                    e.target.style.boxShadow = 'none';
                                }}
                            />
                        </div>
                    )}

                    <button
                        id="login-btn"
                        type="submit"
                        disabled={loading}
                        style={{
                            width: '100%',
                            padding: '14px',
                            border: 'none',
                            borderRadius: '8px',
                            fontSize: '14px',
                            fontWeight: '600',
                            color: 'white',
                            background: loading ? '#9CA3AF' : '#0F172A',
                            cursor: loading ? 'not-allowed' : 'pointer',
                            transition: 'all 0.2s',
                            boxShadow: loading ? 'none' : '0 4px 6px -1px rgba(0, 0, 0, 0.05)',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            gap: '8px',
                            marginTop: '24px'
                        }}
                        onMouseEnter={(e) => {
                            if (!loading) {
                                e.currentTarget.style.background = '#1E293B';
                            }
                        }}
                        onMouseLeave={(e) => {
                            if (!loading) {
                                e.currentTarget.style.background = '#0F172A';
                            }
                        }}
                    >
                        {loading ? (
                            <>
                                <svg style={{ width: 18, height: 18, animation: 'spin 0.75s linear infinite' }} xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
                                    <circle style={{ opacity: 0.25 }} cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
                                    <path style={{ opacity: 0.75 }} fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
                                </svg>
                                认证中
                            </>
                        ) : (mode === 'login' ? '登 录' : '注 册')}
                    </button>
                </form>

                <p style={{
                    textAlign: 'center',
                    marginTop: '28px',
                    fontSize: '11px',
                    color: '#9CA3AF',
                    letterSpacing: '0.02em',
                    fontWeight: '500'
                }}>
                    基于ERNIE的社交媒体灾害信息时空核验与分级响应系统
                </p>
            </div>

            <style>{`
                @keyframes spin {
                    to { transform: rotate(360deg); }
                }
            `}</style>
        </div>
    );
}
