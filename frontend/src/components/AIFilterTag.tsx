interface AIFilterTagProps {
    passed: boolean;
    reason?: string | null;
}

export function AIFilterTag({ passed, reason }: AIFilterTagProps) {
    if (passed) {
        return <span className="badge badge-ai-pass">正向</span>;
    }
    return (
        <span className="badge badge-ai-filtered" title={reason ?? ''}>
            重要
        </span>
    );
}
