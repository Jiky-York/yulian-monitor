import { useState, useEffect } from 'react';
import Layout from '../components/Layout';
import { FileText, Download, Plus, Eye, Trash2 } from 'lucide-react';
import api from '../api/client';
import { formatDateTimeInBeijing, todayInBeijing } from '../utils/datetime';
import ReactMarkdown from 'react-markdown';

type ExportFormat = 'markdown' | 'pdf' | 'word';

interface GeneratePayload {
  report_type: string;
  date?: string;
  keyword?: string;
  start_date?: string;
  end_date?: string;
}

const exportFormatLabels: Record<ExportFormat, string> = {
  markdown: 'Markdown',
  pdf: 'PDF',
  word: 'Word',
};

// 后端对中文文件名使用 filename*=UTF-8'' 编码，这里还原成可下载的文件名
function filenameFromDisposition(value?: string): string | null {
  if (!value) return null;
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(value);
  if (encoded) {
    try {
      return decodeURIComponent(encoded[1]);
    } catch {
      return null;
    }
  }
  const plain = /filename="?([^";]+)"?/i.exec(value);
  return plain ? plain[1] : null;
}

function triggerDownload(blob: Blob, filename: string) {
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  window.setTimeout(() => window.URL.revokeObjectURL(url), 1000);
}

interface Report {
  id: number;
  report_type: string;
  title: string;
  summary: string | null;
  event_id: number | null;
  topic_id: number | null;
  start_date: string | null;
  end_date: string | null;
  created_at: string;
}

const reportTypeConfig = {
  daily: { label: '日报', color: 'bg-blue-100 text-blue-800', marker: '日' },
  weekly: { label: '周报', color: 'bg-green-100 text-green-800', marker: '周' },
  monthly: { label: '月报', color: 'bg-purple-100 text-purple-800', marker: '月' },
  event: { label: '事件快报', color: 'bg-red-100 text-red-800', marker: '事' },
  topic: { label: '专题报告', color: 'bg-yellow-100 text-yellow-800', marker: '专' },
};

export default function Reports() {
  const [reports, setReports] = useState<Report[]>([]);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [showModal, setShowModal] = useState(false);
  const [reportType, setReportType] = useState('daily');
  const [selectedDate, setSelectedDate] = useState(todayInBeijing());
  const [keyword, setKeyword] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [exportFormat, setExportFormat] = useState<ExportFormat>('markdown');
  const [selectedReport, setSelectedReport] = useState<Report | null>(null);
  const [reportContent, setReportContent] = useState('');

  useEffect(() => {
    loadReports();
  }, []);

  const loadReports = async () => {
    setLoading(true);
    try {
      const res = await api.get('/api/reports', { params: { skip: 0, limit: 50 } });
      if (res.data.success) {
        setReports(res.data.data.items);
      }
    } catch (err) {
      console.error('加载报告失败:', err);
    } finally {
      setLoading(false);
    }
  };

  const handleGenerate = async () => {
    if (reportType === 'topic' && !keyword.trim()) {
      alert('专题报告需要填写关键词');
      return;
    }
    setGenerating(true);
    try {
      const payload: GeneratePayload = { report_type: reportType };
      // 周报、月报的日期是可选基准日；留空时由后端按最近一周/一月生成
      if (['daily', 'weekly', 'monthly'].includes(reportType) && selectedDate) {
        payload.date = selectedDate;
      }
      if (reportType === 'topic') {
        payload.keyword = keyword.trim();
        if (startDate) payload.start_date = startDate;
        if (endDate) payload.end_date = endDate;
      }

      const res = await api.post('/api/reports/generate', payload);
      if (res.data.success) {
        alert('报告生成成功！');
        setShowModal(false);
        loadReports();
      }
    } catch (err: any) {
      alert(err.response?.data?.detail || '报告生成失败');
    } finally {
      setGenerating(false);
    }
  };

  const handleView = async (report: Report) => {
    setSelectedReport(report);
    try {
      const res = await api.get(`/api/reports/${report.id}`);
      if (res.data.success) {
        setReportContent(res.data.data.content || '');
      }
    } catch (err) {
      console.error('加载报告内容失败:', err);
    }
  };

  const handleExport = async (id: number, format: ExportFormat) => {
    try {
      // Markdown 仍是普通 JSON 返回，保持原有下载逻辑
      if (format === 'markdown') {
        const res = await api.get(`/api/reports/${id}/export`, { params: { format } });
        if (res.data.success) {
          triggerDownload(new Blob([res.data.data.content], { type: 'text/markdown' }), res.data.data.filename);
        }
        return;
      }
      // PDF / Word 返回文件流，用带 token 的 axios 实例以 blob 接收
      const res = await api.get<Blob>(`/api/reports/${id}/export`, {
        params: { format },
        responseType: 'blob',
      });
      const disposition = res.headers?.['content-disposition'];
      const filename = filenameFromDisposition(typeof disposition === 'string' ? disposition : undefined)
        ?? `报告-${id}.${format === 'pdf' ? 'pdf' : 'docx'}`;
      triggerDownload(res.data, filename);
    } catch (err) {
      console.error('导出失败:', err);
      alert('导出失败，请确认后端导出依赖已安装后重试');
    }
  };

  const handleDelete = async (report: Report) => {
    const confirmed = window.confirm(`确认删除报告“${report.title}”吗？`);
    if (!confirmed) {
      return;
    }

    try {
      const res = await api.delete(`/api/reports/${report.id}`);
      if (res.data.success) {
        if (selectedReport?.id === report.id) {
          setSelectedReport(null);
          setReportContent('');
        }
        setReports((prev) => prev.filter((item) => item.id !== report.id));
      }
    } catch (err: any) {
      alert(err.response?.data?.detail || '删除报告失败');
    }
  };

  return (
    <Layout>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">动态报告</h1>
            <p className="mt-1 text-sm text-gray-500">
              L1初判 · L2精算 · L3推演 - 三级动态报告自动生成
            </p>
          </div>
          <div className="flex items-center gap-2">
            <select
              value={exportFormat}
              onChange={(e) => setExportFormat(e.target.value as ExportFormat)}
              className="px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              title="选择列表导出格式"
            >
              <option value="markdown">导出 Markdown</option>
              <option value="pdf">导出 PDF</option>
              <option value="word">导出 Word</option>
            </select>
            <button
              onClick={() => setShowModal(true)}
              className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition flex items-center gap-2"
            >
              <Plus className="w-4 h-4" />
              生成报告
            </button>
          </div>
        </div>

        <div className="bg-white rounded-lg shadow">
          <div className="divide-y divide-gray-200">
            {loading ? (
              <div className="loading-center">
                <div className="spinner" />
                <span>加载中…</span>
              </div>
            ) : reports.length === 0 ? (
              <div className="p-12 text-center">
                <FileText className="w-16 h-16 text-gray-400 mx-auto mb-4" />
                <p className="text-gray-500 mb-4">暂无报告，点击上方按钮生成第一份报告</p>
              </div>
            ) : (
              reports.map((report) => (
                <div key={report.id} className="p-6 hover:bg-gray-50 transition">
                  <div className="flex items-start gap-4">
                    <div className="w-10 h-10 mt-1 rounded bg-gray-100 text-gray-700 flex items-center justify-center font-semibold">
                      {reportTypeConfig[report.report_type as keyof typeof reportTypeConfig]?.marker || '报'}
                    </div>
                    <div className="flex-1">
                      <div className="flex items-start justify-between gap-4">
                        <div>
                          <h3 className="text-lg font-semibold text-gray-900 mb-1">
                            {report.title}
                          </h3>
                          {report.summary && (
                            <p className="text-sm text-gray-600 mb-2">{report.summary}</p>
                          )}
                          <div className="flex items-center gap-2 text-sm text-gray-500">
                            <span className={`px-2 py-1 rounded text-xs ${
                              reportTypeConfig[report.report_type as keyof typeof reportTypeConfig]?.color || 'bg-gray-100 text-gray-800'
                            }`}>
                              {reportTypeConfig[report.report_type as keyof typeof reportTypeConfig]?.label || report.report_type}
                            </span>
                            <span>•</span>
                            <span>{formatDateTimeInBeijing(report.created_at)}</span>
                          </div>
                        </div>
                        <div className="flex items-center gap-2">
                          <button
                            onClick={() => handleView(report)}
                            className="px-3 py-1 bg-blue-600 text-white text-sm rounded hover:bg-blue-700 transition flex items-center gap-1"
                          >
                            <Eye className="w-4 h-4" />
                            查看
                          </button>
                          <button
                            onClick={() => handleExport(report.id, exportFormat)}
                            className="px-3 py-1 bg-green-600 text-white text-sm rounded hover:bg-green-700 transition flex items-center gap-1"
                            title={`导出为 ${exportFormatLabels[exportFormat]}`}
                          >
                            <Download className="w-4 h-4" />
                            导出
                          </button>
                          <button
                            onClick={() => handleDelete(report)}
                            className="px-3 py-1 bg-red-600 text-white text-sm rounded hover:bg-red-700 transition flex items-center gap-1"
                          >
                            <Trash2 className="w-4 h-4" />
                            删除
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {showModal && (
          <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
            <div className="bg-white rounded-lg p-6 max-w-md w-full max-h-[90vh] overflow-y-auto">
              <h3 className="text-lg font-semibold mb-4">生成报告</h3>
              <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-2">
                    报告类型
                  </label>
                  <select
                    value={reportType}
                    onChange={(e) => setReportType(e.target.value)}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  >
                    <option value="daily">每日舆情简报</option>
                    <option value="weekly">每周态势周报</option>
                    <option value="monthly">每月分析月报</option>
                    <option value="topic">专题报告</option>
                  </select>
                </div>

                {['daily', 'weekly', 'monthly'].includes(reportType) && (
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-2">
                      {reportType === 'daily' ? '选择日期' : '基准日期（可选，留空按最近一周 / 一月）'}
                    </label>
                    <input
                      type="date"
                      value={selectedDate}
                      onChange={(e) => setSelectedDate(e.target.value)}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>
                )}

                {reportType === 'topic' && (
                  <>
                    <div>
                      <label className="block text-sm font-medium text-gray-700 mb-2">
                        专题关键词
                      </label>
                      <input
                        type="text"
                        value={keyword}
                        onChange={(e) => setKeyword(e.target.value)}
                        placeholder="例如：暴雨、地震应急"
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                    </div>
                    <div className="grid grid-cols-1 gap-4">
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          起始日期（可选）
                        </label>
                        <input
                          type="date"
                          value={startDate}
                          onChange={(e) => setStartDate(e.target.value)}
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                        />
                      </div>
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-2">
                          结束日期（可选）
                        </label>
                        <input
                          type="date"
                          value={endDate}
                          onChange={(e) => setEndDate(e.target.value)}
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                        />
                      </div>
                    </div>
                  </>
                )}

                <div className="flex items-center gap-2 pt-4">
                  <button
                    onClick={handleGenerate}
                    disabled={generating}
                    className="flex-1 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition disabled:opacity-50"
                  >
                    {generating ? '生成中...' : '生成报告'}
                  </button>
                  <button
                    onClick={() => setShowModal(false)}
                    className="flex-1 px-4 py-2 bg-gray-200 text-gray-800 rounded-lg hover:bg-gray-300 transition"
                  >
                    取消
                  </button>
                </div>
              </div>
            </div>
          </div>
        )}

        {selectedReport && (
          <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
            <div className="bg-white rounded-lg max-w-4xl w-full max-h-[90vh] overflow-hidden flex flex-col">
              <div className="p-6 border-b border-gray-200 flex items-center justify-between">
                <h3 className="text-lg font-semibold">{selectedReport.title}</h3>
                <button
                  onClick={() => setSelectedReport(null)}
                  className="text-gray-500 hover:text-gray-700"
                >
                  ✕
                </button>
              </div>
              <div className="p-6 overflow-y-auto flex-1">
                <div className="prose prose-sm max-w-none whitespace-pre-wrap font-sans">
                  <ReactMarkdown>{reportContent}</ReactMarkdown>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </Layout>
  );
}
