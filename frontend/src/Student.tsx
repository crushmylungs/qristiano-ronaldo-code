import { useEffect, useState, type FormEvent } from 'react';
import bridge, { type VKBridgeSubscribeHandler } from '@vkontakte/vk-bridge';
import { CheckCircle2, Crown, ScanLine, Users } from 'lucide-react';
import { api, message, type Auth, type LeaderGroup } from './api';

function codeFrom(value: string) {
  const clean = value.trim();
  const fragment = clean.includes('#') ? clean.slice(clean.indexOf('#') + 1) : clean;
  const code = new URLSearchParams(fragment).get('mark') ?? fragment;
  const match = /^(\d+)\.([a-f0-9]{32})$/.exec(code);
  if (!match) return null;
  const lesson_id = Number(match[1]);
  return Number.isSafeInteger(lesson_id) && lesson_id > 0 ? { lesson_id, token: match[2] } : null;
}

export function Student({ auth, group, name, leader }: { auth: Auth; group: string; name: string; leader: boolean }) {
  const [value, setValue] = useState(location.hash ? location.href : '');
  const [showGroup, setShowGroup] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<{ result: 'present' | 'already_present'; subject: string } | null>(null);
  const canScan = Boolean(auth.vk && bridge.supports('VKWebAppOpenCodeReader'));
  const code = codeFrom(value);

  useEffect(() => {
    function applyCode(next: string) {
      if (!codeFrom(next)) return;
      setValue(next);
      setError('');
      setResult(null);
      setShowGroup(false);
    }
    function hashChanged() { applyCode(location.hash); }
    window.addEventListener('hashchange', hashChanged);
    const onFragment: VKBridgeSubscribeHandler = ({ detail }) => {
      if (detail.type === 'VKWebAppChangeFragment') applyCode(detail.data.location);
    };
    if (auth.vk) bridge.subscribe(onFragment);
    return () => {
      window.removeEventListener('hashchange', hashChanged);
      if (auth.vk) bridge.unsubscribe(onFragment);
    };
  }, [auth.vk]);

  async function mark(event: FormEvent) {
    event.preventDefault();
    if (!code) { setError('Нужна ссылка из QR-кода, который показывает преподаватель.'); return; }
    setBusy(true); setError('');
    try {
      setResult(await api('/attendance/mark', auth, { method: 'POST', body: JSON.stringify(code) }));
    } catch (cause) {
      setError(message(cause));
    } finally { setBusy(false); }
  }

  async function scan() {
    setBusy(true); setError('');
    try {
      const response = await bridge.send('VKWebAppOpenCodeReader');
      if (!codeFrom(response.code_data)) setError('Это не код занятия. Отсканируйте QR с экрана преподавателя.');
      else setValue(response.code_data);
    } catch {
      setError('Не удалось считать код. Попробуйте ещё раз или откройте QR обычной камерой телефона.');
    } finally { setBusy(false); }
  }

  return <main className="shell student-shell">
    <span className="eyebrow"><span className="dot" /> Группа {group}</span>
    <h1>{showGroup ? 'Моя группа' : 'Отметка на занятии'}</h1><p className="muted">{name}{leader ? ' · староста' : ''}</p>
    {leader && <nav className="leader-nav" aria-label="Разделы старосты">
      <button type="button" className={`button ${showGroup ? 'button-outline' : 'button-primary'}`}
        aria-pressed={!showGroup} onClick={() => setShowGroup(false)}><ScanLine size={17} /> Отметка</button>
      <button type="button" className={`button ${showGroup ? 'button-primary' : 'button-outline'}`}
        aria-pressed={showGroup} onClick={() => setShowGroup(true)}><Users size={17} /> Моя группа</button>
    </nav>}
    {showGroup ? <LeaderRoster auth={auth} /> : <section className="card student-card">
      <span className="mini-icon student-icon">{result ? <CheckCircle2 size={27} /> : <ScanLine size={27} />}</span>
      {result ? <>
        <h2>{result.result === 'present' ? 'Присутствие подтверждено' : 'Вы уже отметились'}</h2>
        <p>{result.subject} · группа {group}</p>
        <button className="button button-outline" onClick={() => { setResult(null); setValue(''); }}>Отметиться на другом занятии</button>
      </> : <>
        <h2>{code ? 'QR-код получен' : 'Отсканируйте QR-код'}</h2>
        <p>{code ? 'Подтвердите присутствие под своим аккаунтом.' : 'Наведите камеру телефона на код, который показывает преподаватель.'}</p>
        {error && <p role="alert" className="alert error">{error}</p>}
        {canScan && !code && <button className="button button-primary" disabled={busy} onClick={() => void scan()}><ScanLine size={18} /> Сканировать QR</button>}
        <form onSubmit={(event) => void mark(event)}>
          {(!code || auth.demo) && <label>Ссылка на занятие<input type="text" placeholder="Вставьте ссылку из QR-кода" value={value}
            onChange={(event) => { setValue(event.target.value); setError(''); }} /></label>}
          <button className={`button ${canScan && !code ? 'button-outline' : 'button-primary'}`} disabled={busy || !code} type="submit">
            <CheckCircle2 size={18} /> Подтвердить присутствие</button>
        </form>
      </>}
    </section>}
  </main>;
}


function LeaderRoster({ auth }: { auth: Auth }) {
  const [roster, setRoster] = useState<LeaderGroup>();
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    api<LeaderGroup>('/leader/group', auth, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setRoster(data); })
      .catch((cause) => { if (!controller.signal.aborted) setError(message(cause)); });
    return () => controller.abort();
  }, [auth]);
  if (error) return <p role="alert" className="alert error">{error}</p>;
  if (!roster) return <div className="card loading" role="status">Загружаем состав группы…</div>;
  return <section className="card group-card">
    <div className="section-kicker"><Crown size={17} /> Кабинет старосты</div>
    <h2>Группа {roster.code}</h2>
    <p className="muted">{roster.title || 'Состав группы'} · {roster.students.length} в списке</p>
    <div className="leader-members">{roster.students.map((student) => <div className="student-row" key={student.id}>
      <div className="student-name"><strong>{student.name}</strong></div>
      {!!student.is_leader && <span className="pill present">Староста</span>}
    </div>)}</div>
  </section>;
}
