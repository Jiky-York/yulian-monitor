import React from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { useAuthStore } from '../store/auth';
import { LayoutDashboard, Files, Users, Power, Eye, TrendingUp, Target, Activity, AlertTriangle, FileText, Settings, Globe2 } from 'lucide-react';

interface LayoutProps { children: React.ReactNode; title?: string; }

const navItems = [
    { icon: LayoutDashboard, label: '系统首页', to: '/', end: true },
    { icon: Globe2, label: '全局态势', to: '/map' },
    { icon: Activity, label: '指挥沙盘', to: '/events' },
    { icon: TrendingUp, label: '多源数据', to: '/analysis' },
    { icon: FileText, label: '动态报告', to: '/reports' },
    { icon: Target, label: '无人机巡航', to: '/hotspots' },
    { icon: AlertTriangle, label: '预警规则', to: '/alerts' },
    { icon: Files, label: '数据采集', to: '/articles' },
];

const adminItems = [
    { icon: Users, label: '用户管理', to: '/admin' },
    { icon: Settings, label: '系统设置', to: '/settings' },
];

export function Layout({ children, title }: LayoutProps) {
    const { username, role, logout } = useAuthStore();
    const navigate = useNavigate();
    const location = useLocation();

    const currentTitle = title ?? navItems.find((item) => {
        if (item.to === '/') return location.pathname === '/';
        return location.pathname === item.to || location.pathname.startsWith(`${item.to}/`);
    })?.label ?? '控制台';

    const handleLogout = () => {
        logout();
        navigate('/login');
    };

    return (
        <div className="layout">
            {/* ── Sidebar ── */}
            <aside className="sidebar">
                <div className="sidebar-logo">
                    <Eye className="logo-icon" strokeWidth={2} />
                    <div className="logo-text">宇澜智联</div>
                </div>

                <nav className="sidebar-nav">
                    <div className="nav-section-title">核心业务</div>
                    {navItems.map((item) => {
                        const Icon = item.icon;
                        return (
                            <NavLink
                                key={item.to}
                                to={item.to}
                                end={item.end}
                                className={({ isActive }) => `nav-item${isActive ? ' active' : ''}`}
                            >
                                <Icon className="nav-icon" />
                                {item.label}
                            </NavLink>
                        );
                    })}

                    {role === 'admin' && (
                        <>
                            <div className="nav-section-title">系统配置</div>
                            {adminItems.map((item) => {
                                const Icon = item.icon;
                                return (
                                    <NavLink
                                        key={item.to}
                                        to={item.to}
                                        className={({ isActive }) => `nav-item${isActive ? ' active' : ''}`}
                                    >
                                        <Icon className="nav-icon" />
                                        {item.label}
                                    </NavLink>
                                );
                            })}
                        </>
                    )}
                </nav>

                <div className="sidebar-footer">
                    <div className="user-badge">
                        <div className="user-avatar">
                            {username?.[0]?.toUpperCase() ?? 'A'}
                        </div>
                        <div className="user-info">
                            <div className="user-name">{username ?? '管理员'}</div>
                            <div className="user-role">{role === 'admin' ? '系统管理员' : '普通用户'}</div>
                        </div>
                        <button className="logout-btn" onClick={handleLogout} title="退出登录">
                            <Power size={16} strokeWidth={1.5} />
                        </button>
                    </div>
                </div>
            </aside>

            {/* ── Main ── */}
            <div className="main-area">
                <header className="top-header">
                    <div className="header-breadcrumb">
                        <span className="header-breadcrumb-item">宇澜智联·灾害信息时空核验与分级响应系统</span>
                        <span className="header-breadcrumb-separator">/</span>
                        <span className="header-breadcrumb-current">{currentTitle}</span>
                    </div>
                    <div className="header-meta">
                        <div className="status-dot" />
                        <span className="status-text">状态：正常运行</span>
                    </div>
                </header>
                <main className="page-content">{children}</main>
            </div>
        </div>
    );
}

export default Layout;
