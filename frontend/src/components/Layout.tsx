import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { useAuthStore } from '../store/auth';
import {
    LayoutDashboard, Files, Users, Power, Eye, TrendingUp, Target, Activity,
    AlertTriangle, FileText, Settings, Globe2, PanelLeftClose, PanelLeftOpen,
    ChevronDown, Compass, Database, ListChecks, Bell, ShieldCheck
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

interface LayoutProps { children: ReactNode; title?: string; }

interface NavItem {
    icon: LucideIcon;
    label: string;
    short: string;
    to: string;
    end?: boolean;
    admin?: boolean;
}

// ── 完整路由表：左侧主导航与分组共用 ─────────────────────────────
const navItems: NavItem[] = [
    { icon: LayoutDashboard, label: '系统首页', short: '首页', to: '/', end: true },
    { icon: Globe2, label: '全局态势', short: '态势', to: '/map' },
    { icon: Activity, label: '指挥沙盘', short: '事件', to: '/events' },
    { icon: FileText, label: '动态报告', short: '报告', to: '/reports' },
    { icon: TrendingUp, label: '多源数据', short: '分析', to: '/analysis' },
    { icon: Target, label: '无人机巡航', short: '巡航', to: '/hotspots' },
    { icon: AlertTriangle, label: '预警规则', short: '预警', to: '/alerts' },
    { icon: Files, label: '数据采集', short: '采集', to: '/articles' },
    { icon: Bell, label: '预警记录', short: '记录', to: '/warnings' },
    { icon: ListChecks, label: '采集任务', short: '任务', to: '/crawler-jobs', admin: true },
    { icon: Users, label: '用户管理', short: '用户', to: '/admin', admin: true },
    { icon: Settings, label: '系统设置', short: '设置', to: '/settings', admin: true },
];

// 主导航：高频业务一级入口，与分组不重复（均非 admin 专属）
const PRIMARY_PATHS = ['/', '/map', '/events', '/reports', '/analysis'];
const primaryItems = PRIMARY_PATHS
    .map((path) => navItems.find((item) => item.to === path))
    .filter((item): item is NavItem => !!item);

// ── 侧栏分组：默认只展开当前路由所属分组 ───────────────────────────
interface RailGroup {
    key: string;
    label: string;
    icon: LucideIcon;
    paths: string[];
    admin?: boolean;
}

const railGroups: RailGroup[] = [
    { key: 'research', label: '研判工具', icon: Compass, paths: ['/hotspots', '/alerts'] },
    { key: 'operation', label: '数据与处置', icon: Database, paths: ['/articles', '/warnings', '/crawler-jobs'] },
    { key: 'system', label: '系统管理', icon: ShieldCheck, paths: ['/admin', '/settings'], admin: true },
];

function isPathActive(to: string, pathname: string) {
    if (to === '/') return pathname === '/';
    return pathname === to || pathname.startsWith(`${to}/`);
}

export function Layout({ children, title }: LayoutProps) {
    const { username, role, logout } = useAuthStore();
    const navigate = useNavigate();
    const location = useLocation();
    const [railCollapsed, setRailCollapsed] = useState(false);
    const [expandedGroup, setExpandedGroup] = useState<string | null>(null);

    const isAdmin = role === 'admin';
    const visibleGroups = railGroups.filter((group) => !group.admin || isAdmin);
    const currentTitle = title ?? navItems.find((item) => isPathActive(item.to, location.pathname))?.label ?? '控制台';

    // 窄屏：强制收起为 64px 图标轨；展开时由 CSS 变为覆盖式侧栏
    useEffect(() => {
        const query = window.matchMedia('(max-width: 900px)');
        const sync = () => setRailCollapsed(query.matches);
        sync();
        query.addEventListener('change', sync);
        return () => query.removeEventListener('change', sync);
    }, []);

    // 路由切换时只展开当前分组；窄屏下自动收起覆盖式侧栏
    useEffect(() => {
        const active = visibleGroups.find((group) =>
            group.paths.some((path) => isPathActive(path, location.pathname)));
        setExpandedGroup(active?.key ?? null);
        if (window.matchMedia('(max-width: 900px)').matches) setRailCollapsed(true);
    }, [location.pathname, isAdmin]);

    const handleLogout = () => {
        logout();
        navigate('/login');
    };

    const handleGroupClick = (key: string) => {
        if (railCollapsed) {
            setRailCollapsed(false);
            setExpandedGroup(key);
            return;
        }
        setExpandedGroup((current) => current === key ? null : key);
    };

    const closeNarrowRail = () => {
        if (window.matchMedia('(max-width: 900px)').matches) setRailCollapsed(true);
    };

    return (
        <div className="layout app-shell">
            {/* ── 顶部仅保留品牌与状态，不承载导航 ── */}
            <header className="app-topbar">
                <div className="topbar-brand">
                    <Eye className="logo-icon" strokeWidth={2} />
                    <div className="topbar-brand-text">
                        <div className="logo-text">宇澜智联</div>
                        <div className="topbar-brand-sub">灾害信息时空核验与分级响应系统</div>
                    </div>
                </div>

                <div className="topbar-actions">
                    <div className="header-meta">
                        <div className="status-dot" />
                        <span className="status-text">状态：正常运行</span>
                    </div>
                    <div className="topbar-user">
                        <div className="user-avatar">{username?.[0]?.toUpperCase() ?? 'A'}</div>
                        <div className="user-info">
                            <div className="user-name">{username ?? '管理员'}</div>
                            <div className="user-role">{isAdmin ? '系统管理员' : '普通用户'}</div>
                        </div>
                        <button className="logout-btn" onClick={handleLogout} title="退出登录" aria-label="退出登录">
                            <Power size={16} strokeWidth={1.5} />
                            <span className="logout-label">退出</span>
                        </button>
                    </div>
                </div>
            </header>

            <div className="app-body">
                {!railCollapsed && (
                    <button
                        className="rail-backdrop"
                        onClick={() => setRailCollapsed(true)}
                        aria-label="收起侧栏"
                    />
                )}
                {/* ── 唯一主导航：一级入口 + 精简分组 ── */}
                <aside className={`side-rail${railCollapsed ? ' is-collapsed' : ''}`}>
                    <nav className="rail-nav" aria-label="主导航">
                        <div className="rail-section-title rail-label">主导航</div>
                        <div className="rail-primary">
                            {primaryItems.map((item) => {
                                const Icon = item.icon;
                                return (
                                    <NavLink
                                        key={item.to}
                                        to={item.to}
                                        end={item.end}
                                        title={item.label}
                                        onClick={closeNarrowRail}
                                        className={({ isActive }) => `rail-item${isActive ? ' active' : ''}`}
                                    >
                                        <Icon className="rail-icon" />
                                        <span className="rail-label">{item.short}</span>
                                    </NavLink>
                                );
                            })}
                        </div>
                        {visibleGroups.map((group) => {
                            const Icon = group.icon;
                            const isOpen = expandedGroup === group.key;
                            const items = group.paths
                                .map((path) => navItems.find((item) => item.to === path))
                                .filter((item): item is NavItem => !!item && (!item.admin || isAdmin));
                            return (
                                <div className="rail-group" key={group.key}>
                                    <button
                                        className={`rail-group-header${isOpen ? ' is-open' : ''}`}
                                        onClick={() => handleGroupClick(group.key)}
                                        title={group.label}
                                        aria-expanded={isOpen}
                                    >
                                        <Icon className="rail-group-icon" />
                                        <span className="rail-label">{group.label}</span>
                                        <ChevronDown className="rail-chevron" size={12} strokeWidth={2} />
                                    </button>
                                    <div className={`rail-group-items${isOpen ? '' : ' is-hidden'}`}>
                                        {items.map((item) => {
                                            const ItemIcon = item.icon;
                                            return (
                                                <NavLink
                                                    key={item.to}
                                                    to={item.to}
                                                    title={item.label}
                                                    onClick={closeNarrowRail}
                                                    className={({ isActive }) => `rail-item${isActive ? ' active' : ''}`}
                                                >
                                                    <ItemIcon className="rail-icon" />
                                                    <span className="rail-label">{item.short}</span>
                                                </NavLink>
                                            );
                                        })}
                                    </div>
                                </div>
                            );
                        })}
                    </nav>
                    <button
                        className="rail-toggle"
                        onClick={() => setRailCollapsed((value) => !value)}
                        title={railCollapsed ? '展开侧栏' : '收起侧栏'}
                        aria-label={railCollapsed ? '展开侧栏' : '收起侧栏'}
                    >
                        {railCollapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
                        <span className="rail-label">{railCollapsed ? '展开侧栏' : '收起侧栏'}</span>
                    </button>
                </aside>

                {/* ── 内容区 ── */}
                <div className="main-area">
                    <div className="page-bar">
                        <div className="header-breadcrumb">
                            <span className="header-breadcrumb-item">宇澜智联 · 灾害信息时空核验与分级响应系统</span>
                            <span className="header-breadcrumb-separator">/</span>
                            <span className="header-breadcrumb-current">{currentTitle}</span>
                        </div>
                        <span className="page-bar-hint">每 30 秒自动同步</span>
                    </div>
                    <main className="page-content">{children}</main>
                </div>
            </div>
        </div>
    );
}

export default Layout;
