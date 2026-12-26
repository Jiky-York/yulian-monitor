import React from 'react';
import { ArrowUpRight, ArrowDownRight } from 'lucide-react';

interface StatCardProps {
    icon: React.ComponentType<{ className?: string }>;
    label: string;
    value: string | number;
    trend?: {
        value: string;
        isPositive: boolean;
    };
}

export function StatCard({ icon: Icon, label, value, trend }: StatCardProps) {
    return (
        <div className="stat-card">
            <div className="stat-header">
                <h3 className="stat-label">{label}</h3>
                <Icon className="stat-icon" />
            </div>
            <div className="stat-info">
                <div className="stat-value">{typeof value === 'number' ? value.toLocaleString() : value}</div>
                {trend && (
                    <div className="stat-trend">
                        {trend.isPositive ? (
                            <ArrowUpRight className="stat-trend-icon" style={{ color: '#10B981' }} />
                        ) : (
                            <ArrowDownRight className="stat-trend-icon" style={{ color: '#DC2626' }} />
                        )}
                        <span className="stat-trend-value" style={{ color: trend.isPositive ? '#10B981' : '#DC2626' }}>
                            {trend.value}
                        </span>
                        <span className="stat-trend-label">vs 上周期</span>
                    </div>
                )}
            </div>
        </div>
    );
}
