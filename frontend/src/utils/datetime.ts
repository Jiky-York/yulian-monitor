const BEIJING_TIMEZONE = 'Asia/Shanghai';

export function formatDateTimeInBeijing(value?: string | null) {
  if (!value) return '-';
  return new Date(value).toLocaleString('zh-CN', {
    hour12: false,
    timeZone: BEIJING_TIMEZONE,
  });
}

export function formatDateInBeijing(value?: string | null) {
  if (!value) return '-';
  return new Date(value).toLocaleDateString('zh-CN', {
    timeZone: BEIJING_TIMEZONE,
  });
}

export function todayInBeijing() {
  const formatter = new Intl.DateTimeFormat('en-CA', {
    timeZone: BEIJING_TIMEZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  });
  return formatter.format(new Date());
}
