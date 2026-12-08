import { useEffect, useState, type FormEvent } from 'react';
import { Archive, ArrowRight, ChevronDown, ClipboardList, Crown, Pencil, Plus, RotateCcw, Search, Trash2, Users } from 'lucide-react';
import { api, message, type Auth, type Group, type GroupDetail, type Member } from './api';

type Panel = 'create' | 'details' | 'student' | 'bulk' | null;

export function Groups({ auth, groups, refresh, defaultGroup }: {
  auth: Auth; groups: Group[]; refresh: () => Promise<void>; defaultGroup: string;
}) {
  const [selected, select] = useState(defaultGroup);
  const [detail, setDetail] = useState<GroupDetail | null>(null);
  const [panel, setPanel] = useState<Panel>(null);
  const [revision, setRevision] = useState(0);
  const [archive, setArchive] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<Member | null>(null);
  const [member, setMember] = useState<Member | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [code, setCode] = useState('');
  const [title, setTitle] = useState('');
  const [name, setName] = useState('');
  const [vkId, setVkId] = useState('');
  const [names, setNames] = useState('');
  const [search, setSearch] = useState('');
  const selectedCode = groups.some((group) => group.code === selected) ? selected : groups[0]?.code;
  const current = detail?.code === selectedCode ? detail : null;

  useEffect(() => {
    if (!selectedCode) return;
    const controller = new AbortController();
    api<GroupDetail>(`/groups/${selectedCode}`, auth, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setDetail(data); })
      .catch((cause) => { if (!controller.signal.aborted) setError(message(cause)); });
    return () => controller.abort();
  }, [auth, selectedCode, revision]);

  function openPanel(next: Panel, student: Member | null = null) {
    setPanel(next); setMember(student); setArchive(false); setPendingDelete(null);
    setCode(''); setTitle(next === 'details' ? current?.title ?? '' : '');
    setName(student?.name ?? ''); setVkId(student?.vk_id ?? ''); setNames('');
    setError(''); setNotice('');
  }

  async function change(action: () => Promise<string>) {
    setBusy(true); setError(''); setNotice('');
    try {
      const feedback = await action();
      setPanel(null); setArchive(false); setPendingDelete(null);
      setRevision((n) => n + 1);
      setNotice(feedback);
      await refresh();
    } catch (cause) { setError(message(cause)); } finally { setBusy(false); }
  }

  function saveGroup(event: FormEvent) {
    event.preventDefault();
    void change(async () => {
      if (panel === 'create') {
        const group = await api<Group>('/groups', auth, { method: 'POST', body: JSON.stringify({ code, title }) });
        select(group.code); setSearch('');
        return `Группа ${group.code} создана. Теперь можно добавить студентов.`;
      }
      await api(`/groups/${selectedCode}`, auth, {
        method: 'PATCH', body: JSON.stringify({ title, archived: current?.archived ?? false }),
      });
      return 'Название группы сохранено.';
    });
  }

  function saveStudent(event: FormEvent) {
    event.preventDefault();
    void change(async () => {
      const base = `/groups/${selectedCode}/students`;
      await api(member ? `${base}/${member.id}` : base, auth, {
        method: member ? 'PATCH' : 'POST', body: JSON.stringify({ name, vk_id: vkId.trim() || null }),
      });
      return member ? 'Данные студента сохранены.' : 'Студент добавлен.';
    });
  }

  function addList(event: FormEvent) {
    event.preventDefault();
    const lines = names.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
    if (!lines.length || lines.length > 250 || lines.some((line) => line.length > 160)) {
      setError('Вставьте от 1 до 250 ФИО, по одному в строке (до 160 символов).');
      return;
    }
    void change(async () => {
      const result = await api<{ added: number; skipped: number }>(`/groups/${selectedCode}/students/bulk`, auth, {
        method: 'POST', body: JSON.stringify({ names: lines }),
      });
      return `Добавлено: ${result.added}. Повторов пропущено: ${result.skipped}.`;
    });
  }

  function archiveGroup() {
    if (!current) return;
    void change(async () => {
      await api(`/groups/${current.code}`, auth, {
        method: 'PATCH', body: JSON.stringify({ title: current.title, archived: !current.archived }),
      });
      return current.archived ? 'Группа восстановлена.' : 'Группа в архиве. Старые занятия остались в истории.';
    });
  }

  return <>
    {error && <p role="alert" className="alert error">{error}</p>}
    {notice && <p role="status" className="alert success">{notice}</p>}
    <div className="group-layout">
      <aside className="card group-nav">
        <div className="group-toolbar"><h2>Все группы</h2>
          <button className="button button-primary" type="button" disabled={busy} onClick={() => openPanel('create')}>
            <Plus size={17} /> Новая группа
          </button>
        </div>
        {groups.length === 0 && <p className="muted">Групп пока нет.</p>}
        <div className="group-list" aria-label="Список групп">
          {groups.map((item) => <button type="button" key={item.code} disabled={busy}
            className={`group-item ${item.code === selectedCode ? 'selected' : ''}`}
            aria-current={item.code === selectedCode ? 'true' : undefined} onClick={() => {
              select(item.code); setSearch(''); openPanel(null);
            }}>
            <span className="mini-icon"><Users size={19} /></span>
            <span className="group-item-name"><strong>Группа {item.code}</strong>
              <small>{item.archived ? 'В архиве' : `В списке: ${item.student_count}`}</small></span>
            <ArrowRight size={16} />
          </button>)}
        </div>
      </aside>
      <div className="group-content">
        {panel === 'create' ? <section className="card group-card">
          <h2>Новая группа</h2>
          <p className="muted">Создайте группу, затем добавьте студентов и выберите старосту.</p>
          <form className="edit-form" onSubmit={saveGroup}>
            <label>Номер группы<input required maxLength={16} pattern="[A-Za-z0-9\x2d]+" placeholder="Например, 4416"
              value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} /></label>
            <label>Название (необязательно)<input maxLength={80} value={title} onChange={(e) => setTitle(e.target.value)} /></label>
            <FormActions busy={busy} cancel={() => openPanel(null)} submit="Создать группу" />
          </form>
        </section> : !current ? <div className="card loading" role="status">{selectedCode ? 'Загружаем группу…' : 'Создайте первую группу.'}</div>
          : <section className="card group-card">
            <div className="group-toolbar">
              <div><div className="section-kicker"><Users size={17} /> {current.archived ? 'Архив' : 'Состав группы'}</div>
                <h2>Группа {current.code}</h2>{current.title && <p className="muted">{current.title}</p>}</div>
              <button className="button button-outline" type="button" disabled={busy} onClick={() => openPanel('details')}>
                <Pencil size={16} /> Настройки
              </button>
            </div>
            <div className="leader-row">
              <span className="mini-icon"><Crown size={19} /></span>
              <div><strong>Староста</strong><small>{current.leader_name ?? 'Не назначен'}</small></div>
              {!current.archived && <label className="select-wrap filter"><select aria-label="Назначить старосту"
                disabled={busy || current.students.length === 0} value={current.leader_id ?? ''}
                onChange={(e) => {
                  const id = e.target.value;
                  void change(async () => {
                    await api(`/groups/${current.code}/leader`, auth, {
                      method: 'PUT', body: JSON.stringify({ student_id: id ? Number(id) : null }),
                    });
                    return id ? 'Староста назначен.' : 'Назначение старосты снято.';
                  });
                }}>
                <option value="">Без старосты</option>
                {current.students.map((student) => <option key={student.id} value={student.id}>{student.name}</option>)}
              </select><ChevronDown size={14} /></label>}
            </div>
            {panel === 'details' && <form className="edit-form inline-form" onSubmit={saveGroup}>
              <h3>Настройки группы</h3>
              <label>Название группы<input maxLength={80} value={title} onChange={(e) => setTitle(e.target.value)} /></label>
              <FormActions busy={busy} cancel={() => openPanel(null)} />
              {!archive && <button type="button" className="button button-outline" disabled={busy} onClick={() => {
                if (current.archived) archiveGroup(); else setArchive(true);
              }}>{current.archived ? <RotateCcw size={16} /> : <Archive size={16} />}
                {current.archived ? 'Восстановить группу' : 'В архив'}</button>}
              {archive && <div className="confirm-inline"><p>Новые занятия станут недоступны, старые отчёты сохранятся.</p>
                <button className="button button-outline" type="button" disabled={busy} onClick={archiveGroup}>Архивировать группу</button>
                <button className="button button-outline" type="button" onClick={() => setArchive(false)}>Отмена</button></div>}
            </form>}
            <div className="group-toolbar members-toolbar">
              <h3>Студенты <span className="pill pending">{current.students.length}</span></h3>
              {!current.archived && <div className="group-actions">
                <button type="button" className="button button-outline" disabled={busy} onClick={() => openPanel('bulk')}><ClipboardList size={16} /> Вставить список</button>
                <button type="button" className="button button-primary" disabled={busy} onClick={() => openPanel('student')}><Plus size={16} /> Добавить студента</button>
              </div>}
            </div>
            {panel === 'student' && <form className="edit-form inline-form" onSubmit={saveStudent}>
              <h3>{member ? 'Редактирование студента' : 'Новый студент'}</h3>
              <label>ФИО<input required maxLength={160} value={name} onChange={(e) => setName(e.target.value)} /></label>
              <label>VK или короткая ссылка (необязательно)<input maxLength={256}
                placeholder="Например, 123456789 или gottamtears13" value={vkId}
                onChange={(e) => setVkId(e.target.value)} /></label>
              <p className="muted form-hint">Можно вставить число, короткое имя или ссылку vk.com — подойдёт и vk.me. Без привязки студента можно отметить вручную; для QR-отметки во ВКонтакте нужен его VK.</p>
              <FormActions busy={busy} cancel={() => openPanel(null)} submit={member ? 'Сохранить' : 'Добавить в группу'} />
            </form>}
            {panel === 'bulk' && <form className="edit-form inline-form" onSubmit={addList}>
              <h3>Добавление списка</h3>
              <label>ФИО, по одному в строке<textarea rows={5} required value={names} onChange={(e) => setNames(e.target.value)}
                placeholder={'Иванов Иван Иванович\nПетрова Анна Сергеевна'} /></label>
              <p className="muted form-hint">Повторы пропускаются. VK ID можно добавить позже в карточке студента.</p>
              <FormActions busy={busy} cancel={() => openPanel(null)} submit="Добавить список" />
            </form>}
            {pendingDelete && <div className="confirm-inline inline-form"><p>Убрать из группы: <strong>{pendingDelete.name}</strong>? Старые отметки сохранятся.</p>
              <button className="button button-outline" type="button" disabled={busy} onClick={() => void change(async () => {
                await api(`/groups/${current.code}/students/${pendingDelete.id}`, auth, { method: 'DELETE' });
                return 'Студент удалён из состава группы.';
              })}>Убрать из группы</button>
              <button className="button button-outline" type="button" onClick={() => setPendingDelete(null)}>Отмена</button>
            </div>}
            {current.students.length > 0 ? <>
              <label className="search group-search"><Search size={17} /><input type="search" aria-label="Поиск студента по ФИО"
                placeholder="Поиск по ФИО" value={search} onChange={(e) => setSearch(e.target.value)} /></label>
              {current.students.filter((student) => student.name.toLocaleLowerCase('ru').includes(search.trim().toLocaleLowerCase('ru')))
                .map((student) => <div className="student-row" key={student.id}>
                  <div className="student-name"><strong>{student.name} {student.is_leader ? <span className="pill present">Староста</span> : null}</strong>
                    <small>{student.vk_id ? (/^\d+$/.test(student.vk_id) ? `VK ID: ${student.vk_id}` : `VK: ${student.vk_id} · ждёт первого входа`) : 'ВК не привязан'}</small></div>
                  {!current.archived && <div className="group-actions">
                    <button className="icon-button" type="button" title="Редактировать" disabled={busy}
                      aria-label={`Редактировать: ${student.name}`} onClick={() => openPanel('student', student)}><Pencil size={16} /></button>
                    <button className="icon-button" type="button" title="Убрать из группы" disabled={busy}
                      aria-label={`Убрать из группы: ${student.name}`} onClick={() => { openPanel(null); setPendingDelete(student); }}><Trash2 size={16} /></button>
                  </div>}
                </div>)}
              {!current.students.some((student) => student.name.toLocaleLowerCase('ru').includes(search.trim().toLocaleLowerCase('ru'))) &&
                <p className="muted empty-row">Никого не найдено.</p>}
            </> : <p className="muted empty-row">В этой группе пока нет студентов.</p>}
          </section>}
      </div>
    </div>
  </>;
}

function FormActions({ busy, cancel, submit = 'Сохранить' }: { busy: boolean; cancel: () => void; submit?: string }) {
  return <div className="group-actions">
    <button type="submit" className="button button-primary" disabled={busy}>{submit}</button>
    <button type="button" className="button button-outline" disabled={busy} onClick={cancel}>Отмена</button>
  </div>;
}
