import { useEffect, useState } from 'react';
import { Layout } from '../components/Layout';
import { Clock, CheckCircle, XCircle, Loader, BarChart3, TrendingUp } from 'lucide-react';
import apiClient from '../api/client';
import { formatDateTimeInBeijing } from '../utils/datetime';

interface CrawlerJob {
  id: number;
  keyword: string;
  platform: string;
  status: string;
  articles_collected: number;
  articles_passed: number;
  articles_filtered: number;
  quality_score: number;
  duration_seconds: number | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

interface Statistics {
  total_jobs: number;
  status_breakdown: Record<string, number>;
  total_articles_collected: number;
  average_quality_score: number;
}

export default function CrawlerJobs() {
  const [jobs, setJobs] = useState<CrawlerJob[]>([]);
  const [statistics, setStatistics] = useState<Statistics | null>(null);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState<string>('');

  useEffect(() => {
    fetchData();
  }, [statusFilter]);

  const fetchData = async () => {
    setLoading(true);
    try {
      const [jobsRes, statsRes] = await Promise.all([
        apiClient.get('/api/crawler/jobs', { 
          params: { limit: 50, status: statusFilter || undefined } 
        }),
        apiClient.get('/api/crawler/jobs/statistics')
      ]);
      
      if (jobsRes.data.success) setJobs(jobsRes.data.data.items);
      if (statsRes.data.success) setStatistics(statsRes.data.data);
    } catch (error) {
      console.error('Failed to fetch crawler jobs:', error);
    } finally {
      setLoading(false);
    }
  };

  const getStatusBadge = (status: string) => {
    const configs: Record<string, { bg: string; text: string; icon: any }> = {
      'completed': { bg: 'bg-green-100', text: 'text-green-800', icon: <CheckCircle size={14} /> },
      'running': { bg: 'bg-blue-100', text: 'text-blue-800', icon: <Loader size={14} className="animate-spin" /> },
      'failed': { bg: 'bg-red-100', text: 'text-red-800', icon: <XCircle size={14} /> },
      'pending': { bg: 'bg-gray-100', text: 'text-gray-800', icon: <Clock size={14} /> },
    };
    const config = configs[status] || configs['pending'];
    return (
      <span className={`inline-flex items-center gap-1 px-2 py-1 rounded-full text-xs font-medium ${config.bg} ${config.text}`}>
        {config.icon}
        {status}
      </span>
    );
  };

  const formatDuration = (seconds: number | null) => {
    if (!seconds) return '-';
    if (seconds < 60) return `${seconds}秒`;
    const minutes = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${minutes}分${secs}秒`;
  };

  return (
    <Layout title="爬虫任务管理">
      {/* 统计卡片 */}
      {statistics && (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-6 mb-6">
          <div className="bg-white rounded-lg shadow p-6">
            <div className="flex items-center gap-3 mb-2">
              <BarChart3 size={20} className="text-blue-600" />
              <h3 className="text-sm font-semibold text-gray-600">总任务数</h3>
            </div>
            <p className="text-3xl font-bold text-gray-900">{statistics.total_jobs}</p>
          </div>
          
          <div className="bg-white rounded-lg shadow p-6">
            <div className="flex items-center gap-3 mb-2">
              <TrendingUp size={20} className="text-green-600" />
              <h3 className="text-sm font-semibold text-gray-600">总采集文章</h3>
            </div>
            <p className="text-3xl font-bold text-gray-900">{statistics.total_articles_collected}</p>
          </div>
          
          <div className="bg-white rounded-lg shadow p-6">
            <div className="flex items-center gap-3 mb-2">
              <CheckCircle size={20} className="text-purple-600" />
              <h3 className="text-sm font-semibold text-gray-600">平均质量分</h3>
            </div>
            <p className="text-3xl font-bold text-gray-900">{statistics.average_quality_score}</p>
          </div>
          
          <div className="bg-white rounded-lg shadow p-6">
            <div className="flex items-center gap-3 mb-2">
              <Loader size={20} className="text-orange-600" />
              <h3 className="text-sm font-semibold text-gray-600">运行中</h3>
            </div>
            <p className="text-3xl font-bold text-gray-900">
              {statistics.status_breakdown['running'] || 0}
            </p>
          </div>
        </div>
      )}

      {/* 筛选器 */}
      <div className="bg-white rounded-lg shadow p-4 mb-6">
        <div className="flex items-center gap-3">
          <span className="text-sm font-semibold text-gray-700">状态筛选:</span>
          <div className="flex gap-2">
            {['', 'completed', 'running', 'failed', 'pending'].map((status) => (
              <button
                key={status}
                onClick={() => setStatusFilter(status)}
                className={`px-3 py-1.5 text-sm rounded-lg transition ${
                  statusFilter === status
                    ? 'bg-blue-600 text-white'
                    : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
                }`}
              >
                {status === '' ? '全部' : status}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* 任务列表 */}
      <div className="bg-white rounded-lg shadow">
        <div className="card-header" style={{ borderBottom: '1px solid #F3F4F6', paddingBottom: 16, marginBottom: 0 }}>
          <h3 className="card-title">
            <Clock size={16} strokeWidth={2} />
            任务历史
          </h3>
        </div>
        
        {loading ? (
          <div className="loading-center" style={{ padding: 60 }}>
            <div className="spinner" />
            <span>加载中…</span>
          </div>
        ) : jobs.length === 0 ? (
          <p className="text-center text-gray-500 py-12">暂无任务记录</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th style={{ width: '80px' }}>ID</th>
                  <th style={{ width: '150px' }}>关键词</th>
                  <th style={{ width: '100px' }}>平台</th>
                  <th style={{ width: '100px' }}>状态</th>
                  <th style={{ width: '100px' }}>采集数</th>
                  <th style={{ width: '100px' }}>通过数</th>
                  <th style={{ width: '100px' }}>过滤数</th>
                  <th style={{ width: '100px' }}>质量分</th>
                  <th style={{ width: '100px' }}>耗时</th>
                  <th style={{ width: '180px' }}>创建时间</th>
                  <th style={{ minWidth: '200px' }}>错误信息</th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((job) => (
                  <tr key={job.id}>
                    <td>{job.id}</td>
                    <td>
                      <span className="tag">{job.keyword}</span>
                    </td>
                    <td>
                      <span className="badge badge-weibo">{job.platform}</span>
                    </td>
                    <td>{getStatusBadge(job.status)}</td>
                    <td className="text-center">{job.articles_collected}</td>
                    <td className="text-center">
                      <span className="text-green-600 font-medium">{job.articles_passed}</span>
                    </td>
                    <td className="text-center">
                      <span className="text-red-600 font-medium">{job.articles_filtered}</span>
                    </td>
                    <td className="text-center">
                      <span className={`font-semibold ${
                        job.quality_score >= 70 ? 'text-green-600' :
                        job.quality_score >= 50 ? 'text-yellow-600' :
                        'text-red-600'
                      }`}>
                        {job.quality_score.toFixed(1)}
                      </span>
                    </td>
                    <td className="text-center text-xs">
                      {formatDuration(job.duration_seconds)}
                    </td>
                    <td className="text-xs">
                      {formatDateTimeInBeijing(job.created_at)}
                    </td>
                    <td className="text-xs text-red-600">
                      {job.error_message ? (
                        <span title={job.error_message}>
                          {job.error_message.length > 30 
                            ? job.error_message.substring(0, 30) + '...' 
                            : job.error_message}
                        </span>
                      ) : '-'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Layout>
  );
}
