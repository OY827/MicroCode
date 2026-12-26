import { useCallback, useEffect, useRef, useState } from 'react'
import './App.css'

const api = {
  async sessions() {
    const r = await fetch('/api/sessions')
    return r.json()
  },
  async createSession() {
    const r = await fetch('/api/sessions', { method: 'POST' })
    return r.json()
  },
  async getSession(id) {
    const r = await fetch(`/api/sessions/${id}`)
    return r.json()
  },
  async deleteSession(id) {
    return fetch(`/api/sessions/${id}`, { method: 'DELETE' })
  },
  async postTurn(sessionId, text) {
    const r = await fetch(`/api/sessions/${sessionId}/turns`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    })
    return r
  },
  async commands() {
    const r = await fetch('/api/commands')
    return r.json()
  },
  async postDecision(sessionId, turnId, payload) {
    const r = await fetch(`/api/sessions/${sessionId}/turns/${turnId}/decision`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    return r
  },
  async cancelTurn(sessionId, turnId) {
    const r = await fetch(`/api/sessions/${sessionId}/turns/${turnId}/cancel`, { method: 'POST' })
    return r
  },
  async backgroundTurn(sessionId, turnId) {
    const r = await fetch(`/api/sessions/${sessionId}/turns/${turnId}/background`, { method: 'POST' })
    return r
  },
  async changes(sessionId) {
    const r = await fetch(`/api/sessions/${sessionId}/changes`)
    return r.json()
  },
  async readFile(sessionId, path) {
    const r = await fetch(`/api/sessions/${sessionId}/file?path=${encodeURIComponent(path)}`)
    return r
  },
  async saveFile(sessionId, path, content) {
    const r = await fetch(`/api/sessions/${sessionId}/file`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path, content }),
    })
    return r
  },
  async tree(path) {
    const r = await fetch(`/api/tree?path=${encodeURIComponent(path || '.')}`)
    const body = await r.json().catch(() => ({}))
    if (!r.ok) return { ok: false, error: body.error || `tree failed: ${r.status}`, entries: [] }
    return { ok: true, entries: body.entries || [], error: '' }
  },
  async readWorkspaceFile(path) {
    return fetch(`/api/file?path=${encodeURIComponent(path)}`)
  },
  async saveWorkspaceFile(path, content) {
    return fetch('/api/file', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path, content }),
    })
  },
  async postPlan(sessionId, action) {
    const r = await fetch(`/api/sessions/${sessionId}/plan`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    })
    return r
  },
}

const EXPLORE_TOOLS = new Set([
  'list_files', 'file_tree', 'grep_files', 'read_file', 'find_symbols', 'find_references',
  'code_review', 'web_search', 'web_fetch', 'explore', 'task',
])
const EDIT_TOOLS = new Set([
  'write_file', 'edit_file', 'patch_file', 'batch_copy', 'batch_move', 'batch_delete',
])
const RUN_TOOLS = new Set(['run_command', 'git', 'test_runner', 'await_job'])

function phaseOf(name) {
  if (EXPLORE_TOOLS.has(name)) return 'Explored'
  if (EDIT_TOOLS.has(name)) return 'Edited'
  if (RUN_TOOLS.has(name)) return 'Ran'
  if (name === 'ask_user') return 'Asked'
  return 'Used'
}

function phaseLabel(phase, pending) {
  if (!pending) return phase
  if (phase === 'Explored') return 'Exploring'
  if (phase === 'Edited') return 'Editing'
  if (phase === 'Ran') return 'Running'
  if (phase === 'Asked') return 'Asking'
  return 'Using'
}

function roleLabel(role) {
  if (role === 'user') return 'You'
  if (role === 'assistant') return 'MicroCode'
  return role
}

function MessageBody({ msg }) {
  return (
    <div className={`msg ${msg.role}`}>
      <span className="msg-role">{roleLabel(msg.role)}</span>
      <pre>{msg.content}</pre>
    </div>
  )
}

function ActivityBlock({ phase, steps }) {
  const pending = steps.some((step) => step.pending)
  const [open, setOpen] = useState(pending)
  useEffect(() => {
    if (pending) setOpen(true)
  }, [pending])
  const names = steps.map((step) => step.name).filter(Boolean)
  const summary = names.length ? names.join(', ') : phase
  return (
    <div className={`activity ${pending ? 'pending' : ''} ${steps.some((step) => step.error) ? 'error' : ''}`}>
      <button type="button" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
        <span className="chevron">{open ? '▾' : '▸'}</span>
        <span className="phase">{phaseLabel(phase, pending)}</span>
        <span className="summary">{summary}</span>
      </button>
      {open && (
        <div className="activity-body">
          {steps.map((step, index) => (
            <div key={index} className={step.error ? 'error' : ''}>
              <div className="step-name">{step.name}</div>
              {step.input != null && <pre>{JSON.stringify(step.input, null, 2)}</pre>}
              {step.output ? <pre>{step.output}</pre> : null}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function pushActivity(blocks, step) {
  const phase = phaseOf(step.name)
  const last = blocks[blocks.length - 1]
  if (last?.type === 'activity' && last.phase === phase) last.steps.push(step)
  else blocks.push({ type: 'activity', phase, steps: [step] })
}

function blocksFromMessages(messages) {
  const blocks = []
  for (const msg of messages) {
    if (msg.role === 'system') continue
    if (msg.role === 'assistant_tool_call') {
      pushActivity(blocks, { name: msg.toolName, input: msg.input, output: '', error: false, pending: false })
      continue
    }
    if (msg.role === 'tool_result') {
      const last = blocks[blocks.length - 1]
      const step = last?.type === 'activity' ? last.steps[last.steps.length - 1] : null
      if (step && !step.output) {
        step.output = msg.content || ''
        step.error = Boolean(msg.isError)
      } else {
        pushActivity(blocks, {
          name: msg.toolName || 'tool',
          input: null,
          output: msg.content || '',
          error: Boolean(msg.isError),
          pending: false,
        })
      }
      continue
    }
    blocks.push({ type: 'chat', msg })
  }
  return blocks
}

function blocksFromEvents(events) {
  const blocks = []
  for (const ev of events) {
    if (ev.event === 'tool_start') {
      pushActivity(blocks, {
        name: ev.data.name,
        input: ev.data.input,
        output: '',
        error: false,
        pending: true,
      })
    } else if (ev.event === 'tool_output') {
      const last = blocks[blocks.length - 1]
      const step = last?.type === 'activity'
        ? [...last.steps].reverse().find((item) => item.pending) || last.steps[last.steps.length - 1]
        : null
      if (step) {
        step.output = `${step.output || ''}${ev.data.text || ''}`
      } else {
        pushActivity(blocks, {
          name: ev.data.name || 'tool',
          input: null,
          output: ev.data.text || '',
          error: false,
          pending: true,
        })
      }
    } else if (ev.event === 'tool_result') {
      const last = blocks[blocks.length - 1]
      const step = last?.type === 'activity'
        ? [...last.steps].reverse().find((item) => item.pending) || last.steps[last.steps.length - 1]
        : null
      if (step) {
        step.output = ev.data.output || ''
        step.error = Boolean(ev.data.is_error)
        step.pending = false
      } else {
        pushActivity(blocks, {
          name: ev.data.name,
          input: null,
          output: ev.data.output || '',
          error: Boolean(ev.data.is_error),
          pending: false,
        })
      }
    } else if (ev.event === 'token') {
      const last = blocks[blocks.length - 1]
      if (last?.type === 'token') last.text += ev.data.text || ''
      else blocks.push({ type: 'token', text: ev.data.text || '' })
    } else if (ev.event === 'thinking') {
      blocks.push({ type: 'thinking', text: ev.data.text || '' })
    } else if (ev.event === 'user_message' || ev.event === 'final' || ev.event === 'done') {
      continue
    } else {
      blocks.push({ type: 'event', ev })
    }
  }
  return blocks
}

function TreeList({ entries, depth, expanded, dirEntries, activePath, onToggle, onOpen }) {
  return (
    <ul className="tree-list">
      {entries.map((entry) => (
        <li key={entry.path}>
          {entry.type === 'dir' ? (
            <>
              <button
                type="button"
                className="tree-dir"
                style={{ paddingLeft: 8 + depth * 14 }}
                onClick={() => onToggle(entry.path)}
              >
                <span className="chevron">{expanded.includes(entry.path) ? '▾' : '▸'}</span>
                {entry.name}
              </button>
              {expanded.includes(entry.path) && (
                <TreeList
                  entries={dirEntries[entry.path] || []}
                  depth={depth + 1}
                  expanded={expanded}
                  dirEntries={dirEntries}
                  activePath={activePath}
                  onToggle={onToggle}
                  onOpen={onOpen}
                />
              )}
            </>
          ) : (
            <button
              type="button"
              className={entry.path === activePath ? 'tree-file active' : 'tree-file'}
              style={{ paddingLeft: 22 + depth * 14 }}
              onClick={() => onOpen(entry.path)}
            >
              {entry.name}
            </button>
          )}
        </li>
      ))}
    </ul>
  )
}

function EventLine({ ev }) {
  const { event, data } = ev
  if (event === 'approval_required')
    return <div className="ev approval">approval: {data.summary || data.path}</div>
  if (event === 'ask_required') return <div className="ev ask">question: {data.question}</div>
  if (event === 'cancelled') return <div className="ev cancelled">cancelled</div>
  if (event === 'error') return <div className="ev error">{data.error}</div>
  if (event === 'thinking') return <div className="ev thinking">{data.text}</div>
  return null
}

export default function App() {
  const [sessions, setSessions] = useState([])
  const [sessionId, setSessionId] = useState(null)
  const [messages, setMessages] = useState([])
  const [events, setEvents] = useState([])
  const [input, setInput] = useState('')
  const [running, setRunning] = useState(false)
  const [pending, setPending] = useState(null)
  const [turnId, setTurnId] = useState(null)
  const [editing, setEditing] = useState(null)
  const [commands, setCommands] = useState([])
  const [compIndex, setCompIndex] = useState(0)
  const [changes, setChanges] = useState([])
  const [diffOpen, setDiffOpen] = useState(false)
  const [editor, setEditor] = useState(null)
  const [notice, setNotice] = useState('')
  const [tree, setTree] = useState([])
  const [dirEntries, setDirEntries] = useState({})
  const [expanded, setExpanded] = useState([])
  const [treeError, setTreeError] = useState('')
  const [planOnly, setPlanOnly] = useState(false)
  const [planDecision, setPlanDecision] = useState('')
  const [plan, setPlan] = useState({ summary: '', items: [] })
  const editorRef = useRef(null)
  const editorStateRef = useRef(null)
  const expandedRef = useRef(new Set())
  const bottomRef = useRef(null)
  const esRef = useRef(null)
  const openSessionRef = useRef(async () => {})
  editorStateRef.current = editor

  const loadSessions = useCallback(async () => {
    const data = await api.sessions()
    setSessions(data.sessions || [])
  }, [])

  const loadChanges = useCallback(async (id) => {
    const data = await api.changes(id)
    setChanges(data.files || [])
  }, [])

  const refreshTree = useCallback(async () => {
    const listed = await api.tree('.')
    if (!listed.ok) {
      setTreeError(listed.error)
      return
    }
    setTreeError('')
    setTree(listed.entries)
    const next = {}
    for (const path of expandedRef.current) {
      const child = await api.tree(path)
      if (child.ok) next[path] = child.entries
      else expandedRef.current.delete(path)
    }
    setDirEntries(next)
    setExpanded(Array.from(expandedRef.current))
  }, [])

  const reloadCleanEditor = useCallback((path) => {
    api.readWorkspaceFile(path).then(async (res) => {
      if (!res.ok) return
      const body = await res.json().catch(() => ({}))
      const text = body.content || ''
      setEditor((current) => {
        if (!current || current.path !== path || current.content !== current.saved) return current
        return { path, content: text, saved: text }
      })
    })
  }, [])

  const applyPlanState = useCallback((data) => {
    setPlanOnly(Boolean(data?.plan_only))
    setPlanDecision(data?.plan_decision || '')
    setPlan(data?.plan && typeof data.plan === 'object' ? data.plan : { summary: '', items: [] })
  }, [])

  const loadSession = useCallback(async (id) => {
    const data = await api.getSession(id)
    setMessages(data.messages || [])
    applyPlanState(data)
    setEvents([])
    setPending(null)
    setEditing(null)
    setRunning(false)
    setTurnId(null)
    loadChanges(id)
  }, [applyPlanState, loadChanges])

  const closeEvents = useCallback(() => {
    if (esRef.current) {
      esRef.current.close()
      esRef.current = null
    }
  }, [])

  useEffect(() => {
    loadSessions()
    refreshTree()
    api.commands().then((data) => setCommands(data.commands || [])).catch(() => {})
  }, [loadSessions, refreshTree])

  useEffect(() => {
    if (!input.startsWith('/') || input.includes(' ')) return
    api.commands().then((data) => setCommands(data.commands || [])).catch(() => {})
  }, [input])

  useEffect(() => {
    if (bottomRef.current) bottomRef.current.scrollIntoView({ behavior: 'smooth' })
  }, [messages, events])

  useEffect(() => {
    return () => {
      if (esRef.current) esRef.current.close()
    }
  }, [])

  const subscribe = useCallback(
    (sid, tid) => {
      closeEvents()
      const es = new EventSource(`/api/sessions/${sid}/turns/${tid}/events`)
      esRef.current = es
      const handle = (name) => (e) => {
        const data = JSON.parse(e.data)
        setEvents((prev) => [...prev, { event: name, data }])
        if (name === 'approval_required') {
          setEditing(null)
          setPending({ kind: 'approve', summary: data.summary, path: data.path, proposed: data.proposed })
        } else if (name === 'ask_required') {
          setPending({ kind: 'ask', question: data.question })
        } else if (name === 'done') {
          setRunning(false)
          setTurnId(null)
          setPending(null)
          setEditing(null)
          loadChanges(sid)
          refreshTree()
          const open = editorStateRef.current
          if (open && open.content === open.saved) reloadCleanEditor(open.path)
          const nextId = data.session_id && data.session_id !== sid ? data.session_id : sid
          if (nextId !== sid) {
            openSessionRef.current(nextId)
            loadSessions()
          } else if (data.reload === false) {
            // Pure slash output lives only in the event log.
          } else if (data.keep_events) {
            // /compact and friends mutate history AND emit a summary token
            // that is not stored; refresh messages without wiping the log.
            api.getSession(sid).then((sess) => {
              setMessages(sess.messages || [])
              applyPlanState(sess)
            })
            loadSessions()
          } else {
            // Model turns: persisted messages replace the live event lines.
            loadSession(sid)
            loadSessions()
          }
        } else if (name === 'error') {
          setRunning(false)
        }
      }
      for (const n of ['token', 'tool_start', 'tool_output', 'tool_result', 'approval_required', 'ask_required', 'done', 'cancelled', 'error', 'user_message', 'thinking', 'final']) {
        es.addEventListener(n, handle(n))
      }
      es.onerror = () => {
        es.close()
        if (esRef.current === es) esRef.current = null
        setRunning(false)
      }
    },
    [applyPlanState, closeEvents, loadChanges, loadSession, loadSessions, refreshTree, reloadCleanEditor]
  )

  // Open a session and re-attach to a turn that is still waiting or running,
  // so a page reload in the middle of an approval brings the card back.
  const openSession = useCallback(
    async (id) => {
      closeEvents()
      setSessionId(id)
      const data = await api.getSession(id)
      setMessages(data.messages || [])
      applyPlanState(data)
      setEvents([])
      setPending(null)
      setEditing(null)
      const active = data.active_turn || null
      setTurnId(active ? active.id : null)
      setDiffOpen(false)
      setRunning(Boolean(active))
      loadChanges(id)
      if (active) subscribe(id, active.id)
    },
    [applyPlanState, closeEvents, loadChanges, subscribe]
  )
  openSessionRef.current = openSession

  const openFile = async (path) => {
    const current = editorStateRef.current
    if (current && current.path === path && current.content !== current.saved) return
    if (current && current.path !== path && current.content !== current.saved) {
      if (!window.confirm(`Discard unsaved changes to ${current.path}?`)) return
    }
    const res = await api.readWorkspaceFile(path)
    const body = await res.json().catch(() => ({}))
    if (!res.ok) {
      setEvents((items) => [...items, { event: 'error', data: { error: body.error || `read failed: ${res.status}` } }])
      return
    }
    const text = body.content || ''
    setEditor({ path, content: text, saved: text })
    requestAnimationFrame(() => editorRef.current?.focus())
  }

  const saveEditor = async () => {
    if (!editor) return
    const res = await api.saveWorkspaceFile(editor.path, editor.content)
    const body = await res.json().catch(() => ({}))
    if (!res.ok) {
      setEvents((items) => [...items, { event: 'error', data: { error: body.error || `save failed: ${res.status}` } }])
      return
    }
    setEditor((current) => (current ? { ...current, saved: current.content } : current))
    if (sessionId) loadChanges(sessionId)
    refreshTree()
  }

  const toggleDir = async (path) => {
    const next = new Set(expandedRef.current)
    if (next.has(path)) {
      next.delete(path)
      expandedRef.current = next
      setExpanded(Array.from(next))
      return
    }
    const listed = await api.tree(path)
    if (!listed.ok) {
      setTreeError(listed.error)
      return
    }
    setTreeError('')
    setDirEntries((prev) => ({ ...prev, [path]: listed.entries }))
    next.add(path)
    expandedRef.current = next
    setExpanded(Array.from(next))
  }

  const send = async () => {
    const text = input.trim()
    if (!text || !sessionId || running) return
    // On the web these mean "close the session view", never kill the server.
    if (text.toLowerCase() === '/exit' || text.toLowerCase() === '/quit') {
      setInput('')
      closeEvents()
      setSessionId(null)
      setMessages([])
      setEvents([])
      setPending(null)
      setEditing(null)
      setRunning(false)
      setTurnId(null)
      return
    }
    setInput('')
    setPending(null)
    const optimistic = { role: 'user', content: text }
    setMessages((m) => [...m, optimistic])
    setRunning(true)
    // A rejected or lost POST means the server never persisted this turn:
    // roll the optimistic line back and restore the draft so a refresh
    // does not diverge from what was shown.
    const rollback = (error) => {
      setMessages((m) => m.filter((msg) => msg !== optimistic))
      setInput(text)
      setEvents((e) => [...e, { event: 'error', data: { error } }])
      setRunning(false)
    }
    try {
      const res = await api.postTurn(sessionId, text)
      const body = await res.json()
      if (res.status !== 202) {
        rollback(body.error || `status ${res.status}`)
        return
      }
      setTurnId(body.turn_id)
      subscribe(sessionId, body.turn_id)
    } catch (err) {
      rollback(String(err))
    }
  }

  const decide = async (payload) => {
    if (!sessionId || !turnId) return
    try {
      const res = await api.postDecision(sessionId, turnId, payload)
      if (!res.ok) {
        const body = await res.json().catch(() => ({}))
        setEvents((e) => [...e, { event: 'error', data: { error: body.error || `decision failed: ${res.status}` } }])
        return
      }
      setPending(null)
      setEditing(null)
    } catch (err) {
      setEvents((e) => [...e, { event: 'error', data: { error: String(err) } }])
    }
  }

  const background = async () => {
    if (!sessionId || !turnId) return
    try {
      const res = await api.backgroundTurn(sessionId, turnId)
      if (!res.ok) {
        const body = await res.json().catch(() => ({}))
        setEvents((e) => [...e, { event: 'error', data: { error: body.error || `background failed: ${res.status}` } }])
      }
    } catch (err) {
      setEvents((e) => [...e, { event: 'error', data: { error: String(err) } }])
    }
  }

  const cancel = async () => {
    if (!sessionId || !turnId) return
    try {
      const res = await api.cancelTurn(sessionId, turnId)
      if (!res.ok) {
        const body = await res.json().catch(() => ({}))
        setEvents((e) => [...e, { event: 'error', data: { error: body.error || `cancel failed: ${res.status}` } }])
        return
      }
      setPending(null)
      setEditing(null)
    } catch (err) {
      setEvents((e) => [...e, { event: 'error', data: { error: String(err) } }])
    }
  }

  const newSession = async () => {
    closeEvents()
    const data = await api.createSession()
    await loadSessions()
    setSessionId(data.id)
    setMessages([])
    applyPlanState(data)
    setEvents([])
    setPending(null)
    setEditing(null)
    setChanges([])
    setDiffOpen(false)
    setRunning(false)
  }

  const setPlanAction = async (action) => {
    if (!sessionId || running) return
    const res = await api.postPlan(sessionId, action)
    const body = await res.json().catch(() => ({}))
    if (!res.ok) {
      setNotice(body.error || `plan failed: ${res.status}`)
      return
    }
    setNotice('')
    applyPlanState(body)
  }

  const pickSession = (id) => {
    if (id === sessionId) return
    openSession(id)
  }

  const removeSession = async (id) => {
    if (!window.confirm(`Delete session ${id}?`)) return
    const res = await api.deleteSession(id)
    const body = await res.json().catch(() => ({}))
    if (!res.ok) {
      setNotice(body.error || `delete failed: ${res.status}`)
      return
    }
    setNotice('')
    if (id === sessionId) {
      closeEvents()
      setSessionId(null)
      setMessages([])
      applyPlanState({})
      setEvents([])
      setPending(null)
      setEditing(null)
      setChanges([])
      setDiffOpen(false)
      setRunning(false)
      setTurnId(null)
    }
    await loadSessions()
  }

  // Slash-command completion, driven by the server's command table.
  const slashQuery = input.startsWith('/') && !input.includes(' ') ? input.toLowerCase() : null
  const completions = slashQuery
    ? commands
        .filter((c) => {
          const aliases = Array.isArray(c.aliases) ? c.aliases : []
          return c.name.startsWith(slashQuery) || aliases.some((alias) => String(alias).toLowerCase().startsWith(slashQuery))
        })
        .sort((a, b) => a.name.localeCompare(b.name))
        .slice(0, 8)
    : []
  const showCompletions = completions.length > 0 && !completions.some((c) => c.name === slashQuery)

  const complete = (command) => {
    setInput(command.usage && command.usage.endsWith(' ') ? `${command.name} ` : command.name)
    setCompIndex(0)
  }

  return (
    <div className="app">
      <aside className="tree-pane">
        <div className="pane-title">Files</div>
        {treeError && <p className="sidebar-notice">{treeError}</p>}
        <TreeList
          entries={tree}
          depth={0}
          expanded={expanded}
          dirEntries={dirEntries}
          activePath={editor?.path || ''}
          onToggle={toggleDir}
          onOpen={openFile}
        />
      </aside>
      <section className="editor-pane">
        {editor ? (
          <>
            <div className="file-editor-head">
              <span>{editor.path}{editor.content !== editor.saved ? ' · unsaved' : ''}</span>
              <span className="row">
                <button type="button" onClick={saveEditor} disabled={editor.content === editor.saved}>Save</button>
                <button type="button" className="danger" onClick={() => setEditor(null)}>Close</button>
              </span>
            </div>
            <textarea
              ref={editorRef}
              value={editor.content}
              onChange={(e) => setEditor((current) => (current ? { ...current, content: e.target.value } : current))}
              spellCheck={false}
            />
          </>
        ) : (
          <div className="editor-empty">Open a file</div>
        )}
      </section>
      <main className="chat-pane">
        <div className="session-bar">
          <button onClick={newSession}>+ New session</button>
          <ul>
            {sessions.map((s) => (
              <li key={s.id}>
                <button className={s.id === sessionId ? 'active' : ''} onClick={() => pickSession(s.id)}>
                  {s.id}
                </button>
                <button
                  type="button"
                  className="session-delete"
                  aria-label={`Delete session ${s.id}`}
                  title="Delete session"
                  onClick={() => removeSession(s.id)}
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
          {notice && <p className="sidebar-notice">{notice}</p>}
        </div>
        <div className="plan-bar">
          <span>Plan only: {planOnly ? 'on' : 'off'}</span>
          {planDecision ? <span>decision: {planDecision}</span> : null}
          <button type="button" onClick={() => setPlanAction('show')} disabled={!sessionId || running}>View</button>
          <button type="button" onClick={() => setPlanAction('on')} disabled={!sessionId || running || planOnly}>On</button>
          <button type="button" onClick={() => setPlanAction('off')} disabled={!sessionId || running || !planOnly}>Off</button>
          <button type="button" onClick={() => setPlanAction('approve')} disabled={!sessionId || running || !planOnly}>Approve</button>
          <button type="button" onClick={() => setPlanAction('reject')} disabled={!sessionId || running || !planOnly}>Reject</button>
        </div>
        {planOnly && Array.isArray(plan.items) && plan.items.length > 0 && (
          <ol className="plan-list">
            {plan.items.map((item, index) => (
              <li key={`${item.action}-${index}`}>
                {item.action}{item.target ? ` ${item.target}` : ''}{item.why ? ` — ${item.why}` : ''}
              </li>
            ))}
          </ol>
        )}
        {planOnly && plan.summary ? <pre className="plan-summary">{plan.summary}</pre> : null}
        <div className="transcript">
          {blocksFromMessages(messages).map((block, i) =>
            block.type === 'chat' ? (
              <MessageBody key={`m-${i}`} msg={block.msg} />
            ) : (
              <ActivityBlock key={`a-${i}`} phase={block.phase} steps={block.steps} />
            )
          )}
          {blocksFromEvents(events).map((block, i) => {
            if (block.type === 'token') return <div key={`t-${i}`} className="ev token">{block.text}</div>
            if (block.type === 'thinking') return <div key={`h-${i}`} className="ev thinking">{block.text}</div>
            if (block.type === 'activity') return <ActivityBlock key={`e-${i}`} phase={block.phase} steps={block.steps} />
            return <EventLine key={`v-${i}`} ev={block.ev} />
          })}
          <div ref={bottomRef} />
        </div>

        {changes.length > 0 && (
          <div className="diff-bar">
            <button type="button" className="diff-toggle" aria-expanded={diffOpen} onClick={() => setDiffOpen((open) => !open)}>
              <span>{diffOpen ? '▾' : '▸'}</span>
              <span>{changes.length === 1 ? '1 file changed' : `${changes.length} files changed`}</span>
            </button>
            {diffOpen && (
              <ul className="diff-list">
                {changes.map((file) => (
                  <li key={file.path}>
                    <button type="button" className="diff-path" onClick={() => openFile(file.path)}>
                      {file.path}
                    </button>
                    <span className="diff-add">+{file.added}</span>
                    <span className="diff-del">-{file.removed}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        {pending?.kind === 'approve' && (
          <div className="decision-panel">
            <div className="panel-title">Approve write?</div>
            {pending.summary && <pre>{pending.summary}</pre>}
            {editing === null && pending.proposed && <pre className="proposed">{pending.proposed}</pre>}
            {editing !== null && (
              <textarea
                className="edit-area"
                value={editing}
                onChange={(e) => setEditing(e.target.value)}
                autoFocus
              />
            )}
            <div className="row">
              {editing === null ? (
                <>
                  <button onClick={() => decide({ decision: 'yes' })}>Yes</button>
                  <button onClick={() => decide({ decision: 'session' })}>Session</button>
                  <button onClick={() => decide({ decision: 'always' })}>Always</button>
                  <button onClick={() => setEditing(pending.proposed ?? '')}>Edit</button>
                  <button className="danger" onClick={() => decide({ decision: 'no' })}>No</button>
                  <button className="danger" onClick={cancel}>Cancel</button>
                </>
              ) : (
                <>
                  <button onClick={() => decide({ decision: 'edit', content: editing })}>Write edited text</button>
                  <button className="danger" onClick={() => setEditing(null)}>Back</button>
                </>
              )}
            </div>
          </div>
        )}
        {pending?.kind === 'ask' && (
          <div className="decision-panel">
            <div className="panel-title">Answer</div>
            <p>{pending.question}</p>
            <input
              autoFocus
              onKeyDown={(e) => {
                if (e.key === 'Enter' && e.target.value.trim()) {
                  decide({ decision: 'answer', answer: e.target.value.trim() })
                  e.target.value = ''
                }
              }}
            />
            <div className="row">
              <button className="danger" onClick={cancel}>Cancel</button>
            </div>
          </div>
        )}

        {!pending && (
          <div className="composer-wrap">
            {showCompletions && (
              <ul className="completions">
                {completions.map((c, i) => (
                  <li key={c.name}>
                    <button
                      className={i === compIndex % completions.length ? 'active' : ''}
                      onClick={() => complete(c)}
                    >
                      <code>{c.name}</code>
                      <span>{c.hint}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <div className="composer">
              <input
                value={input}
                onChange={(e) => {
                  setInput(e.target.value)
                  setCompIndex(0)
                }}
                onKeyDown={(e) => {
                  if (showCompletions) {
                    if (e.key === 'ArrowDown') {
                      e.preventDefault()
                      setCompIndex((i) => (i + 1) % completions.length)
                      return
                    }
                    if (e.key === 'ArrowUp') {
                      e.preventDefault()
                      setCompIndex((i) => (i - 1 + completions.length) % completions.length)
                      return
                    }
                    if (e.key === 'Tab' || e.key === 'Enter') {
                      e.preventDefault()
                      complete(completions[compIndex % completions.length])
                      return
                    }
                  }
                  if (e.key === 'Enter') send()
                }}
                placeholder={sessionId ? 'Send a message...' : 'Pick or create a session'}
                disabled={!sessionId || running}
              />
              <button onClick={send} disabled={!sessionId || running || !input.trim()}>
                Send
              </button>
              {running && (
                <>
                  <button type="button" onClick={background} disabled={!sessionId || !turnId}>
                    Background
                  </button>
                  <button type="button" className="danger" onClick={cancel} disabled={!sessionId || !turnId}>
                    Cancel
                  </button>
                </>
              )}
            </div>
          </div>
        )}
      </main>
    </div>
  )
}
