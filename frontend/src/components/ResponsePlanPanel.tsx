import { AlertTriangle, Clock, Users, TrendingUp, CheckCircle } from 'lucide-react';

interface ResponsePlan {
  response_level: string;
  level_name: string;
  level_icon: string;
  priority: string;
  time_limit: string;
  description: string;
  actions: string[];
  resources: string[];
  escalation_conditions: string[];
  monitoring_points: string[];
  risk_level: string;
  credibility_score: number;
}

interface Props {
  responsePlan: ResponsePlan | null;
  onGenerate?: () => void;
}

export function ResponsePlanPanel({ responsePlan, onGenerate }: Props) {
  if (!responsePlan) {
    return (
      <div className="text-center py-8">
        <button
          onClick={onGenerate}
          className="px-6 py-3 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition"
        >
          生成分级响应建议
        </button>
      </div>
    );
  }

  const getLevelColor = (level: string) => {
    if (level === 'L3') return 'from-red-50 to-red-100 border-red-300';
    if (level === 'L2') return 'from-yellow-50 to-yellow-100 border-yellow-300';
    return 'from-green-50 to-green-100 border-green-300';
  };

  const getLevelTextColor = (level: string) => {
    if (level === 'L3') return 'text-red-700';
    if (level === 'L2') return 'text-yellow-700';
    return 'text-green-700';
  };

  const getPriorityBadge = (priority: string) => {
    const configs: Record<string, { bg: string; text: string }> = {
      '紧急': { bg: 'bg-red-100', text: 'text-red-800' },
      '高': { bg: 'bg-orange-100', text: 'text-orange-800' },
      '中': { bg: 'bg-yellow-100', text: 'text-yellow-800' },
      '低': { bg: 'bg-green-100', text: 'text-green-800' }
    };
    const config = configs[priority] || configs['中'];
    return (
      <span className={`px-3 py-1 rounded-full text-sm font-medium ${config.bg} ${config.text}`}>
        {priority}优先级
      </span>
    );
  };

  return (
    <div className="space-y-6">
      {/* 响应等级概览 */}
      <div className={`bg-gradient-to-r ${getLevelColor(responsePlan.response_level)} rounded-lg p-6 border-2`}>
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-3">
            <span className="text-4xl">{responsePlan.level_icon}</span>
            <div>
              <h3 className={`text-2xl font-bold ${getLevelTextColor(responsePlan.response_level)}`}>
                {responsePlan.response_level} - {responsePlan.level_name}
              </h3>
              <p className="text-sm text-gray-600 mt-1">{responsePlan.description}</p>
            </div>
          </div>
          {getPriorityBadge(responsePlan.priority)}
        </div>
        <div className="grid grid-cols-2 gap-4 mt-4">
          <div className="flex items-center gap-2 text-sm">
            <Clock size={16} className="text-gray-600" />
            <span className="font-medium">响应时限:</span>
            <span className={getLevelTextColor(responsePlan.response_level)}>
              {responsePlan.time_limit}
            </span>
          </div>
          <div className="flex items-center gap-2 text-sm">
            <AlertTriangle size={16} className="text-gray-600" />
            <span className="font-medium">风险等级:</span>
            <span className="font-semibold">{responsePlan.risk_level}</span>
          </div>
        </div>
      </div>

      {/* 行动清单 */}
      <div className="bg-white border border-gray-200 rounded-lg p-6">
        <div className="flex items-center gap-2 mb-4">
          <CheckCircle size={20} className="text-blue-600" />
          <h4 className="font-semibold text-gray-900">行动清单</h4>
        </div>
        <div className="space-y-2">
          {responsePlan.actions.map((action, idx) => (
            <div key={idx} className="flex items-start gap-3">
              <div className="flex-shrink-0 w-6 h-6 rounded-full bg-blue-100 text-blue-700 text-xs flex items-center justify-center font-medium mt-0.5">
                {idx + 1}
              </div>
              <p className="text-sm text-gray-700 flex-1">{action}</p>
            </div>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* 所需资源 */}
        <div className="bg-white border border-gray-200 rounded-lg p-6">
          <div className="flex items-center gap-2 mb-4">
            <Users size={20} className="text-purple-600" />
            <h4 className="font-semibold text-gray-900">所需资源</h4>
          </div>
          <div className="space-y-2">
            {responsePlan.resources.map((resource, idx) => (
              <div key={idx} className="flex items-center gap-2">
                <div className="w-1.5 h-1.5 rounded-full bg-purple-500"></div>
                <span className="text-sm text-gray-700">{resource}</span>
              </div>
            ))}
          </div>
        </div>

        {/* 监测要点 */}
        <div className="bg-white border border-gray-200 rounded-lg p-6">
          <div className="flex items-center gap-2 mb-4">
            <TrendingUp size={20} className="text-green-600" />
            <h4 className="font-semibold text-gray-900">监测要点</h4>
          </div>
          <div className="space-y-2">
            {responsePlan.monitoring_points.map((point, idx) => (
              <div key={idx} className="flex items-center gap-2">
                <div className="w-1.5 h-1.5 rounded-full bg-green-500"></div>
                <span className="text-sm text-gray-700">{point}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* 升级条件 */}
      <div className="bg-orange-50 border border-orange-200 rounded-lg p-6">
        <div className="flex items-center gap-2 mb-4">
          <AlertTriangle size={20} className="text-orange-600" />
          <h4 className="font-semibold text-gray-900">升级条件</h4>
        </div>
        <div className="space-y-2">
          {responsePlan.escalation_conditions.map((condition, idx) => (
            <div key={idx} className="flex items-start gap-2">
              <span className="text-orange-600 font-bold text-sm mt-0.5">▲</span>
              <span className="text-sm text-gray-700">{condition}</span>
            </div>
          ))}
        </div>
      </div>

      {/* 刷新按钮 */}
      {onGenerate && (
        <div className="text-center">
          <button
            onClick={onGenerate}
            className="px-4 py-2 text-sm text-blue-600 hover:bg-blue-50 rounded-lg transition"
          >
            重新生成
          </button>
        </div>
      )}
    </div>
  );
}
