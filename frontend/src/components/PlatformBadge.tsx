interface PlatformBadgeProps { platform: string; }

const MAP: Record<string, string> = {
    '微博': 'badge-weibo',
    '抖音': 'badge-douyin',
    '小红书': 'badge-xiaohongshu',
};

export function PlatformBadge({ platform }: PlatformBadgeProps) {
    const cls = MAP[platform] ?? 'badge-user';
    return (
        <span className={`badge ${cls}`}>
            {platform}
        </span>
    );
}
