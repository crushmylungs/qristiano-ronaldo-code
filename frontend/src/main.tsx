import { useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import bridge from '@vkontakte/vk-bridge';
import { ChevronDown, CircleHelp, FlaskConical } from 'lucide-react';
import { api, message, type Auth, type Config, type User } from './api';
import { Teacher } from './Teacher';
import { Student } from './Student';
import './styles.css';

const params = new URLSearchParams(location.search);
const vk = params.has('sign') ? params.toString() : '';
const roleName = { teacher: 'Преподаватель', student: 'Студент', leader: 'Староста' };

function App() {
  const [config, setConfig] = useState<Config>();
  const [choice, setChoice] = useState('');
  const [user, setUser] = useState<User>();
  const [error, setError] = useState('');
  const mode = config?.mode;
  const [actAsStudent, setActAsStudent] = useState(sessionStorage.getItem('attendance-act') === 'student');
  const auth: Auth = useMemo(
    () => config?.mode === 'demo' ? { demo: choice } : { vk, actAs: actAsStudent ? 'student' : undefined },
    [config?.mode, choice, vk, actAsStudent],
  );

  useEffect(() => {
    if (vk) void bridge.send('VKWebAppInit').catch(() => {});
    const controller = new AbortController();
    api<Config>('/config', {}, { signal: controller.signal }).then((data) => {
      if (controller.signal.aborted) return;
      setConfig(data);
      if (data.mode === 'demo' && data.demo_users.length) {
        const remembered = sessionStorage.getItem('attendance-demo');
        const preferred = data.demo_users.find((item) => item.id === remembered);
        const fragment = new URLSearchParams(location.hash.slice(1));
        const group = fragment.get('group');
        const options = data.demo_users.filter((item) => item.role !== 'teacher' && (!group || item.group === group));
        setChoice(fragment.has('mark')
          ? (options.some((item) => item.id === preferred?.id) ? preferred?.id : options[0]?.id) ?? 'teacher'
          : preferred?.id ?? 'teacher');
      }
    }).catch((cause) => { if (!controller.signal.aborted) setError(message(cause)); });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!mode || (mode === 'demo' && !choice)) return;
    if (mode === 'vk' && !vk) return;
    const controller = new AbortController();
    api<User>('/me', auth, { signal: controller.signal }).then((data) => {
      if (!controller.signal.aborted) setUser(data);
    }).catch((cause) => { if (!controller.signal.aborted) setError(message(cause)); });
    return () => controller.abort();
  }, [mode, auth, choice]);

  function refreshDemoAccounts() {
    if (mode === 'demo') void api<Config>('/config').then(setConfig).catch(() => {});
  }

  return <>
    <header className="topbar">
      <div className="topbar-inner">
        <div className="brand"><img src="/mark.svg" width="36" height="36" alt="" /><div><strong>Отметка</strong><small>{user?.group ? `ГРУППА ${user.group}` : 'ПОСЕЩАЕМОСТЬ'}</small></div></div>
        {config?.mode === 'demo' && config.demo_users.length > 0 ?
          <div className="top-actions"><span className="demo-badge"><FlaskConical size={14} /> Демо</span>
            <label className="select-wrap role-select"><select aria-label="Роль в демонстрации" value={choice} onChange={(event) => {
              setError(''); setUser(undefined); setChoice(event.target.value); sessionStorage.setItem('attendance-demo', event.target.value);
            }}>
              {config.demo_users.map((item) => <option key={item.id} value={item.id}>{item.role === 'teacher' ? 'Преподаватель' : `${item.name} · ${item.group}${item.role === 'leader' ? ' · староста' : ''}`}</option>)}
            </select><ChevronDown size={15} /></label></div>
        : user?.alt ?
          <button type="button" className="role-switch" onClick={() => {
            setError(''); setUser(undefined);
            const next = !actAsStudent;
            setActAsStudent(next); sessionStorage.setItem('attendance-act', next ? 'student' : 'teacher');
          }}>
            {actAsStudent ? `В режим преподавателя` : `В режим студента`}
          </button>
        : user && <span className="top-role">{roleName[user.role]}</span>}
      </div>
    </header>
    {error ? <main className="shell"><div role="alert" className="alert error">{error}</div></main>
      : config?.mode === 'vk' && !vk ? <main className="shell student-shell"><section className="card student-card">
        <span className="mini-icon student-icon"><CircleHelp size={26} /></span><h1>Откройте во ВКонтакте</h1>
        <p>Для входа откройте мини-приложение из ВКонтакте или отсканируйте QR-код преподавателя.</p></section></main>
      : config?.mode === 'demo' && !config.demo_users.length ? <main className="shell"><p className="alert error">Демонстрация доступна только на этом компьютере.</p></main>
      : !config || !user ? <main className="shell"><div className="card loading" role="status">Загружаем приложение…</div></main>
      : user.role === 'teacher' ? <Teacher auth={auth} defaultGroup={config.group} onRosterChange={refreshDemoAccounts} />
      : <Student key={choice || 'vk'} auth={auth} group={user.group ?? config.group} name={user.name} leader={user.role === 'leader'} />}
    <footer className="footer"><div className="shell footer-inner"><span>Отметка{user?.group ? ` · Группа ${user.group}` : ''}</span><span>{config?.teacher ?? ''}</span></div></footer>
  </>;
}

createRoot(document.getElementById('root')!).render(<App />);
