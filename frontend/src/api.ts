export type DemoUser = { id: string; name: string; role: 'teacher' | 'student' | 'leader'; group: string | null };
export type Config = { mode: 'demo' | 'vk'; group: string; teacher: string; demo_users: DemoUser[] };
export type User = Omit<DemoUser, 'id'> & { alt?: { role: DemoUser['role']; name: string; group: string | null } };
export type Group = {
  code: string; title: string; archived: boolean; student_count: number;
  leader_id: number | null; leader_name: string | null;
};
export type Member = { id: number; name: string; vk_id: string | null; is_leader: number };
export type GroupDetail = Group & { students: Member[] };
export type LeaderGroup = { code: string; title: string; students: Omit<Member, 'vk_id'>[] };

export type Status = 'present' | 'absent';

export type Lesson = {
  id: number;
  subject: string;
  group: string;
  starts_at: string;
  closes_at: string;
  closed_at: string | null;
  accepts_marks: boolean;
};

export type StudentRow = {
  id: number;
  name: string;
  status: Status | null;
  source: 'qr' | 'manual' | 'auto' | null;
  marked_at: string | null;
};

export type LessonDetail = Lesson & {
  qr: { fragment: string; vk_url: string | null; rotates_in: number } | null;
  students: StudentRow[];
};

export type Auth = { demo?: string; vk?: string; actAs?: 'student' };

export async function request(path: string, auth: Auth = {}, options: RequestInit = {}) {
  const headers = new Headers(options.headers);
  if (auth.demo) headers.set('X-Demo-User', auth.demo);
  if (auth.vk) headers.set('X-VK-Launch-Params', auth.vk);
  if (auth.actAs) headers.set('X-Act-As', auth.actAs);
  if (options.body) headers.set('Content-Type', 'application/json');
  const response = await fetch('/api' + path, { ...options, headers, cache: 'no-store' });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(typeof data?.detail === 'string' ? data.detail
      : response.status === 422 ? 'Проверьте заполненные поля и попробуйте ещё раз.'
      : 'Не удалось выполнить запрос. Попробуйте ещё раз.');
  }
  return response;
}

export async function api<T>(path: string, auth?: Auth, options?: RequestInit): Promise<T> {
  return (await request(path, auth, options)).json();
}

export async function downloadReport(id: number, auth: Auth) {
  const response = await request(`/lessons/${id}/export`, auth);
  const filename = response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1];
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = filename || `attendance-${id}.xlsx`;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

export function message(error: unknown) {
  if (error instanceof TypeError) return 'Не удалось связаться с сервером. Проверьте подключение и повторите попытку.';
  return error instanceof Error ? error.message : 'Не удалось выполнить действие.';
}

export function formatDate(value: string, timeOnly = false) {
  return new Intl.DateTimeFormat('ru-RU', {
    ...(timeOnly ? {} : { day: 'numeric', month: 'short' }),
    hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Moscow',
  }).format(new Date(value));
}
