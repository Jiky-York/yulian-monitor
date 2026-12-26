import { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import Layout from '../components/Layout';
import { CredibilityPanel } from '../components/CredibilityPanel';
import { ResponsePlanPanel } from '../components/ResponsePlanPanel';
import { 
  Clock, ArrowLeft, FileText, BarChart3, Shield, ListChecks
} from 'lucide-react';
import api from '../api/client';
import { formatDateTimeInBeijing } from '../utils/datetime';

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

interface Article {
  id: number;
  platform: string;
  content: string;
  keyword: string;
  publish_time: string;
  likes: number;
  comments: number;
  shares: number;
  created_at: string;
}

interface TimelineNode {
  id: number;
  node_time: string;
  node_type: string;
  title: string;
  description: string | null;
  article_id: number | null;
}

const riskConfig = {
  low: { label: '低风险', color: 'bg-green-100 text-green-800', icon: '🟢' },
  medium: { label: '中风险', color: 'bg-yellow-100 text-yellow-800', icon: '🟡' },
  high: { label: '高风险', color: 'bg-orange-100 text-orange-800', icon: '🟠' },
  critical: { label: '重大风险', color: 'bg-red-100 text-red-800', icon: '🔴' },
};

export default function EventDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [event, setEvent] = useState<Event | null>(null);
  const [articles, setArticles] = useState<Article[]>([]);
  const [timeline, setTimeline] = useState<TimelineNode[]>([]);
  const [assessment, setAssessment] = useState<any>(null);
  const [credibility, setCredibility] = useState<any>(null);
  const [responsePlan, setResponsePlan] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState<'articles' | 'timeline' | 'credibility' | 'response' | 'assessment'>('articles');

  useEffect(() => {
    setAssessment(null);
    setCredibility(null);
    setResponsePlan(null);
    loadEventData();
  }, [id]);

  const loadEventData = async () => {
    setLoading(true);
    try {
      const [eventRes, articlesRes, timelineRes] = await Promise.all([
        api.get(`/api/events/${id}`),
        api.get(`/api/events/${id}/articles`),
        api.get(`/api/events/${id}/timeline`),
      ]);

      if (eventRes.data.success) {
        const eventData = eventRes.data.data;
        setEvent(eventData);
        // 如果事件已有可信度评分，直接显示
        if (eventData.credibility_score > 0) {
          setCredibility({
            overall_score: eventData.credibility_score,
            source_score: eventData.source_credibility || 0,
            verification_score: eventData.verification_score || 0,
            spatial_score: eventData.spatial_score || 0,
            feature_score: eventData.feature_score || 0,
            conclusion: eventData.credibility_conclusion || '已计算',
            article_count: eventData.article_count,
            platform_count: eventData.source_count || 0,
          });
        }
      }
      if (articlesRes.data.success) setArticles(articlesRes.data.data.items);
      if (timelineRes.data.success) setTimeline(timelineRes.data.data);
    } catch (err) {
      console.error('加载事件数据失败:', err);
    } finally {
      setLoading(false);
    }
  };

  const handleCalculateCredibility = async () => {
    try {
      const res = await api.post(`/api/events/${id}/credibility`);
      if (res.data.success) {
        setCredibility(res.data.data);
        loadEventData();
      }
    } catch (err) {
      console.error('可信度计算失败:', err);
    }
  };

  const handleGenerateResponsePlan = async () => {
    try {
      const res = await api.post(`/api/events/${id}/response-plan`);
      if (res.data.success) {
        setResponsePlan(res.data.data);
      }
    } catch (err) {
      console.error('响应计划生成失败:', err);
    }
  };

  const handleAssess = async () => {
    try {
      const res = await api.post(`/api/events/${id}/assess`);
      if (res.data.success) {
        setAssessment(res.data.data);
      }
    } catch (err) {
      console.error('风险评估失败:', err);
    }
  };

  const handleAssign = async () => {
    try {
      await api.post(`/api/events/${id}/assign`);
      alert('事件已指派处理');
      loadEventData();
    } catch (err) {
      console.error('指派失败:', err);
    }
  };

  const handleResolve = async () => {
    try {
      await api.post(`/api/events/${id}/resolve`);
      alert('事件已标记为已解决');
      loadEventData();
    } catch (err) {
      console.error('操作失败:', err);
    }
  };

  if (loading) {
    return (
      <Layout>
        <div className="loading-center" style={{ minHeight: 256 }}>
          <div className="spinner" />
          <span>加载中…</span>
        </div>
      </Layout>
    );
  }

  if (!event) {
    return (
      <Layout>
        <div className="text-center py-12">
          <p className="text-gray-500">事件不存在</p>
        </div>
      </Layout>
    );
  }

  return (
    <Layout>
      <div className="space-y-6">
        <div className="flex items-center gap-4">
          <button
            onClick={() => navigate('/events')}
            className="p-2 hover:bg-gray-100 rounded-lg transition"
          >
            <ArrowLeft className="w-5 h-5" />
          </button>
          <div className="flex-1">
            <div className="flex items-center gap-3">
              <span className="text-3xl">
                {riskConfig[event.risk_level as keyof typeof riskConfig]?.icon || '⚪'}
              </span>
              <h1 className="text-2xl font-bold text-gray-900">{event.title}</h1>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="lg:col-span-2 space-y-6">
            {event.summary && (
              <div className="bg-blue-50 border border-blue-200 rounded-lg p-6">
                <h3 className="text-sm font-semibold text-blue-900 mb-2">AI 摘要</h3>
                <p className="text-blue-800">{event.summary}</p>
              </div>
            )}

            <div className="bg-white rounded-lg shadow">
              <div className="border-b border-gray-200">
                <div className="flex gap-4 px-6">
                  <button
                    onClick={() => setActiveTab('articles')}
                    className={`py-4 px-2 border-b-2 font-medium text-sm transition ${
                      activeTab === 'articles'
                        ? 'border-blue-500 text-blue-600'
                        : 'border-transparent text-gray-500 hover:text-gray-700'
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <FileText className="w-4 h-4" />
                      <span>关联文章 ({event.article_count})</span>
                    </div>
                  </button>
                  <button
                    onClick={() => setActiveTab('timeline')}
                    className={`py-4 px-2 border-b-2 font-medium text-sm transition ${
                      activeTab === 'timeline'
                        ? 'border-blue-500 text-blue-600'
                        : 'border-transparent text-gray-500 hover:text-gray-700'
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <Clock className="w-4 h-4" />
                      <span>事件时间线</span>
                    </div>
                  </button>
                  <button
                    onClick={() => setActiveTab('credibility')}
                    className={`py-4 px-2 border-b-2 font-medium text-sm transition ${
                      activeTab === 'credibility'
                        ? 'border-blue-500 text-blue-600'
                        : 'border-transparent text-gray-500 hover:text-gray-700'
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <Shield className="w-4 h-4" />
                      <span>可信度分析</span>
                    </div>
                  </button>
                  <button
                    onClick={() => setActiveTab('response')}
                    className={`py-4 px-2 border-b-2 font-medium text-sm transition ${
                      activeTab === 'response'
                        ? 'border-blue-500 text-blue-600'
                        : 'border-transparent text-gray-500 hover:text-gray-700'
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <ListChecks className="w-4 h-4" />
                      <span>响应建议</span>
                    </div>
                  </button>
                  <button
                    onClick={() => setActiveTab('assessment')}
                    className={`py-4 px-2 border-b-2 font-medium text-sm transition ${
                      activeTab === 'assessment'
                        ? 'border-blue-500 text-blue-600'
                        : 'border-transparent text-gray-500 hover:text-gray-700'
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <BarChart3 className="w-4 h-4" />
                      <span>风险评估</span>
                    </div>
                  </button>
                </div>
              </div>

              <div className="p-6">
                {activeTab === 'articles' && (
                  <div className="space-y-4">
                    {articles.length === 0 ? (
                      <p className="text-center text-gray-500 py-8">暂无关联文章</p>
                    ) : (
                      articles.map((article) => (
                        <div key={article.id} className="border border-gray-200 rounded-lg p-4">
                          <div className="flex items-start justify-between mb-2">
                            <span className="px-2 py-1 bg-blue-100 text-blue-800 text-xs rounded">
                              {article.platform}
                            </span>
                            <span className="text-xs text-gray-500">
                              {formatDateTimeInBeijing(article.created_at)}
                            </span>
                          </div>
                          <p className="text-sm text-gray-700 mb-3">{article.content}</p>
                          <div className="flex items-center gap-4 text-xs text-gray-500">
                            <span>👍 {article.likes}</span>
                            <span>💬 {article.comments}</span>
                            <span>🔄 {article.shares}</span>
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                )}

                {activeTab === 'timeline' && (
                  <div className="space-y-4">
                    {timeline.length === 0 ? (
                      <p className="text-center text-gray-500 py-8">暂无时间线数据</p>
                    ) : (
                      <div className="relative">
                        <div className="absolute left-4 top-0 bottom-0 w-0.5 bg-gray-200"></div>
                        {timeline.map((node) => (
                          <div key={node.id} className="relative pl-12 pb-8">
                            <div className="absolute left-2.5 w-3 h-3 bg-blue-500 rounded-full"></div>
                            <div className="text-sm text-gray-500 mb-1">
                              {formatDateTimeInBeijing(node.node_time)}
                            </div>
                            <div className="font-medium text-gray-900">{node.title}</div>
                            {node.description && (
                              <div className="text-sm text-gray-600 mt-1">{node.description}</div>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {activeTab === 'credibility' && (
                  <CredibilityPanel 
                    credibility={credibility} 
                    onRefresh={handleCalculateCredibility}
                  />
                )}

                {activeTab === 'response' && (
                  <ResponsePlanPanel 
                    responsePlan={responsePlan} 
                    onGenerate={handleGenerateResponsePlan}
                  />
                )}

                {activeTab === 'assessment' && (
                  <div>
                    {!assessment ? (
                      <div className="text-center py-8">
                        <button
                          onClick={handleAssess}
                          className="px-6 py-3 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition"
                        >
                          生成 AI 风险评估
                        </button>
                      </div>
                    ) : (
                      <div className="space-y-4">
                        <div className="bg-gray-50 rounded-lg p-4">
                          <div className="text-sm text-gray-600 mb-1">风险等级</div>
                          <div className="text-xl font-bold text-gray-900">
                            {assessment.risk_level} ({assessment.risk_score}/100)
                          </div>
                        </div>
                        <div>
                          <div className="text-sm font-semibold text-gray-900 mb-2">风险因素</div>
                          <ul className="list-disc list-inside space-y-1 text-sm text-gray-700">
                            {assessment.risk_factors?.map((factor: string, idx: number) => (
                              <li key={idx}>{factor}</li>
                            ))}
                          </ul>
                        </div>
                        <div>
                          <div className="text-sm font-semibold text-gray-900 mb-2">应对建议</div>
                          <ul className="list-disc list-inside space-y-1 text-sm text-gray-700">
                            {assessment.suggestions?.map((suggestion: string, idx: number) => (
                              <li key={idx}>{suggestion}</li>
                            ))}
                          </ul>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          </div>

          <div className="space-y-6">
            <div className="bg-white rounded-lg shadow p-6">
              <h3 className="text-sm font-semibold text-gray-900 mb-4">事件信息</h3>
              <div className="space-y-3 text-sm">
                <div>
                  <span className="text-gray-500">风险等级:</span>
                  <span className={`ml-2 px-2 py-1 rounded ${riskConfig[event.risk_level as keyof typeof riskConfig]?.color}`}>
                    {riskConfig[event.risk_level as keyof typeof riskConfig]?.label}
                  </span>
                </div>
                <div>
                  <span className="text-gray-500">状态:</span>
                  <span className="ml-2 font-medium">{event.status}</span>
                </div>
                <div>
                  <span className="text-gray-500">分类:</span>
                  <span className="ml-2 font-medium">{event.category || '-'}</span>
                </div>
                <div>
                  <span className="text-gray-500">文章数:</span>
                  <span className="ml-2 font-medium">{event.article_count}</span>
                </div>
                <div>
                  <span className="text-gray-500">热度分数:</span>
                  <span className="ml-2 font-medium">{event.heat_score.toFixed(1)}</span>
                </div>
                <div>
                  <span className="text-gray-500">情感分数:</span>
                  <span className="ml-2 font-medium">{event.sentiment_score.toFixed(2)}</span>
                </div>
                <div>
                  <span className="text-gray-500">首次发现:</span>
                  <span className="ml-2 text-xs">
                    {formatDateTimeInBeijing(event.first_seen_at)}
                  </span>
                </div>
                <div>
                  <span className="text-gray-500">最后活跃:</span>
                  <span className="ml-2 text-xs">
                    {formatDateTimeInBeijing(event.last_seen_at)}
                  </span>
                </div>
              </div>
            </div>

            <div className="bg-white rounded-lg shadow p-6">
              <h3 className="text-sm font-semibold text-gray-900 mb-4">处置操作</h3>
              <div className="space-y-2">
                <button
                  onClick={handleAssign}
                  className="w-full px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition text-sm"
                >
                  指派处理
                </button>
                <button
                  onClick={handleResolve}
                  className="w-full px-4 py-2 bg-green-600 text-white rounded-lg hover:bg-green-700 transition text-sm"
                >
                  标记已解决
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </Layout>
  );
}
