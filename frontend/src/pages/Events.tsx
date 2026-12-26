import { useState, useEffect } from 'react';
import Layout from '../components/Layout';
import { AlertTriangle, TrendingUp, Clock, Activity, Search } from 'lucide-react';
import api from '../api/client';
import { useNavigate } from 'react-router-dom';

interface Event {
  id: number;
  title: string;
  summary: string | null;
  category: string | null;
  status: string;
  risk_level: string;
  heat_score: number;
  sentiment_score: number;
  article_count: number;
  source_count: number;
  first_seen_at: string | null;
  last_seen_at: string | null;
  created_at: string;
}

const riskConfig = {
  low: { label: '低风险', color: 'bg-green-100 text-green-800', icon: '🟢' },
  medium: { label: '中风险', color: 'bg-yellow-100 text-yellow-800', icon: '🟡' },
  high: { label: '高风险', color: 'bg-orange-100 text-orange-800', icon: '🟠' },
  critical: { label: '重大风险', color: 'bg-red-100 text-red-800', icon: '🔴' },
};

const statusConfig = {
  new: { label: '新发现', color: 'bg-blue-100 text-blue-800' },
  monitoring: { label: '监控中', color: 'bg-purple-100 text-purple-800' },
  escalating: { label: '升级中', color: 'bg-orange-100 text-orange-800' },
  handling: { label: '处理中', color: 'bg-yellow-100 text-yellow-800' },
  resolved: { label: '已解决', color: 'bg-green-100 text-green-800' },
  archived: { label: '已归档', color: 'bg-gray-100 text-gray-800' },
};

export default function Events() {
  const navigate = useNavigate();
  const [events, setEvents] = useState<Event[]>([]);
  const [loading, setLoading] = useState(true);
  const [total, setTotal] = useState(0);
  const [stats, setStats] = useState<any>(null);
  
  const [filters, setFilters] = useState({
    status: '',
    risk_level: '',
    category: '',
    keyword: '',
  });

  useEffect(() => {
    loadStats();
    loadEvents();
  }, [filters]);

  const loadStats = async () => {
    try {
      const res = await api.get('/api/events/statistics');
      if (res.data.success) {
        setStats(res.data.data);
      }
    } catch (err) {
      console.error('加载统计失败:', err);
    }
  };

  const loadEvents = async () => {
    setLoading(true);
    try {
      const params: any = { skip: 0, limit: 50 };
      if (filters.status) params.status = filters.status;
      if (filters.risk_level) params.risk_level = filters.risk_level;
      if (filters.category) params.category = filters.category;
      if (filters.keyword) params.keyword = filters.keyword;

      const res = await api.get('/api/events', { params });
      if (res.data.success) {
        setEvents(res.data.data.items);
        setTotal(res.data.data.total);
      }
    } catch (err) {
      console.error('加载事件失败:', err);
    } finally {
      setLoading(false);
    }
  };

  const getTimeAgo = (timeStr: string | null) => {
    if (!timeStr) return '-';
    const diff = Date.now() - new Date(timeStr).getTime();
    const minutes = Math.floor(diff / 60000);
    const hours = Math.floor(diff / 3600000);
    const days = Math.floor(diff / 86400000);
    
    if (minutes < 60) return `${minutes}分钟前`;
    if (hours < 24) return `${hours}小时前`;
    return `${days}天前`;
  };

  return (
    <Layout>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">指挥沙盘</h1>
            <p className="mt-1 text-sm text-gray-500">
              基于卫星地图与三维数字沙盘的灾害态势可视化与精准定位
            </p>
          </div>
        </div>

        {stats && (
          <div className="grid grid-cols-1 md:grid-cols-4 gap-6">
            <div className="bg-white rounded-lg shadow p-6">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-sm text-gray-500">事件总数</p>
                  <p className="text-2xl font-bold text-gray-900 mt-1">{stats.total}</p>
                </div>
                <Activity className="w-10 h-10 text-blue-500" />
              </div>
            </div>

            <div className="bg-white rounded-lg shadow p-6">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-sm text-gray-500">今日新增</p>
                  <p className="text-2xl font-bold text-gray-900 mt-1">{stats.today}</p>
                </div>
                <TrendingUp className="w-10 h-10 text-green-500" />
              </div>
            </div>

            <div className="bg-white rounded-lg shadow p-6">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-sm text-gray-500">高风险事件</p>
                  <p className="text-2xl font-bold text-red-600 mt-1">{stats.high_risk}</p>
                </div>
                <AlertTriangle className="w-10 h-10 text-red-500" />
              </div>
            </div>

            <div className="bg-white rounded-lg shadow p-6">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-sm text-gray-500">活跃事件</p>
                  <p className="text-2xl font-bold text-orange-600 mt-1">{stats.active}</p>
                </div>
                <Clock className="w-10 h-10 text-orange-500" />
              </div>
            </div>
          </div>
        )}

        <div className="bg-white rounded-lg shadow">
          <div className="p-6 border-b border-gray-200">
            <div className="flex items-center gap-4 flex-wrap">
              <div className="flex items-center gap-2 flex-1 min-w-[200px]">
                <Search className="w-5 h-5 text-gray-400" />
                <input
                  type="text"
                  placeholder="搜索事件标题或摘要..."
                  className="flex-1 px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  value={filters.keyword}
                  onChange={(e) => setFilters({ ...filters, keyword: e.target.value })}
                />
              </div>

              <select
                className="px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                value={filters.risk_level}
                onChange={(e) => setFilters({ ...filters, risk_level: e.target.value })}
              >
                <option value="">所有风险等级</option>
                <option value="low">低风险</option>
                <option value="medium">中风险</option>
                <option value="high">高风险</option>
                <option value="critical">重大风险</option>
              </select>

              <select
                className="px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                value={filters.status}
                onChange={(e) => setFilters({ ...filters, status: e.target.value })}
              >
                <option value="">所有状态</option>
                <option value="new">新发现</option>
                <option value="monitoring">监控中</option>
                <option value="escalating">升级中</option>
                <option value="handling">处理中</option>
                <option value="resolved">已解决</option>
              </select>
            </div>
          </div>

          <div className="divide-y divide-gray-200">
            {loading ? (
              <div className="loading-center">
                <div className="spinner" />
                <span>加载中…</span>
              </div>
            ) : events.length === 0 ? (
              <div className="p-8 text-center text-gray-500">暂无事件数据</div>
            ) : (
              events.map((event) => (
                <div
                  key={event.id}
                  className="p-6 hover:bg-gray-50 cursor-pointer transition"
                  onClick={() => navigate(`/events/${event.id}`)}
                >
                  <div className="flex items-start gap-4">
                    <div className="text-3xl mt-1">
                      {riskConfig[event.risk_level as keyof typeof riskConfig]?.icon || '⚪'}
                    </div>
                    
                    <div className="flex-1 min-w-0">
                      <div className="flex items-start justify-between gap-4">
                        <div className="flex-1">
                          <h3 className="text-lg font-semibold text-gray-900 mb-2">
                            {event.title}
                          </h3>
                          {event.summary && (
                            <p className="text-sm text-gray-600 mb-3 line-clamp-2">
                              {event.summary}
                            </p>
                          )}
                        </div>
                        
                        <div className="flex flex-col items-end gap-2">
                          <span className={`px-3 py-1 rounded-full text-xs font-medium ${riskConfig[event.risk_level as keyof typeof riskConfig]?.color || 'bg-gray-100 text-gray-800'}`}>
                            {riskConfig[event.risk_level as keyof typeof riskConfig]?.label || event.risk_level}
                          </span>
                          <span className={`px-3 py-1 rounded-full text-xs font-medium ${statusConfig[event.status as keyof typeof statusConfig]?.color || 'bg-gray-100 text-gray-800'}`}>
                            {statusConfig[event.status as keyof typeof statusConfig]?.label || event.status}
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center gap-6 text-sm text-gray-500 mt-3">
                        <div className="flex items-center gap-1">
                          <Activity className="w-4 h-4" />
                          <span>文章数: {event.article_count}</span>
                        </div>
                        <div className="flex items-center gap-1">
                          <TrendingUp className="w-4 h-4" />
                          <span>热度: {event.heat_score.toFixed(1)}</span>
                        </div>
                        <div className="flex items-center gap-1">
                          <Clock className="w-4 h-4" />
                          <span>最后活跃: {getTimeAgo(event.last_seen_at)}</span>
                        </div>
                        {event.category && (
                          <span className="px-2 py-1 bg-gray-100 rounded text-xs">
                            {event.category}
                          </span>
                        )}
                      </div>
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>

          {total > 0 && (
            <div className="p-4 border-t border-gray-200 text-center text-sm text-gray-500">
              共 {total} 个事件
            </div>
          )}
        </div>
      </div>
    </Layout>
  );
}
