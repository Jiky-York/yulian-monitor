import { useState, useEffect } from 'react';
import Layout from '../components/Layout';
import { AlertTriangle, Bell, CheckCircle, Clock } from 'lucide-react';
import api from '../api/client';
import { formatDateTimeInBeijing } from '../utils/datetime';

interface WarningRecord {
  id: number;
  rule_id: number | null;
  event_id: number | null;
  title: string;
  description: string | null;
  risk_level: string;
  status: string;
  trigger_count: number;
  assigned_to: number | null;
  created_at: string;
  updated_at: string;
}

const riskConfig = {
  low: { label: '低风险', color: 'bg-green-100 text-green-800', icon: '🟢' },
  medium: { label: '中风险', color: 'bg-yellow-100 text-yellow-800', icon: '🟡' },
  high: { label: '高风险', color: 'bg-orange-100 text-orange-800', icon: '🟠' },
  critical: { label: '重大风险', color: 'bg-red-100 text-red-800', icon: '🔴' },
};

const statusConfig = {
  new: { label: '新告警', color: 'bg-red-100 text-red-800', icon: '🔴' },
  acknowledged: { label: '已确认', color: 'bg-yellow-100 text-yellow-800', icon: '🟡' },
  handling: { label: '处理中', color: 'bg-blue-100 text-blue-800', icon: '🔵' },
  resolved: { label: '已解决', color: 'bg-green-100 text-green-800', icon: '🟢' },
  ignored: { label: '已忽略', color: 'bg-gray-100 text-gray-800', icon: '⚪' },
  false_alarm: { label: '误报', color: 'bg-gray-100 text-gray-600', icon: '⚫' },
};

export default function Warnings() {
  const [warnings, setWarnings] = useState<WarningRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [total, setTotal] = useState(0);
  const [stats, setStats] = useState<any>(null);
  const [filters, setFilters] = useState({
    status: '',
    risk_level: '',
  });

  useEffect(() => {
    loadStats();
    loadWarnings();
  }, [filters]);

  const loadStats = async () => {
    try {
      const res = await api.get('/api/warnings/statistics');
      if (res.data.success) {
        setStats(res.data.data);
      }
    } catch (err) {
      console.error('加载统计失败:', err);
    }
  };

  const loadWarnings = async () => {
    setLoading(true);
    try {
      const params: any = { skip: 0, limit: 50 };
      if (filters.status) params.status = filters.status;
      if (filters.risk_level) params.risk_level = filters.risk_level;

      const res = await api.get('/api/warnings/records', { params });
      if (res.data.success) {
        setWarnings(res.data.data.items);
        setTotal(res.data.data.total);
      }
    } catch (err) {
      console.error('加载预警失败:', err);
    } finally {
      setLoading(false);
    }
  };

  const handleAcknowledge = async (id: number) => {
    try {
      await api.post(`/api/warnings/records/${id}/ack`);
      alert('预警已确认');
      loadWarnings();
      loadStats();
    } catch (err) {
      console.error('确认失败:', err);
    }
  };

  const handleAssign = async (id: number) => {
    try {
      await api.post(`/api/warnings/records/${id}/assign`);
      alert('预警已指派');
      loadWarnings();
      loadStats();
    } catch (err) {
      console.error('指派失败:', err);
    }
  };

  const handleResolve = async (id: number) => {
    try {
      await api.post(`/api/warnings/records/${id}/resolve`);
      alert('预警已解决');
      loadWarnings();
      loadStats();
    } catch (err) {
      console.error('操作失败:', err);
    }
  };

  const formatTime = (timeStr: string) => {
    return formatDateTimeInBeijing(timeStr);
  };

  return (
    <Layout>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">预警规则</h1>
            <p className="mt-1 text-sm text-gray-500">
              基于阈值的智能预警规则配置与分级响应启动
            </p>
          </div>
        </div>

        {stats && (
          <div className="grid grid-cols-1 md:grid-cols-4 gap-6">
            <div className="bg-white rounded-lg shadow p-6">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-sm text-gray-500">预警总数</p>
                  <p className="text-2xl font-bold text-gray-900 mt-1">{stats.total}</p>
                </div>
                <Bell className="w-10 h-10 text-blue-500" />
              </div>
            </div>

            <div className="bg-white rounded-lg shadow p-6">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-sm text-gray-500">新告警</p>
                  <p className="text-2xl font-bold text-red-600 mt-1">{stats.new}</p>
                </div>
                <AlertTriangle className="w-10 h-10 text-red-500" />
              </div>
            </div>

            <div className="bg-white rounded-lg shadow p-6">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-sm text-gray-500">处理中</p>
                  <p className="text-2xl font-bold text-yellow-600 mt-1">{stats.handling}</p>
                </div>
                <Clock className="w-10 h-10 text-yellow-500" />
              </div>
            </div>

            <div className="bg-white rounded-lg shadow p-6">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-sm text-gray-500">今日预警</p>
                  <p className="text-2xl font-bold text-orange-600 mt-1">{stats.today}</p>
                </div>
                <CheckCircle className="w-10 h-10 text-orange-500" />
              </div>
            </div>
          </div>
        )}

        <div className="bg-white rounded-lg shadow">
          <div className="p-6 border-b border-gray-200">
            <div className="flex items-center gap-4">
              <select
                className="px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                value={filters.status}
                onChange={(e) => setFilters({ ...filters, status: e.target.value })}
              >
                <option value="">所有状态</option>
                <option value="new">新告警</option>
                <option value="acknowledged">已确认</option>
                <option value="handling">处理中</option>
                <option value="resolved">已解决</option>
                <option value="ignored">已忽略</option>
              </select>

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
            </div>
          </div>

          <div className="divide-y divide-gray-200">
            {loading ? (
              <div className="loading-center">
                <div className="spinner" />
                <span>加载中…</span>
              </div>
            ) : warnings.length === 0 ? (
              <div className="p-8 text-center text-gray-500">暂无预警记录</div>
            ) : (
              warnings.map((warning) => (
                <div key={warning.id} className="p-6 hover:bg-gray-50 transition">
                  <div className="flex items-start gap-4">
                    <div className="text-3xl mt-1">
                      {statusConfig[warning.status as keyof typeof statusConfig]?.icon || '⚪'}
                    </div>

                    <div className="flex-1">
                      <div className="flex items-start justify-between gap-4 mb-2">
                        <h3 className="text-lg font-semibold text-gray-900">
                          {warning.title}
                        </h3>
                        <div className="flex flex-col items-end gap-2">
                          <span className={`px-3 py-1 rounded-full text-xs font-medium ${
                            riskConfig[warning.risk_level as keyof typeof riskConfig]?.color || 'bg-gray-100 text-gray-800'
                          }`}>
                            {riskConfig[warning.risk_level as keyof typeof riskConfig]?.label || warning.risk_level}
                          </span>
                          <span className={`px-3 py-1 rounded-full text-xs font-medium ${
                            statusConfig[warning.status as keyof typeof statusConfig]?.color || 'bg-gray-100 text-gray-800'
                          }`}>
                            {statusConfig[warning.status as keyof typeof statusConfig]?.label || warning.status}
                          </span>
                        </div>
                      </div>

                      {warning.description && (
                        <p className="text-sm text-gray-600 mb-3">{warning.description}</p>
                      )}

                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-4 text-sm text-gray-500">
                          <span>触发次数: {warning.trigger_count}</span>
                          <span>创建时间: {formatTime(warning.created_at)}</span>
                          {warning.event_id && (
                            <span className="px-2 py-1 bg-blue-100 text-blue-800 rounded text-xs">
                              关联事件 #{warning.event_id}
                            </span>
                          )}
                        </div>

                        <div className="flex items-center gap-2">
                          {warning.status === 'new' && (
                            <>
                              <button
                                onClick={() => handleAcknowledge(warning.id)}
                                className="px-3 py-1 bg-yellow-600 text-white text-sm rounded hover:bg-yellow-700 transition"
                              >
                                确认
                              </button>
                              <button
                                onClick={() => handleAssign(warning.id)}
                                className="px-3 py-1 bg-blue-600 text-white text-sm rounded hover:bg-blue-700 transition"
                              >
                                指派
                              </button>
                            </>
                          )}
                          {(warning.status === 'acknowledged' || warning.status === 'handling') && (
                            <button
                              onClick={() => handleResolve(warning.id)}
                              className="px-3 py-1 bg-green-600 text-white text-sm rounded hover:bg-green-700 transition"
                            >
                              标记已解决
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>

          {total > 0 && (
            <div className="p-4 border-t border-gray-200 text-center text-sm text-gray-500">
              共 {total} 条预警记录
            </div>
          )}
        </div>
      </div>
    </Layout>
  );
}
