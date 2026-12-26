import { Shield, CheckCircle, XCircle, AlertCircle } from 'lucide-react';

interface CredibilityDetail {
  overall_score: number;
  source_score: number;
  verification_score: number;
  spatial_score: number;
  feature_score: number;
  conclusion: string;
  article_count: number;
  platform_count: number;
  details?: {
    source_analysis?: any;
    verification_analysis?: any;
    spatial_analysis?: any;
    feature_analysis?: any;
  };
}

interface Props {
  credibility: CredibilityDetail | null;
  onRefresh?: () => void;
}

export function CredibilityPanel({ credibility, onRefresh }: Props) {
  if (!credibility) {
    return (
      <div className="text-center py-8">
        <button
          onClick={onRefresh}
          className="px-6 py-3 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition"
        >
          计算可信度评分
        </button>
      </div>
    );
  }

  const getScoreColor = (score: number) => {
    if (score >= 80) return 'text-green-600';
    if (score >= 60) return 'text-yellow-600';
    if (score >= 40) return 'text-orange-600';
    return 'text-red-600';
  };

  const getScoreIcon = (score: number) => {
    if (score >= 80) return <CheckCircle size={20} className="text-green-600" />;
    if (score >= 60) return <AlertCircle size={20} className="text-yellow-600" />;
    return <XCircle size={20} className="text-red-600" />;
  };

  const dimensions = [
    {
      name: '信源可信度',
      score: credibility.source_score,
      key: 'source_analysis',
      description: '评估信息发布者的权威性和可靠性'
    },
    {
      name: '交叉验证',
      score: credibility.verification_score,
      key: 'verification_analysis',
      description: '多源信息相互印证程度'
    },
    {
      name: '空间验证',
      score: credibility.spatial_score,
      key: 'spatial_analysis',
      description: '地理位置信息的一致性'
    },
    {
      name: 'AI特征识别',
      score: credibility.feature_score,
      key: 'feature_analysis',
      description: '内容真实性AI分析'
    }
  ];

  return (
    <div className="space-y-6">
      {/* 综合评分 */}
      <div className="bg-gradient-to-r from-blue-50 to-indigo-50 rounded-lg p-6 border border-blue-200">
        <div className="flex items-center gap-3 mb-3">
          <Shield size={24} className="text-blue-600" />
          <h3 className="text-lg font-bold text-gray-900">综合可信度评分</h3>
        </div>
        <div className="flex items-baseline gap-2 mb-3">
          <span className={`text-5xl font-bold ${getScoreColor(credibility.overall_score)}`}>
            {credibility.overall_score}
          </span>
          <span className="text-2xl text-gray-500">/100</span>
        </div>
        <p className="text-sm text-gray-700 leading-relaxed">{credibility.conclusion}</p>
        <div className="mt-3 flex gap-4 text-xs text-gray-600">
          <span>文章 {credibility.article_count} 篇</span>
          <span>平台 {credibility.platform_count} 个</span>
        </div>
      </div>

      {/* 四维分析 */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {dimensions.map((dim) => {
          const analysis = credibility.details?.[dim.key as keyof typeof credibility.details];
          return (
            <div key={dim.key} className="bg-white border border-gray-200 rounded-lg p-4 hover:shadow-md transition">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  {getScoreIcon(dim.score)}
                  <h4 className="font-semibold text-gray-900">{dim.name}</h4>
                </div>
                <span className={`text-2xl font-bold ${getScoreColor(dim.score)}`}>
                  {dim.score}
                </span>
              </div>
              <p className="text-xs text-gray-500 mb-3">{dim.description}</p>
              
              {analysis && (
                <div className="space-y-2 text-xs">
                  {/* 信源分析详情 */}
                  {dim.key === 'source_analysis' && analysis.reason && (
                    <div className="bg-gray-50 rounded p-2">
                      <div className="flex items-center gap-1 mb-1">
                        <span className="font-medium">质量等级:</span>
                        <span className={`px-2 py-0.5 rounded ${
                          analysis.quality_level === '高' ? 'bg-green-100 text-green-700' :
                          analysis.quality_level === '中等' ? 'bg-yellow-100 text-yellow-700' :
                          'bg-red-100 text-red-700'
                        }`}>
                          {analysis.quality_level}
                        </span>
                      </div>
                      <p className="text-gray-700">{analysis.reason}</p>
                      {analysis.source_breakdown && (
                        <div className="mt-2 flex gap-2 flex-wrap">
                          {Object.entries(analysis.source_breakdown as Record<string, number>).map(([type, count]) => (
                            count > 0 && (
                              <span key={type} className="px-2 py-0.5 bg-white border rounded text-xs">
                                {type}: {count}
                              </span>
                            )
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {/* 交叉验证详情 */}
                  {dim.key === 'verification_analysis' && analysis.reason && (
                    <div className="bg-gray-50 rounded p-2">
                      <div className="flex items-center gap-1 mb-1">
                        <span className="font-medium">覆盖程度:</span>
                        <span className={`px-2 py-0.5 rounded ${
                          analysis.coverage_level === '充分' ? 'bg-green-100 text-green-700' :
                          analysis.coverage_level === '较好' ? 'bg-blue-100 text-blue-700' :
                          analysis.coverage_level === '一般' ? 'bg-yellow-100 text-yellow-700' :
                          'bg-red-100 text-red-700'
                        }`}>
                          {analysis.coverage_level}
                        </span>
                      </div>
                      <p className="text-gray-700">{analysis.reason}</p>
                      {analysis.platforms && (
                        <div className="mt-2 flex gap-1 flex-wrap">
                          {analysis.platforms.map((p: string) => (
                            <span key={p} className="px-2 py-0.5 bg-white border rounded text-xs">
                              {p}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {/* 空间验证详情 */}
                  {dim.key === 'spatial_analysis' && analysis.reason && (
                    <div className="bg-gray-50 rounded p-2">
                      <div className="flex items-center gap-1 mb-1">
                        <span className="font-medium">位置覆盖:</span>
                        <span className="text-gray-700">{analysis.coverage_rate}%</span>
                      </div>
                      <p className="text-gray-700">{analysis.reason}</p>
                      {analysis.sample_locations && analysis.sample_locations.length > 0 && (
                        <div className="mt-2 text-xs text-gray-500">
                          示例位置: {analysis.sample_locations.slice(0, 3).join(', ')}
                        </div>
                      )}
                    </div>
                  )}

                  {/* AI特征详情 */}
                  {dim.key === 'feature_analysis' && analysis.key_findings && (
                    <div className="bg-gray-50 rounded p-2">
                      <p className="text-gray-700 mb-2">{analysis.key_findings}</p>
                      <div className="grid grid-cols-2 gap-2 text-xs">
                        {analysis.detail_richness && (
                          <div>
                            <span className="text-gray-500">详实度:</span>
                            <span className="ml-1 font-medium">{analysis.detail_richness}</span>
                          </div>
                        )}
                        {analysis.emotion_level && (
                          <div>
                            <span className="text-gray-500">情绪化:</span>
                            <span className="ml-1 font-medium">{analysis.emotion_level}</span>
                          </div>
                        )}
                        {analysis.consistency && (
                          <div>
                            <span className="text-gray-500">一致性:</span>
                            <span className="ml-1 font-medium">{analysis.consistency}</span>
                          </div>
                        )}
                        {analysis.logic_check && (
                          <div>
                            <span className="text-gray-500">逻辑:</span>
                            <span className="ml-1 font-medium">{analysis.logic_check}</span>
                          </div>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* 刷新按钮 */}
      {onRefresh && (
        <div className="text-center">
          <button
            onClick={onRefresh}
            className="px-4 py-2 text-sm text-blue-600 hover:bg-blue-50 rounded-lg transition"
          >
            重新计算
          </button>
        </div>
      )}
    </div>
  );
}
