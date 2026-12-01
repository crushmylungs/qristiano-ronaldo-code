import { useEffect, useState, type FormEvent } from 'react';
import {
  ArrowDownToLine, ArrowLeft, ArrowRight, CalendarDays, Check, ChevronDown, ClipboardList,
  Clock3, History, ListChecks, Play, QrCode, ScanLine, Search, Users, X,
} from 'lucide-react';
import { QRCodeSVG } from 'qrcode.react';
import {
  api, downloadReport, formatDate, message, type Auth, type Group, type Lesson, type LessonDetail, type Status,
} from './api';
import { Groups } from './Groups';

const statusLabel = { present: 'Присутствует', absent: 'Отсутствует', pending: 'Не отметился' };

export function Teacher({ auth, defaultGroup, onRosterChange }: {
  auth: Auth; defaultGroup: string; onRosterChange: () => void;
}) {
  const [lessons, setLessons] = useState<Lesson[]>([]);
  const [selected, select] = useState<number | null>(null);
  const [detail, setDetail] = useState<LessonDetail | null>(null);
  const [tab, setTab] = useState<'current' | 'history' | 'groups'>('current');
  const [groups, setGroups] = useState<Group[]>([]);
  const [groupChoice, chooseGroup] = useState(defaultGroup);
  const [historyGroup, setHistoryGroup] = useState('');
  const [subject, setSubject] = useState('');
  const [minutes, setMinutes] = useState(15);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<Status | 'pending' | 'all'>('all');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState('');
  const [connection, setConnection] = useState('');
  const [notice, setNotice] = useState('');
  const [confirm, setConfirm] = useState(false);
  const [copying, setCopying] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api<Lesson[]>('/lessons', auth, { signal: controller.signal }),
      api<Group[]>('/groups', auth, { signal: controller.signal }),
    ]).then(([items, roster]) => {
      if (controller.signal.aborted) return;
      setLessons(items);
      setGroups(roster);
      select(items.find((lesson) => !lesson.closed_at)?.id ?? null);
    }).catch((cause) => {
      if (!controller.signal.aborted) setError(message(cause));
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [auth]);

  useEffect(() => {
    if (selected === null || tab !== 'current') return;
    const controller = new AbortController();
    let next: number | undefined;
    async function refresh() {
      try {
        const data = await api<LessonDetail>(`/lessons/${selected}`, auth, { signal: controller.signal });
        if (!controller.signal.aborted) {
          setDetail(data);
          setConnection('');
          if (!data.closed_at) next = window.setTimeout(refresh, 2000);
        }
      } catch (cause) {
        if (!controller.signal.aborted) {
          setConnection(message(cause));
          next = window.setTimeout(refresh, 4000);
        }
      }
    }
    void refresh();
    return () => { controller.abort(); window.clearTimeout(next); };
  }, [auth, selected, revision, tab]);

  const lesson = detail?.id === selected ? detail : null;
  const availableGroups = groups.filter((item) => !item.archived);
  const group = availableGroups.find((item) => item.code === groupChoice) ?? availableGroups[0];
  const visibleLessons = historyGroup ? lessons.filter((item) => item.group === historyGroup) : lessons;
  const active = lessons.find((item) => !item.closed_at);
  const students = lesson?.students ?? [];
  const present = students.filter((student) => student.status === 'present').length;
  const absent = students.filter((student) => student.status === 'absent').length;
  const pending = students.length - present - absent;
  const rows = students.filter((student) =>
    (filter === 'all' || (student.status ?? 'pending') === filter)
    && student.name.toLocaleLowerCase('ru').includes(query.trim().toLocaleLowerCase('ru')));
  const qr = lesson?.qr;
  const qrUrl = qr ? qr.vk_url ?? `${location.origin}/#${qr.fragment}&group=${lesson?.group}` : '';

  async function perform(fn: () => Promise<void>) {
    setBusy(true); setError(''); setNotice('');
    try { await fn(); } catch (cause) { setError(message(cause)); } finally { setBusy(false); }
  }

  function openLesson(id: number | null) {
    select(id); setTab('current'); setQuery(''); setFilter('all');
    setNotice(''); setError(''); setConnection(''); setConfirm(false);
  }

  function start(event: FormEvent) {
    event.preventDefault();
    if (!group) return;
    void perform(async () => {
      const newLesson = await api<Lesson>('/lessons', auth, {
        method: 'POST', body: JSON.stringify({ subject, minutes, group: group.code }),
      });
      setLessons((items) => [newLesson, ...items]);
      openLesson(newLesson.id);
      setSubject('');
    });
  }

  function finish() {
    if (!lesson) return;
    void perform(async () => {
      const closed = await api<Lesson>(`/lessons/${lesson.id}/close`, auth, { method: 'POST' });
      setLessons((items) => items.map((item) => item.id === closed.id ? closed : item));
      setDetail((old) => old && old.id === closed.id ? {
        ...old, ...closed, qr: null,
        students: old.students.map((student) => student.status ? student : { ...student, status: 'absent', source: 'auto' }),
      } : old);
      setRevision((n) => n + 1);
      setConfirm(false);
      setFilter('all');
      try {
        await downloadReport(closed.id, auth);
        setNotice('Отметка завершена. Скачивание отчёта началось.');
      } catch {
        setError('Отметка завершена. Чтобы получить файл, нажмите «Скачать Excel».');
      }
    });
  }

  function correct(id: number, status: Status) {
    if (!lesson) return;
    void perform(async () => {
      await api(`/lessons/${lesson.id}/students/${id}`, auth, {
        method: 'PATCH', body: JSON.stringify({ status }),
      });
      setRevision((n) => n + 1);
      setNotice('Статус сохранён.');
    });
  }

  async function copyLink() {
    try {
      await navigator.clipboard.writeText(qrUrl);
      setCopying(true);
      window.setTimeout(() => setCopying(false), 1800);
    } catch {
      setError('Не удалось скопировать ссылку. Откройте её кнопкой «Открыть ссылку».');
    }
  }

  return <main className="shell">
    <nav className="tabs" aria-label="Разделы преподавателя">
      <button className={tab === 'current' ? 'tab active' : 'tab'} aria-current={tab === 'current' ? 'page' : undefined}
        onClick={() => openLesson(active?.id ?? null)}><CalendarDays size={17} /> Занятие</button>
      <button className={tab === 'history' ? 'tab active' : 'tab'} aria-current={tab === 'history' ? 'page' : undefined}
        onClick={() => { setTab('history'); setError(''); setNotice(''); setConfirm(false); }}>
        <History size={17} /> История</button>
      <button className={tab === 'groups' ? 'tab active' : 'tab'} aria-current={tab === 'groups' ? 'page' : undefined}
        onClick={() => { setTab('groups'); setError(''); setNotice(''); setConfirm(false); }}>
        <Users size={17} /> Группы</button>
    </nav>
    <header className="page-head">
      <div>
        <span className="eyebrow"><span className="dot" /> {tab === 'groups' || tab === 'history' ? 'Преподаватель'
          : lesson?.group || group ? `Группа ${lesson?.group ?? group?.code}` : 'Преподаватель'}</span>
        <h1>{tab === 'groups' ? 'Группы' : tab === 'history' ? 'История занятий' : lesson ? lesson.subject : 'Посещаемость'}</h1>
        <p>{tab === 'groups' ? 'Управляйте составом групп и назначайте старост.' : tab === 'history' ? 'Откройте занятие, чтобы посмотреть список или скачать отчёт.'
          : lesson ? `${formatDate(lesson.starts_at)} · время по Москве`
          : 'Начните занятие и соберите отметки группы по QR-коду.'}</p>
      </div>
      {tab === 'current' && lesson?.closed_at && <button className="button button-outline" onClick={() => openLesson(active?.id ?? null)}>
        <ArrowLeft size={17} /> {active ? 'К текущему занятию' : 'К новому занятию'}</button>}
    </header>
    {error && <p role="alert" className="alert error">{error}</p>}
    {connection && tab === 'current' && <p role="alert" className="alert error">{connection}</p>}
    {notice && <p role="status" className="alert success">{notice}</p>}
    {loading ? <div className="card loading" role="status">Загружаем занятия…</div>
      : tab === 'groups' ? <Groups auth={auth} groups={groups} defaultGroup={group?.code ?? defaultGroup}
        refresh={async () => { setGroups(await api<Group[]>('/groups', auth)); onRosterChange(); }} />
      : tab === 'history' ? <section className="card history">
        {lessons.length > 0 && <label className="select-wrap filter history-filter">
          <select aria-label="Группа в истории" value={historyGroup} onChange={(event) => setHistoryGroup(event.target.value)}>
            <option value="">Все группы</option>
            {Array.from(new Set(lessons.map((item) => item.group))).sort().map((code) => <option key={code} value={code}>Группа {code}</option>)}
          </select><ChevronDown size={14} />
        </label>}
        {visibleLessons.length === 0 ? <div className="empty"><History size={30} /><h2>Пока нет занятий</h2>
          <p>После первого занятия здесь появится его история.</p></div>
          : visibleLessons.map((item) => <button className="history-item" key={item.id} onClick={() => openLesson(item.id)}>
            <span className="mini-icon"><CalendarDays size={19} /></span>
            <span className="history-name"><strong>{item.subject}</strong><small>Группа {item.group} · {formatDate(item.starts_at)} МСК</small></span>
            <span className={`pill ${item.closed_at ? 'pending' : 'present'}`}>{item.closed_at ? 'Завершено' : 'Текущее'}</span>
            <ArrowRight size={17} className="history-arrow" />
          </button>)}
      </section>
      : !lesson && selected !== null ? <div className="card loading" role="status">Загружаем список группы…</div>
      : !lesson ? <div className="dashboard">
        <section className="card dark start-card">
          <div className="start-heading"><span className="dark-icon"><QrCode size={23} /></span><span>Новое занятие</span></div>
          <h2>Начать отметку</h2>
          <p>Укажите название и время, в течение которого студенты смогут отметиться.</p>
          <form className="start-form" onSubmit={start}>
            <label>Группа<span className="select-wrap"><select value={group?.code ?? ''} onChange={(event) => chooseGroup(event.target.value)}>
              {!group && <option value="">Нет активных групп</option>}
              {availableGroups.map((item) => <option key={item.code} value={item.code}>
                {item.code}{item.title ? ` · ${item.title}` : ''} · в списке: {item.student_count}
              </option>)}
            </select><ChevronDown size={15} /></span></label>
            {(!group || group.student_count === 0) && <p className="form-hint">Добавьте студентов в разделе «Группы».</p>}
            <label>Название занятия<input required maxLength={120} placeholder="Например, системный анализ" value={subject}
              onChange={(event) => setSubject(event.target.value)} /></label>
            <label>Время для отметки<span className="select-wrap"><select value={minutes} onChange={(event) => setMinutes(Number(event.target.value))}>
              {[5, 10, 15, 20, 30, 45, 90].map((n) => <option key={n} value={n}>{n} мин</option>)}
            </select><ChevronDown size={15} /></span></label>
            <button className="button button-light" disabled={busy || !subject.trim() || !group?.student_count} type="submit"><Play size={16} /> Начать занятие</button>
          </form>
        </section>
        <section className="card guide">
          <div className="section-kicker"><ClipboardList size={18} /> Порядок действий</div>
          <h2>От QR-кода до Excel</h2>
          <ol className="guide-steps">
            <li><span className="mini-icon"><QrCode size={21} /></span><div><h3>Покажите QR-код</h3><p>После запуска занятия код появится на экране.</p></div></li>
            <li><span className="mini-icon"><Users size={21} /></span><div><h3>Проверьте список</h3><p>Новые отметки появятся автоматически. Статус можно исправить вручную.</p></div></li>
            <li><span className="mini-icon"><ArrowDownToLine size={21} /></span><div><h3>Получите отчёт</h3><p>По завершении скачивается Excel со всей группой.</p></div></li>
          </ol>
        </section>
      </div> : <>
        <div className="stats">
          <Stat icon={<Users size={20} />} label="Всего в группе" value={students.length} />
          <Stat icon={<Check size={20} />} label="Присутствуют" value={present} />
          <Stat icon={<X size={20} />} label={lesson.closed_at ? 'Отсутствуют' : 'Ещё не отметились'} value={lesson.closed_at ? absent : pending} />
        </div>
        <div className="dashboard">
          <section className="card dark qr-card">
            <div className="start-heading"><span className="dark-icon">{lesson.closed_at ? <ListChecks size={22} /> : <ScanLine size={22} />}</span>
              <span>{lesson.closed_at ? 'Отметка завершена' : qr ? 'Отметка открыта' : 'Время вышло'}</span></div>
            {qr && !connection ? <>
              <h2>QR для группы</h2><p>Покажите код студентам, чтобы они могли отметиться.</p>
              <div className="qr-frame"><QRCodeSVG value={qrUrl} size={220} marginSize={3} fgColor="#004743" title="QR-код для отметки" /></div>
              <div className="qr-caption"><Clock3 size={15} /> Приём до {formatDate(lesson.closes_at, true)} МСК</div>
              {auth.demo && <div className="qr-links"><button type="button" onClick={() => void copyLink()}>{copying ? 'Скопировано' : 'Копировать ссылку'}</button>
                <a href={qrUrl} target="_blank" rel="noreferrer">Открыть ссылку</a></div>}
            </> : <>
              <h2>{lesson.closed_at ? 'Отчёт готов' : connection ? 'QR временно недоступен' : 'Приём закрыт'}</h2>
              <p>{lesson.closed_at ? 'В Excel есть все студенты группы и их итоговые статусы.'
                : connection ? 'Подождите, пока восстановится связь с сервером.'
                : 'Можно проверить список и завершить отметку, чтобы получить Excel.'}</p>
            </>}
            {lesson.closed_at ? <button className="button button-light" disabled={busy} onClick={() => void perform(async () => {
              await downloadReport(lesson.id, auth); setNotice('Скачивание отчёта началось.');
            })}><ArrowDownToLine size={18} /> Скачать Excel</button>
              : confirm ? <div className="confirm"><p>У студентов без отметки будет статус «Отсутствует».</p>
                <button className="button button-light" disabled={busy} onClick={finish}>Завершить и скачать</button>
                <button className="cancel" disabled={busy} onClick={() => setConfirm(false)}>Отмена</button></div>
              : <button className="button button-light" disabled={busy} onClick={() => setConfirm(true)}><Check size={18} /> Завершить отметку</button>}
          </section>
          <section className="card roster">
            <div className="section-kicker"><Users size={18} /> Группа {lesson.group}</div>
            <h2>Список студентов</h2>
            <div className="roster-tools">
              <label className="search"><Search size={17} /><input type="search" aria-label="Поиск по ФИО" placeholder="Поиск по ФИО"
                value={query} onChange={(event) => setQuery(event.target.value)} /></label>
              <label className="select-wrap filter"><select aria-label="Фильтр по статусу" value={filter}
                onChange={(event) => setFilter(event.target.value as typeof filter)}>
                <option value="all">Все статусы</option><option value="present">Присутствуют</option>
                {!lesson.closed_at && <option value="pending">Не отметились</option>}<option value="absent">Отсутствуют</option>
              </select><ChevronDown size={14} /></label>
            </div>
            <div className="rows">
              {rows.length === 0 && <p className="muted empty-row">По этому фильтру никого нет.</p>}
              {rows.map((student) => <div className="student-row" key={student.id}>
                <span className="avatar" aria-hidden="true">{student.name.split(/\s+/).slice(0, 2).map((part) => part[0]).join('')}</span>
                <div className="student-name"><strong>{student.name}</strong><small>{student.source === 'manual' ? 'Изменено вручную' : student.marked_at ? `${formatDate(student.marked_at, true)} · QR` : '—'}</small></div>
                <label className={`select-wrap pill ${student.status ?? 'pending'}`}><select value={student.status ?? 'pending'} disabled={busy}
                  aria-label={`Статус: ${student.name}`} onChange={(event) => correct(student.id, event.target.value as Status)}>
                  {!student.status && <option value="pending" disabled>{statusLabel.pending}</option>}
                  <option value="present">{statusLabel.present}</option><option value="absent">{statusLabel.absent}</option>
                </select><ChevronDown size={13} /></label>
              </div>)}
            </div>
          </section>
        </div>
      </>}
  </main>;
}

function Stat({ icon, label, value }: { icon: React.ReactNode; label: string; value: number }) {
  return <div className="card stat"><span className="mini-icon">{icon}</span><div><span>{label}</span><strong>{value}</strong></div></div>;
}
