import axios from 'axios';

const BASE_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';

const client = axios.create({
    baseURL: BASE_URL,
    timeout: 30_000,
});

// ── Request: attach JWT ────────────────────────────────────────────
client.interceptors.request.use((config) => {
    const token = localStorage.getItem('access_token');
    if (token) config.headers['Authorization'] = `Bearer ${token}`;
    return config;
});

// ── Response: 401 → clear session ─────────────────────────────────
client.interceptors.response.use(
    (res) => res,
    (err) => {
        if (err.response?.status === 401) {
            localStorage.removeItem('access_token');
            localStorage.removeItem('refresh_token');
            window.location.href = '/login';
        }
        return Promise.reject(err);
    }
);

export default client;

// ── API helpers ────────────────────────────────────────────────────

export interface LoginPayload { username: string; password: string; }
export interface TokenResponse { access_token: string; refresh_token: string; token_type: string; role: string; }

export interface ArticleOut {
    id: number; platform: string; content: string; keyword: string;
    publish_time?: string; likes: number; comments: number; shares: number;
    user_id_social?: string; source_url?: string; crawl_time?: string;
    ai_passed: boolean; ai_filter_reason?: string; created_at?: string;
}
export interface ArticleListResponse { total: number; page: number; page_size: number; items: ArticleOut[]; }

export interface UserOut {
    id: number; username: string; email: string;
    role: string; is_active: boolean; created_at?: string; last_login?: string;
}

export interface SystemSettings {
    jwt_algorithm: string;
    jwt_expire_minutes: number;
    ai_base_url: string;
    ai_model: string;
    log_level: string;
    cors_origins: string;
    has_ai_api_key: boolean;
}

export interface AlertRule {
    id: number; name: string; keywords: string[]; platforms: string[];
    threshold: number; enabled: boolean; created_by?: number; created_at?: string;
}

export interface WarningRule {
    id: number;
    name: string;
    keywords: string[];
    platforms: string[];
    threshold: number;
    risk_threshold: number;
    sentiment_threshold: number;
    enabled: boolean;
    created_at?: string;
}

export interface StatsResponse {
    total_articles: number; ai_passed: number; ai_filtered: number;
    platform_counts: Record<string, number>;
    keyword_counts: Record<string, number>;
    recent_24h: number;
}

export interface CrawlerStatusResponse {
    running: boolean; last_run?: string; last_keyword?: string; last_count?: number; last_error?: string;
}

export const api = {
    // auth
    login: (d: LoginPayload) => client.post<TokenResponse>('/api/auth/login', d),
    register: (d: { username: string; email: string; password: string; role?: string }) =>
        client.post<TokenResponse>('/api/auth/register', d),

    // articles
    getArticles: (params?: {
        page?: number; page_size?: number; platform?: string;
        keyword?: string; ai_passed?: boolean;
    }) => client.get<ArticleListResponse>('/api/articles/', { params }),
    getArticle: (id: number) => client.get<ArticleOut>(`/api/articles/${id}`),

    // alerts
    getAlerts: () => client.get<AlertRule[]>('/api/alerts/'),
    createAlert: (d: Omit<AlertRule, 'id' | 'created_by' | 'created_at'>) =>
        client.post<AlertRule>('/api/alerts/', d),
    updateAlert: (id: number, d: Partial<AlertRule>) =>
        client.patch<AlertRule>(`/api/alerts/${id}`, d),
    deleteAlert: (id: number) => client.delete(`/api/alerts/${id}`),

    // admin
    getUsers: () => client.get<UserOut[]>('/api/admin/users'),
    updateUser: (id: number, d: { is_active?: boolean; role?: string }) =>
        client.patch<UserOut>(`/api/admin/users/${id}`, d),
    deleteUser: (id: number) => client.delete(`/api/admin/users/${id}`),
    resetUserPassword: (id: number, new_password: string) =>
        client.post(`/api/admin/users/${id}/reset-password`, { new_password }),
    getStats: () => client.get<StatsResponse>('/api/admin/stats'),
    getSystemSettings: () => client.get<SystemSettings>('/api/admin/settings'),
    updateSystemSettings: (d: Partial<Pick<SystemSettings, 'jwt_expire_minutes' | 'ai_base_url' | 'ai_model' | 'log_level' | 'cors_origins'>>) =>
        client.patch<SystemSettings>('/api/admin/settings', d),

    // crawler
    triggerCrawler: (d: { keyword: string; platform: string; max_results: number }) =>
        client.post('/api/crawler/trigger', d),
    getCrawlerStatus: () => client.get<CrawlerStatusResponse>('/api/crawler/status'),

    // warnings rules (V3)
    getWarningRules: (params?: { skip?: number; limit?: number; enabled?: boolean }) =>
        client.get('/api/warnings/rules', { params }),
    createWarningRule: (d: Omit<WarningRule, 'id' | 'created_at'>) =>
        client.post('/api/warnings/rules', d),
    updateWarningRule: (id: number, d: Partial<Omit<WarningRule, 'id' | 'created_at'>>) =>
        client.put(`/api/warnings/rules/${id}`, d),
    deleteWarningRule: (id: number) => client.delete(`/api/warnings/rules/${id}`),

    // raw client passthrough for endpoints without dedicated helpers yet
    get: client.get.bind(client),
    post: client.post.bind(client),
    put: client.put.bind(client),
    patch: client.patch.bind(client),
    delete: client.delete.bind(client),
};
