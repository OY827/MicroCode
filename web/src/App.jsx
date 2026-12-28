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
  async agents(sessionId) {
    const r = await fetch(`/api/sessions/${sessionId}/agents`)
    if (!r.ok) return { subagents: [], team: null }
    return r.json()
  },
  async agentDetail(sessionId, taskId) {
    return fetch(`/api/sessions/${sessionId}/agents/${encodeURIComponent(taskId)}`)
  },
  async teammateTranscript(sessionId, agentId) {
    return fetch(`/api/sessions/${sessionId}/teams/${encodeURIComponent(agentId)}/transcript`)
  },
  async worktreeFiles(sessionId, agentId, path) {
    return fetch(`/api/sessions/${sessionId}/teams/${encodeURIComponent(agentId)}/worktree/files?path=${encodeURIComponent(path || '.')}`)
  },
  async worktreeFile(sessionId, agentId, path) {
    return fetch(`/api/sessions/${sessionId}/teams/${encodeURIComponent(agentId)}/worktree/file?path=${encodeURIComponent(path)}`)
  },
  async worktreeDiff(sessionId, agentId) {
    return fetch(`/api/sessions/${sessionId}/teams/${encodeURIComponent(agentId)}/worktree/diff`)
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
    if (!r.ok) return { ok: false, error: body.error || t('tree failed: {status}', { status: r.status }), entries: [] }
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
  async postMode(sessionId, mode) {
    const r = await fetch(`/api/sessions/${sessionId}/mode`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode }),
    })
    return r
  },
  async health() {
    const r = await fetch('/api/health')
    return r.json()
  },
}

const PANE_STORAGE_KEY = 'microcode.paneWidths'
const DEFAULT_NAV_WIDTH = 280
const DEFAULT_RESULT_WIDTH = 360
const MIN_NAV_WIDTH = 200
const MIN_RESULT_WIDTH = 240
const MIN_CHAT_WIDTH = 320
const NARROW_BREAKPOINT = 900
const APPROVAL_DELAY_MS = 200
const LANG_STORAGE_KEY = 'microcode.lang'

// Proper nouns and code identifiers stay in English on purpose:
// MicroCode, Bash, Agent, ToolSearch, TeamCreate, Lead, Worktree, Diff, MCP, Plan.
const ZH_TEXT = {
  Idle: '空闲',
  Working: '工作中',
  Waiting: '等待中',
  Stopped: '已停止',
  Failed: '失败',
  Done: '已完成',
  Running: '运行中',
  'Waiting for approval': '等待审批',
  'Waiting for answer': '等待回答',
  'Running tool': '运行工具中',
  Thinking: '思考中',
  Added: '新增',
  Modified: '修改',
  Deleted: '删除',
  'ask (prompt for writes and commands)': 'ask（写入和命令前询问）',
  'yes (auto-approve writes and commands this session)': 'yes（本会话自动批准写入和命令）',
  'read (block writes and commands)': 'read（禁止写入和命令）',
  'Permission mode: {mode}': '权限模式：{mode}',
  Ask: '询问',
  'Auto-approve': '自动批准',
  'Read-only': '只读',
  You: '你',
  'Team notification': '团队通知',
  'Task notification': '后台任务通知',
  System: '系统',
  idle: '空闲',
  message: '消息',
  'tool call · {name}': '工具调用 · {name}',
  'tool result · {name}': '工具结果 · {name}',
  system: '系统',
  'Waiting for output...': '等待输出...',
  'No output': '无输出',
  '{status}: approval · {summary}': '{status}：审批 · {summary}',
  '{status}: question · {question}': '{status}：问题 · {question}',
  '{status}: {error}': '{status}：{error}',
  'Step: {step}': '步骤：{step}',
  'Reason: {reason}': '原因：{reason}',
  'Finished: {time}': '结束：{time}',
  Nav: '导航',
  Chat: '对话',
  Result: '结果',
  Workspace: '工作区',
  Sessions: '会话',
  '+ New session': '+ 新建会话',
  'Delete session {id}': '删除会话 {id}',
  'Delete session': '删除会话',
  'Current session agents': '当前会话的 Agent',
  'Sub-agents': '子 Agent',
  'sub-agent · {type}': '子 Agent · {type}',
  'Team · {team}': '团队 · {team}',
  'teammate · {type}': '队友 · {type}',
  Files: '文件',
  'Resize navigation pane': '调整导航栏宽度',
  'Resize result pane': '调整结果栏宽度',
  'Viewing teammate · {name}': '正在查看队友 · {name}',
  'Back to Lead': '返回 Lead',
  Cancel: '取消',
  'Plan only: {state}': '仅 Plan：{state}',
  on: '开',
  off: '关',
  'decision: {decision}': '决策：{decision}',
  View: '查看',
  On: '开启',
  Off: '关闭',
  Approve: '批准',
  Reject: '拒绝',
  'Read-only transcript · {name}': '只读记录 · {name}',
  'Lead remains active in its own turn. Use Back to Lead to talk.': 'Lead 仍在其自己的回合中运行。请使用“返回 Lead”继续对话。',
  'No transcript yet': '暂无记录',
  'Editing {path}': '正在编辑 {path}',
  'Approve write?': '批准写入？',
  'Approve command?': '批准执行命令？',
  Yes: '是',
  Session: '本会话',
  Always: '始终',
  Edit: '编辑',
  No: '否',
  'Confirm write': '确认写入',
  Back: '返回',
  'Session remembers this exact {kind} for this session.': '本会话（Session）只记住这一条精确的{kind}。',
  'Always remembers this exact {kind} in permissions.local.yaml.': '始终（Always）把这一条精确的{kind}写入 permissions.local.yaml。',
  'To skip prompts for all new commands and writes, switch Permission mode to Auto-approve.': '若要对所有新命令和写入都跳过询问，请把权限模式切换为自动批准（Auto-approve）。',
  file: '文件',
  command: '命令',
  Answer: '回答',
  'Read-only teammate view — return to Lead to send': '只读队友视图 — 返回 Lead 后可发送',
  'Send a message...': '发送消息...',
  'Pick or create a session': '选择或新建一个会话',
  Send: '发送',
  Background: '后台运行',
  'Review changes': '审查变更',
  'Review command': '审查命令',
  Why: '原因',
  '(no textual diff)': '（无文本 diff）',
  'Teammate worktree · {name}': '队友 Worktree · {name}',
  Path: '路径',
  Branch: '分支',
  Changes: '变更',
  'Unmerged changes': '未合并变更',
  Clean: '干净',
  'Worktree files (read-only)': 'Worktree 文件（只读）',
  'No worktree files': '无 Worktree 文件',
  'Sub-agent result': '子 Agent 结果',
  Summary: '摘要',
  '(no summary)': '（无摘要）',
  '(no result yet)': '（暂无结果）',
  unsaved: '未保存',
  Save: '保存',
  Close: '关闭',
  'Open a file': '打开一个文件',
  '1 file changed': '1 个文件已变更',
  '{count} files changed': '{count} 个文件已变更',
  'Hide diff': '隐藏 diff',
  'Show diff': '显示 diff',
  '(no diff)': '（无 diff）',
  'Discard unsaved changes to {path}?': '放弃对 {path} 的未保存修改？',
  'Delete session {id}?': '删除会话 {id}？',
  'Switch language': '切换语言',
  'No session': '未选择会话',
  'tree failed: {status}': '读取目录失败：{status}',
  'read failed: {status}': '读取失败：{status}',
  'save failed: {status}': '保存失败：{status}',
  'decision failed: {status}': '提交决定失败：{status}',
  'background failed: {status}': '转入后台失败：{status}',
  'cancel failed: {status}': '取消失败：{status}',
  'plan failed: {status}': 'Plan 操作失败：{status}',
  'mode failed: {status}': '切换模式失败：{status}',
  'delete failed: {status}': '删除失败：{status}',
  'status {status}': '状态 {status}',
  'transcript failed: {status}': '读取记录失败：{status}',
  'diff failed: {status}': '读取 diff 失败：{status}',
  'worktree files failed: {status}': '读取 Worktree 文件失败：{status}',
  'worktree file failed: {status}': '读取 Worktree 文件失败：{status}',
}

function preferredLang() {
  try {
    const saved = window.localStorage.getItem(LANG_STORAGE_KEY)
    if (saved === 'zh' || saved === 'en') return saved
  } catch {
    // Storage may be unavailable in private mode.
  }
  return String(window.navigator?.language || '').toLowerCase().startsWith('zh') ? 'zh' : 'en'
}

let currentLang = preferredLang()

function applyDocumentLang(lang) {
  currentLang = lang
  try {
    window.localStorage.setItem(LANG_STORAGE_KEY, lang)
  } catch {
    // Ignore storage errors.
  }
  if (typeof document !== 'undefined') {
    document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en'
  }
}

function t(key, vars) {
  let text = currentLang === 'zh' ? (ZH_TEXT[key] ?? key) : key
  if (vars) {
    for (const [name, value] of Object.entries(vars)) {
      text = text.split(`{${name}}`).join(String(value))
    }
  }
  return text
}

const CHANGE_GROUP_ORDER = [
  { key: 'added', label: 'Added' },
  { key: 'modified', label: 'Modified' },
  { key: 'deleted', label: 'Deleted' },
]

const PERMISSION_MODE_LABELS = {
  ask: 'ask (prompt for writes and commands)',
  yes: 'yes (auto-approve writes and commands this session)',
  read: 'read (block writes and commands)',
}

function permissionModeLabel(mode) {
  return t(PERMISSION_MODE_LABELS[mode] || PERMISSION_MODE_LABELS.ask)
}

function actionLabel(action) {
  const found = CHANGE_GROUP_ORDER.find((group) => group.key === action)
  return found ? found.label : 'Modified'
}

function statusLabel(status) {
  return t(status || STATUS.IDLE)
}

function approvalFiles(pending) {
  if (!pending) return []
  if (Array.isArray(pending.changes) && pending.changes.length > 0) return pending.changes
  if (pending.path) {
    return [{
      path: pending.path,
      action: pending.action || 'modified',
      diff: pending.diff || '',
      added: pending.added,
      removed: pending.removed,
    }]
  }
  return []
}

function readStoredWidths() {
  try {
    const raw = window.localStorage.getItem(PANE_STORAGE_KEY)
    if (!raw) return { nav: DEFAULT_NAV_WIDTH, result: DEFAULT_RESULT_WIDTH }
    const parsed = JSON.parse(raw)
    const nav = Number(parsed.nav)
    const result = Number(parsed.result)
    return {
      nav: Number.isFinite(nav) ? nav : DEFAULT_NAV_WIDTH,
      result: Number.isFinite(result) ? result : DEFAULT_RESULT_WIDTH,
    }
  } catch {
    return { nav: DEFAULT_NAV_WIDTH, result: DEFAULT_RESULT_WIDTH }
  }
}

function clampPaneWidths(nav, result, viewport) {
  const maxNav = Math.max(MIN_NAV_WIDTH, viewport - result - MIN_CHAT_WIDTH - 20)
  const nextNav = Math.min(Math.max(nav, MIN_NAV_WIDTH), maxNav)
  const maxResult = Math.max(MIN_RESULT_WIDTH, viewport - nextNav - MIN_CHAT_WIDTH - 20)
  const nextResult = Math.min(Math.max(result, MIN_RESULT_WIDTH), maxResult)
  return { nav: nextNav, result: nextResult }
}

const STATUS = {
  IDLE: 'Idle',
  WORKING: 'Working',
  WAITING: 'Waiting',
  STOPPED: 'Stopped',
  FAILED: 'Failed',
  DONE: 'Done',
}

const TOOL_STATUS = {
  running: 'Running',
  done: 'Done',
  failed: 'Failed',
  stopped: 'Stopped',
  waiting: 'Waiting',
}

function formatDuration(ms) {
  const total = Math.max(0, Math.round(Number(ms || 0) / 1000))
  if (total < 60) return `${total}s`
  const minutes = Math.floor(total / 60)
  const seconds = total % 60
  if (minutes < 60) return `${minutes}m ${seconds}s`
  const hours = Math.floor(minutes / 60)
  return `${hours}h ${minutes % 60}m ${seconds}s`
}

function formatTime(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

const PARAM_FIELDS = [
  'path', 'file', 'command', 'args', 'target', 'pattern', 'query', 'url',
  'team_name', 'teammate', 'name', 'subagent_type', 'description', 'task',
  'source', 'destination', 'to', 'action', 'reason', 'cwd', 'timeout',
  'summary', 'content', 'proposed',
]

function toolParamEntries(name, input) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return []
  const seen = new Set()
  const entries = []
  const orderedKeys = []
  const add = (key) => {
    if (typeof key === 'string' && !orderedKeys.includes(key)) orderedKeys.push(key)
  }
  if (/bash|command|test/i.test(String(name || ''))) {
    ;['command', 'args', 'target', 'cwd', 'timeout'].forEach(add)
  } else if (/grep|search|find/i.test(String(name || ''))) {
    ;['pattern', 'query', 'path', 'url'].forEach(add)
  } else if (/agent|team|task|delegate/i.test(String(name || ''))) {
    ;['team_name', 'teammate', 'name', 'subagent_type', 'description', 'task'].forEach(add)
  } else if (/write|edit|patch|read|copy|move|delete|file/i.test(String(name || ''))) {
    ;['path', 'file', 'source', 'destination', 'to', 'pattern', 'content', 'proposed'].forEach(add)
  }
  PARAM_FIELDS.forEach(add)
  Object.keys(input).forEach(add)
  for (const key of orderedKeys) {
    if (seen.has(key)) continue
    seen.add(key)
    const value = input[key]
    if (value == null || value === '' || typeof value === 'object') continue
    let text = String(value)
    if (text.length > 220) text = `${text.slice(0, 217)}...`
    entries.push({ key, value: text })
  }
  if (entries.length === 0) {
    try {
      const raw = JSON.stringify(input)
      if (raw && raw !== '{}') entries.push({ key: 'input', value: raw.length > 220 ? `${raw.slice(0, 217)}...` : raw })
    } catch {
      // Ignore values that cannot be shown compactly.
    }
  }
  return entries
}

function roleLabel(role) {
  if (role === 'user') return t('You')
  if (role === 'assistant') return 'MicroCode'
  return role
}

const NOTIFICATION_SEGMENT = /<(team-notification|task-notification)>([\s\S]*?)<\/\1>|\[COORDINATOR MODE\][\s\S]*?\[\/COORDINATOR MODE\]/g
const TEAM_NOTIFICATION_KEYS = ['from', 'kind', 'type', 'summary', 'message']
const TASK_NOTIFICATION_KEYS = ['id', 'name', 'status', 'duration_seconds', 'input_tokens', 'output_tokens', 'result']

// Team/task notifications travel as role=user messages so the model accepts them,
// but they were not typed by the user. Split them out for display instead of
// labelling them "You".
function parseNotificationFields(kind, inner) {
  const keys = kind === 'task-notification' ? TASK_NOTIFICATION_KEYS : TEAM_NOTIFICATION_KEYS
  const bodyKey = kind === 'task-notification' ? 'result' : 'message'
  const fields = {}
  let current = ''
  for (const line of String(inner || '').split('\n')) {
    if (current === bodyKey) {
      fields[current] = `${fields[current]}\n${line}`
      continue
    }
    const match = line.match(/^([a-zA-Z_]+):\s?(.*)$/)
    if (match && keys.includes(match[1]) && !(match[1] in fields)) {
      current = match[1]
      fields[current] = match[2]
    } else if (current) {
      fields[current] = `${fields[current]}\n${line}`
    }
  }
  for (const key of Object.keys(fields)) fields[key] = String(fields[key]).trim()
  return fields
}

function splitUserSegments(content) {
  const text = String(content ?? '')
  const segments = []
  let cursor = 0
  NOTIFICATION_SEGMENT.lastIndex = 0
  let match
  while ((match = NOTIFICATION_SEGMENT.exec(text)) !== null) {
    const before = text.slice(cursor, match.index).trim()
    if (before) segments.push({ kind: 'user', text: before })
    if (match[1]) {
      segments.push({
        kind: match[1] === 'team-notification' ? 'team' : 'task',
        fields: parseNotificationFields(match[1], match[2]),
      })
    } else {
      segments.push({ kind: 'coordinator', text: match[0] })
    }
    cursor = match.index + match[0].length
  }
  const rest = text.slice(cursor).trim()
  if (rest) segments.push({ kind: 'user', text: rest })
  if (segments.length === 0 && text.trim()) segments.push({ kind: 'user', text: text.trim() })
  return segments
}

function NotificationCard({ kind, fields }) {
  const isTask = kind === 'task'
  const label = isTask ? t('Task notification') : t('Team notification')
  const sender = isTask ? (fields.name || fields.id || '') : (fields.from || '')
  const rawKind = isTask ? (fields.status || '') : (fields.kind || '')
  const kindLabel = isTask ? statusLabel(rawKind) : (rawKind === 'idle' || rawKind === 'message' ? t(rawKind) : rawKind)
  const summary = isTask ? '' : (fields.summary || '')
  const body = (isTask ? fields.result : fields.message) || ''
  const duplicate = Boolean(body && summary && body.trim() === summary.trim())
  return (
    <div className={`msg notice ${isTask ? 'task-notification' : 'team-notification'}`}>
      <span className="msg-role" translate="no">{label}</span>
      <div className="notice-card">
        <div className="notice-head">
          {sender ? <strong className="notice-sender" translate="no">{sender}</strong> : null}
          {kindLabel ? <span className="notice-kind">{kindLabel}</span> : null}
          {summary ? <span className="notice-summary">{summary}</span> : null}
        </div>
        {body && !duplicate ? <pre className="notice-body" translate="no">{body}</pre> : null}
      </div>
    </div>
  )
}

function MessageBody({ msg }) {
  if (msg.role === 'user') {
    const segments = splitUserSegments(msg.content)
    if (segments.length > 1 || segments.some((segment) => segment.kind !== 'user')) {
      return (
        <>
          {segments.map((segment, index) => {
            if (segment.kind === 'team' || segment.kind === 'task') {
              return <NotificationCard key={`notice-${index}`} kind={segment.kind} fields={segment.fields} />
            }
            if (segment.kind === 'coordinator') {
              return (
                <div className="msg system-note" key={`coord-${index}`}>
                  <span className="msg-role">{t('System')}</span>
                  <pre translate="no">{segment.text}</pre>
                </div>
              )
            }
            return (
              <div className={`msg ${msg.role}`} key={`user-${index}`}>
                <span className="msg-role" translate="no">{roleLabel(msg.role)}</span>
                <pre>{segment.text}</pre>
              </div>
            )
          })}
        </>
      )
    }
  }
  return (
    <div className={`msg ${msg.role}`}>
      <span className="msg-role" translate="no">{roleLabel(msg.role)}</span>
      <pre>{msg.content}</pre>
    </div>
  )
}

function teammateMessageText(msg) {
  const content = msg?.content
  if (typeof content === 'string') return content
  if (content == null) return ''
  try {
    return JSON.stringify(content, null, 2)
  } catch {
    return String(content)
  }
}

function TeammateMessage({ msg }) {
  const role = String(msg?.role || 'message')
  let label = roleLabel(role)
  if (role === 'assistant_tool_call') label = t('tool call · {name}', { name: msg?.toolName || 'tool' })
  else if (role === 'tool_result') label = t('tool result · {name}', { name: msg?.toolName || 'tool' })
  else if (role === 'system') label = t('system')
  return (
    <div className={`msg teammate-msg ${role}`}>
      <span className="msg-role" translate="no">{label}</span>
      <pre>{teammateMessageText(msg)}</pre>
    </div>
  )
}

function toolStatusWord(status) {
  return TOOL_STATUS[status] || status || TOOL_STATUS.running
}

function toolResultStatus(output, isError) {
  if (!isError) return 'done'
  if (String(output || '').includes('Interrupted by user')) return 'stopped'
  return 'failed'
}

function ToolCard({ block, now }) {
  const statusWord = toolStatusWord(block.status)
  const failed = block.status === 'failed'
  const active = block.status === 'running' || block.status === 'waiting'
  const [open, setOpen] = useState(failed || active || block.status === 'stopped')
  useEffect(() => {
    if (failed) setOpen(true)
  }, [failed])
  const elapsedMs = block.durationMs != null
    ? block.durationMs
    : (block.startedMs ? Math.max(0, now - block.startedMs) : 0)
  const params = toolParamEntries(block.name, block.input)
  const hasOutput = Boolean(block.output)
  return (
    <article className={`tool-card ${block.status || 'running'}`} data-tool-status={statusWord}>
      <button type="button" className="tool-head" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
        <span className="chevron">{open ? '▾' : '▸'}</span>
        <span className="tool-name" translate="no">{block.name || 'tool'}</span>
        <span className={`tool-status status-${block.status || 'running'}`}>{t(statusWord)}</span>
        <span className="tool-duration">{formatDuration(elapsedMs)}</span>
      </button>
      {params.length > 0 && (
        <div className="tool-params" translate="no">
          {params.map((param) => (
            <span key={param.key} className="tool-param">
              <span className="param-key">{param.key}</span>
              <code className="param-value">{param.value}</code>
            </span>
          ))}
        </div>
      )}
      {open && (
        <pre className={`tool-output ${failed ? 'error-output' : ''}`} translate="no">
          {hasOutput ? block.output : (active ? t('Waiting for output...') : t('No output'))}
        </pre>
      )}
    </article>
  )
}

function blocksFromMessages(messages) {
  const blocks = []
  for (const msg of messages) {
    if (msg.role === 'system') continue
    if (msg.role === 'assistant_tool_call') {
      blocks.push({
        type: 'tool',
        name: msg.toolName || 'tool',
        input: msg.input,
        output: '',
        status: 'done',
        startedMs: 0,
        durationMs: null,
        waitingResult: true,
      })
      continue
    }
    if (msg.role === 'tool_result') {
      let tool = null
      for (let index = blocks.length - 1; index >= 0; index -= 1) {
        const candidate = blocks[index]
        if (candidate.type === 'tool' && candidate.waitingResult && candidate.name === (msg.toolName || candidate.name)) {
          tool = candidate
          break
        }
      }
      if (tool) {
        tool.waitingResult = false
        tool.output = msg.content || ''
        tool.status = toolResultStatus(tool.output, Boolean(msg.isError))
      } else {
        blocks.push({
          type: 'tool',
          name: msg.toolName || 'tool',
          input: null,
          output: msg.content || '',
          status: toolResultStatus(msg.content || '', Boolean(msg.isError)),
          startedMs: 0,
          durationMs: null,
        })
      }
      continue
    }
    blocks.push({ type: 'chat', msg })
  }
  for (const block of blocks) {
    if (block.type === 'tool') {
      delete block.waitingResult
      if (block.status === 'done' && !block.output && block.input == null) block.status = 'stopped'
    }
  }
  return blocks
}

function blocksFromEvents(events) {
  const blocks = []
  const findTool = (name, statuses = ['running', 'waiting']) => {
    for (let index = blocks.length - 1; index >= 0; index -= 1) {
      const block = blocks[index]
      if (block.type !== 'tool') continue
      if (!statuses.includes(block.status)) continue
      if (name && block.name !== name) continue
      return block
    }
    return null
  }
  const stopRunningTools = (status) => {
    for (const block of blocks) {
      if (block.type === 'tool' && (block.status === 'running' || block.status === 'waiting')) {
        block.status = status
        if (!block.durationMs && block.startedMs) block.durationMs = Math.max(0, Date.now() - block.startedMs)
      }
    }
  }
  for (const ev of events) {
    const data = ev.data || {}
    if (ev.event === 'tool_start') {
      const parsed = data.started_at ? new Date(data.started_at).getTime() : 0
      blocks.push({
        type: 'tool',
        id: data.id || `tool-${blocks.length}-${data.name}`,
        name: data.name || 'tool',
        input: data.input,
        output: '',
        status: 'running',
        startedMs: ev.at || (Number.isFinite(parsed) && parsed > 0 ? parsed : Date.now()),
        durationMs: null,
      })
    } else if (ev.event === 'tool_output') {
      const tool = findTool(data.name) || [...blocks].reverse().find((block) => block.type === 'tool')
      if (tool) {
        tool.output = `${tool.output || ''}${data.text || ''}`
      } else {
        blocks.push({
          type: 'tool',
          id: `tool-output-${blocks.length}`,
          name: data.name || 'tool',
          input: null,
          output: data.text || '',
          status: 'running',
          startedMs: ev.at || Date.now(),
          durationMs: null,
        })
      }
    } else if (ev.event === 'approval_required' || ev.event === 'ask_required') {
      const tool = findTool(undefined)
      if (tool) tool.status = 'waiting'
      blocks.push({ type: 'event', ev })
    } else if (ev.event === 'tool_resume') {
      for (const block of blocks) {
        if (block.type === 'tool' && block.status === 'waiting') block.status = 'running'
      }
    } else if (ev.event === 'tool_result') {
      const tool = findTool(data.name, ['running', 'waiting', 'stopped'])
      if (tool) {
        tool.output = data.output || tool.output || ''
        if (tool.status !== 'stopped') {
          tool.status = toolResultStatus(tool.output, Boolean(data.is_error))
        }
        if (data.duration_ms != null) tool.durationMs = data.duration_ms
        else if (tool.startedMs) tool.durationMs = Math.max(0, Date.now() - tool.startedMs)
      } else {
        blocks.push({
          type: 'tool',
          id: `tool-result-${blocks.length}`,
          name: data.name || 'tool',
          input: null,
          output: data.output || '',
          status: toolResultStatus(data.output || '', Boolean(data.is_error)),
          startedMs: 0,
          durationMs: data.duration_ms != null ? data.duration_ms : null,
        })
      }
    } else if (ev.event === 'cancelled') {
      stopRunningTools('stopped')
    } else if (ev.event === 'token') {
      const last = blocks[blocks.length - 1]
      if (last?.type === 'token') last.text += data.text || ''
      else blocks.push({ type: 'token', text: data.text || '' })
    } else if (ev.event === 'thinking') {
      blocks.push({ type: 'thinking', text: data.text || '' })
    } else if (ev.event === 'done') {
      const statusWord = data.status || (data.stop_reason === 'cancelled' ? STATUS.STOPPED : data.stop_reason === 'error' ? STATUS.FAILED : STATUS.DONE)
      if (statusWord === STATUS.STOPPED) stopRunningTools('stopped')
      if (statusWord === STATUS.FAILED) stopRunningTools('failed')
      blocks.push({ type: 'end', info: data })
    } else if (ev.event === 'user_message' || ev.event === 'final') {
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
                translate="no"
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
              translate="no"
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
  const { event, data } = ev || {}
  if (event === 'approval_required')
    return <div className="ev approval">{t('{status}: approval · {summary}', { status: statusLabel(STATUS.WAITING), summary: data.summary || data.path })}</div>
  if (event === 'ask_required') return <div className="ev ask">{t('{status}: question · {question}', { status: statusLabel(STATUS.WAITING), question: data.question })}</div>
  if (event === 'error') return <div className="ev error">{t('{status}: {error}', { status: statusLabel(STATUS.FAILED), error: data.error })}</div>
  if (event === 'thinking') return <div className="ev thinking">{data.text}</div>
  return null
}

function EndLine({ info }) {
  if (!info || !info.status) return null
  const status = String(info.status)
  const duration = info.duration || formatDuration(info.duration_ms)
  const when = formatTime(info.finished_at)
  return (
    <div className={`end-line status-${status.toLowerCase()}`} data-status={status}>
      <span className="end-status">{statusLabel(status)}</span>
      {duration ? <span className="end-duration"> · {duration}</span> : null}
      {info.reason ? <span className="end-reason"> · {info.reason}</span> : null}
      {when ? <span className="end-time"> · {when}</span> : null}
    </div>
  )
}

function SessionHoverCard({ session }) {
  const status = session.status || STATUS.IDLE
  const duration = session.duration || formatDuration(session.duration_ms)
  return (
    <div className="session-hover-card" role="tooltip">
      <strong className="hover-title">{session.full_title || session.title || session.id}</strong>
      <span className="hover-row">
        <span className={`status-dot status-${status.toLowerCase()}`} />
        {statusLabel(status)}{duration ? ` · ${duration}` : ''}
      </span>
      {session.latest_step ? <span className="hover-row">{t('Step: {step}', { step: session.latest_step })}</span> : null}
      {session.reason ? <span className="hover-row">{t('Reason: {reason}', { reason: session.reason })}</span> : null}
      {session.finished_at ? <span className="hover-row">{t('Finished: {time}', { time: formatTime(session.finished_at) })}</span> : null}
    </div>
  )
}

export default function App() {
  const [lang, setLang] = useState(() => currentLang)
  currentLang = lang
  const [sessions, setSessions] = useState([])
  const [sessionId, setSessionId] = useState(null)
  const [messages, setMessages] = useState([])
  const [events, setEvents] = useState([])
  const [input, setInput] = useState('')
  const [running, setRunning] = useState(false)
  const [pending, setPending] = useState(null)
  const [turnId, setTurnId] = useState(null)
  const [editing, setEditing] = useState(null)
  const [approvalReady, setApprovalReady] = useState(true)
  const [expandedDiffs, setExpandedDiffs] = useState({})
  const [commands, setCommands] = useState([])
  const [compIndex, setCompIndex] = useState(0)
  const [changes, setChanges] = useState([])
  const [diffOpen, setDiffOpen] = useState(false)
  const [agents, setAgents] = useState({ subagents: [], team: null })
  const [selection, setSelection] = useState(null)
  const [teammateMessages, setTeammateMessages] = useState([])
  const [worktreeMeta, setWorktreeMeta] = useState(null)
  const [worktreeEntries, setWorktreeEntries] = useState([])
  const [worktreeDirEntries, setWorktreeDirEntries] = useState({})
  const [worktreeExpanded, setWorktreeExpanded] = useState([])
  const [worktreeOpen, setWorktreeOpen] = useState(null)
  const [worktreeDiff, setWorktreeDiff] = useState({ diff: '', changes: [] })
  const [worktreeError, setWorktreeError] = useState('')
  const [editor, setEditor] = useState(null)
  const [notice, setNotice] = useState('')
  const [tree, setTree] = useState([])
  const [dirEntries, setDirEntries] = useState({})
  const [expanded, setExpanded] = useState([])
  const [treeError, setTreeError] = useState('')
  const [planOnly, setPlanOnly] = useState(false)
  const [permissionMode, setPermissionMode] = useState('ask')
  const [planDecision, setPlanDecision] = useState('')
  const [plan, setPlan] = useState({ summary: '', items: [] })
  const [workspace, setWorkspace] = useState('')
  const [turnInfo, setTurnInfo] = useState(null)
  const [now, setNow] = useState(() => Date.now())
  const [navWidth, setNavWidth] = useState(() => readStoredWidths().nav)
  const [resultWidth, setResultWidth] = useState(() => readStoredWidths().result)
  const [narrow, setNarrow] = useState(() => window.innerWidth < NARROW_BREAKPOINT)
  const [mobilePane, setMobilePane] = useState('chat')
  const [dragging, setDragging] = useState('')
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

  const loadAgents = useCallback(async (id) => {
    if (!id) {
      setAgents({ subagents: [], team: null })
      return
    }
    try {
      const data = await api.agents(id)
      setAgents({
        subagents: Array.isArray(data.subagents) ? data.subagents : [],
        team: data.team || null,
      })
    } catch {
      // Keep the last known agents while the server reconnects.
    }
  }, [])

  const loadTeammateView = useCallback(async (sid, agentId, resetTree) => {
    if (!sid || !agentId) return
    try {
      const [transcriptRes, diffRes, filesRes] = await Promise.all([
        api.teammateTranscript(sid, agentId),
        api.worktreeDiff(sid, agentId),
        api.worktreeFiles(sid, agentId, '.'),
      ])
      const [transcript, diff, files] = await Promise.all([
        transcriptRes.json().catch(() => ({})),
        diffRes.json().catch(() => ({})),
        filesRes.json().catch(() => ({})),
      ])
      const errors = []
      if (transcriptRes.ok) setTeammateMessages(Array.isArray(transcript.messages) ? transcript.messages : [])
      else errors.push(transcript.error || t('transcript failed: {status}', { status: transcriptRes.status }))
      if (diffRes.ok) {
        setWorktreeDiff({ diff: diff.diff || '', changes: Array.isArray(diff.changes) ? diff.changes : [] })
        if (diff.worktree) setWorktreeMeta(diff.worktree)
      } else {
        errors.push(diff.error || t('diff failed: {status}', { status: diffRes.status }))
      }
      if (filesRes.ok) {
        const entries = Array.isArray(files.entries) ? files.entries : []
        setWorktreeEntries(entries)
        if (files.worktree) setWorktreeMeta(files.worktree)
      if (resetTree) {
          setWorktreeDirEntries({})
          setWorktreeExpanded([])
          setWorktreeOpen(null)
        }
      } else {
        errors.push(files.error || t('worktree files failed: {status}', { status: filesRes.status }))
      }
      setWorktreeError(errors.join(' · '))
    } catch (err) {
      setWorktreeError(String(err))
    }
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
    setPermissionMode(data?.permission_mode || 'ask')
    setPlanDecision(data?.plan_decision || '')
    setPlan(data?.plan && typeof data.plan === 'object' ? data.plan : { summary: '', items: [] })
  }, [])

  const infoFromSession = (data) => ({
    status: data?.status || STATUS.IDLE,
    duration: data?.duration || formatDuration(data?.duration_ms),
    duration_ms: data?.duration_ms || 0,
    reason: data?.reason || '',
    latest_step: data?.latest_step || '',
    started_at: data?.started_at || '',
    finished_at: data?.finished_at || '',
  })

  const loadSession = useCallback(async (id) => {
    const data = await api.getSession(id)
    setMessages(data.messages || [])
    applyPlanState(data)
    setEvents([])
    setPending(null)
    setEditing(null)
    setApprovalReady(true)
    setRunning(false)
    setTurnId(null)
    setTurnInfo(infoFromSession(data))
    loadChanges(id)
    loadAgents(id)
  }, [applyPlanState, loadAgents, loadChanges])

  const closeEvents = useCallback(() => {
    if (esRef.current) {
      esRef.current.close()
      esRef.current = null
    }
  }, [])

  useEffect(() => {
    applyDocumentLang(lang)
  }, [lang])

  useEffect(() => {
    loadSessions()
    refreshTree()
    api.commands().then((data) => setCommands(data.commands || [])).catch(() => {})
    api.health().then((data) => setWorkspace(data.cwd || '')).catch(() => {})
  }, [loadSessions, refreshTree])

  useEffect(() => {
    const onResize = () => setNarrow(window.innerWidth < NARROW_BREAKPOINT)
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])

  useEffect(() => {
    window.localStorage.setItem(PANE_STORAGE_KEY, JSON.stringify({ nav: navWidth, result: resultWidth }))
  }, [navWidth, resultWidth])

  useEffect(() => {
    if (!input.startsWith('/') || input.includes(' ')) return
    api.commands().then((data) => setCommands(data.commands || [])).catch(() => {})
  }, [input])

  useEffect(() => {
    if (bottomRef.current) bottomRef.current.scrollIntoView({ behavior: 'smooth' })
  }, [messages, events])

  useEffect(() => {
    if (!running) return undefined
    setNow(Date.now())
    const tick = setInterval(() => setNow(Date.now()), 250)
    const poll = setInterval(() => loadSessions(), 1000)
    return () => {
      clearInterval(tick)
      clearInterval(poll)
    }
  }, [running, loadSessions])

  useEffect(() => {
    return () => {
      if (esRef.current) esRef.current.close()
    }
  }, [])

  useEffect(() => {
    if (pending?.kind !== 'approve') return undefined
    setApprovalReady(false)
    const timer = window.setTimeout(() => setApprovalReady(true), APPROVAL_DELAY_MS)
    return () => window.clearTimeout(timer)
  }, [pending])

  useEffect(() => {
    if (!sessionId) {
      setAgents({ subagents: [], team: null })
      return undefined
    }
    loadAgents(sessionId)
    const timer = window.setInterval(() => loadAgents(sessionId), 1500)
    return () => window.clearInterval(timer)
  }, [sessionId, loadAgents])

  useEffect(() => {
    if (selection?.kind !== 'teammate' || !sessionId) return undefined
    loadTeammateView(sessionId, selection.agentId, true)
    const timer = window.setInterval(() => loadTeammateView(sessionId, selection.agentId, false), 1500)
    return () => window.clearInterval(timer)
  }, [selection, sessionId, loadTeammateView])

  const subscribe = useCallback(
    (sid, tid) => {
      closeEvents()
      const es = new EventSource(`/api/sessions/${sid}/turns/${tid}/events`)
      esRef.current = es
      const handle = (name) => (e) => {
        const data = JSON.parse(e.data)
        setEvents((prev) => [...prev, { event: name, data, at: Date.now() }])
        if (name === 'approval_required') {
          setEditing(null)
          setApprovalReady(false)
          setPending({
            kind: 'approve',
            summary: data.summary || '',
            path: data.path || '',
            proposed: data.proposed,
            action: data.action || '',
            diff: data.diff || '',
            added: data.added,
            removed: data.removed,
            reason: data.reason || '',
            tool: data.tool || '',
            changes: Array.isArray(data.changes) ? data.changes : [],
          })
          setTurnInfo((prev) => ({ ...(prev || {}), status: STATUS.WAITING, latest_step: data.latest_step || t('Waiting for approval') }))
        } else if (name === 'ask_required') {
          setPending({ kind: 'ask', question: data.question })
          setTurnInfo((prev) => ({ ...(prev || {}), status: STATUS.WAITING, latest_step: data.latest_step || t('Waiting for answer') }))
        } else if (name === 'tool_start') {
          setTurnInfo((prev) => ({ ...(prev || {}), status: STATUS.WORKING, latest_step: data.step || data.name || t('Running tool') }))
        } else if (name === 'tool_result') {
          setTurnInfo((prev) => ({ ...(prev || {}), status: prev?.status === STATUS.WAITING ? STATUS.WORKING : (prev?.status || STATUS.WORKING) }))
        } else if (name === 'token') {
          setTurnInfo((prev) => {
            if (!prev || prev.status === STATUS.WAITING || prev.status === STATUS.WORKING) {
              return { ...(prev || {}), status: STATUS.WORKING }
            }
            return prev
          })
        } else if (name === 'cancelled') {
          setPending(null)
          setTurnInfo((prev) => ({ ...(prev || {}), status: STATUS.STOPPED, latest_step: STATUS.STOPPED }))
        } else if (name === 'done') {
          const finalStatus = data.status || (data.stop_reason === 'cancelled' ? STATUS.STOPPED : data.stop_reason === 'error' ? STATUS.FAILED : STATUS.DONE)
          setTurnInfo({
            status: finalStatus,
            duration: data.duration || formatDuration(data.duration_ms),
            duration_ms: data.duration_ms || 0,
            reason: data.reason || '',
            latest_step: data.latest_step || finalStatus,
            started_at: data.started_at || '',
            finished_at: data.finished_at || '',
          })
          setRunning(false)
          setTurnId(null)
          setPending(null)
          setEditing(null)
          loadChanges(sid)
          loadAgents(sid)
          refreshTree()
          const open = editorStateRef.current
          if (open && open.content === open.saved) reloadCleanEditor(open.path)
          const nextId = data.session_id && data.session_id !== sid ? data.session_id : sid
          if (nextId !== sid) {
            openSessionRef.current(nextId)
            loadSessions()
          } else if (data.reload === false) {
            // Pure slash output lives only in the event log.
            loadSessions()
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
          setTurnInfo((prev) => ({ ...(prev || {}), status: STATUS.FAILED }))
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
    [applyPlanState, closeEvents, loadAgents, loadChanges, loadSession, loadSessions, refreshTree, reloadCleanEditor]
  )

  // Open a session and re-attach to a turn that is still waiting or running,
  // so a page reload in the middle of an approval brings the card back.
  const openSession = useCallback(
    async (id) => {
      closeEvents()
      setSessionId(id)
      setSelection(null)
      setTeammateMessages([])
      setWorktreeEntries([])
      setWorktreeDirEntries({})
      setWorktreeExpanded([])
      setWorktreeOpen(null)
      setWorktreeDiff({ diff: '', changes: [] })
      setWorktreeError('')
      setWorktreeMeta(null)
      const data = await api.getSession(id)
      setMessages(data.messages || [])
      applyPlanState(data)
      setEvents([])
      setPending(null)
      setEditing(null)
      setApprovalReady(true)
      setExpandedDiffs({})
      const active = data.active_turn || null
      setTurnId(active ? active.id : null)
      setDiffOpen(false)
      setRunning(Boolean(active))
      setTurnInfo(
        active
          ? {
              status: active.status || STATUS.WORKING,
              duration: active.duration || formatDuration(active.duration_ms),
              duration_ms: active.duration_ms || 0,
              reason: active.reason || '',
              latest_step: active.latest_step || '',
              started_at: active.started_at || '',
              finished_at: active.finished_at || '',
            }
          : infoFromSession(data),
      )
      loadChanges(id)
      loadAgents(id)
      if (active) subscribe(id, active.id)
    },
    [applyPlanState, closeEvents, loadAgents, loadChanges, subscribe]
  )
  openSessionRef.current = openSession

  const openFile = async (path) => {
    const current = editorStateRef.current
    if (current && current.path === path && current.content !== current.saved) return
    if (current && current.path !== path && current.content !== current.saved) {
      if (!window.confirm(t('Discard unsaved changes to {path}?', { path: current.path }))) return
    }
    const res = await api.readWorkspaceFile(path)
    const body = await res.json().catch(() => ({}))
    if (!res.ok) {
      setEvents((items) => [...items, { event: 'error', data: { error: body.error || t('read failed: {status}', { status: res.status }) } }])
      return
    }
    const text = body.content || ''
    setEditor({ path, content: text, saved: text })
    setMobilePane('result')
    requestAnimationFrame(() => editorRef.current?.focus())
  }

  const saveEditor = async () => {
    if (!editor) return
    const res = await api.saveWorkspaceFile(editor.path, editor.content)
    const body = await res.json().catch(() => ({}))
    if (!res.ok) {
      setEvents((items) => [...items, { event: 'error', data: { error: body.error || t('save failed: {status}', { status: res.status }) } }])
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
    if (selection?.kind === 'teammate') return
    const text = input.trim()
    if (!text || !sessionId || running) return
    // On the web these mean "close the session view", never kill the server.
    if (text.toLowerCase() === '/exit' || text.toLowerCase() === '/quit') {
      setInput('')
      closeEvents()
      setSessionId(null)
      setSelection(null)
      setAgents({ subagents: [], team: null })
      setTeammateMessages([])
      setWorktreeEntries([])
      setWorktreeDirEntries({})
      setWorktreeExpanded([])
      setWorktreeOpen(null)
      setWorktreeDiff({ diff: '', changes: [] })
      setWorktreeError('')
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
    setEvents([])
    setTurnInfo({ status: STATUS.WORKING, duration: '0s', duration_ms: 0, reason: '', latest_step: t('Thinking'), started_at: new Date().toISOString(), finished_at: '' })
    const optimistic = { role: 'user', content: text }
    setMessages((m) => [...m, optimistic])
    setRunning(true)
    // A rejected or lost POST means the server never persisted this turn:
    // roll the optimistic line back and restore the draft so a refresh
    // does not diverge from what was shown.
    const rollback = (error) => {
      setMessages((m) => m.filter((msg) => msg !== optimistic))
      setInput(text)
      setTurnInfo({ status: STATUS.IDLE, duration: '0s', duration_ms: 0, reason: '', latest_step: '', started_at: '', finished_at: '' })
      setEvents((e) => [...e, { event: 'error', data: { error } }])
      setRunning(false)
    }
    try {
      const res = await api.postTurn(sessionId, text)
      const body = await res.json()
      if (res.status !== 202) {
        rollback(body.error || t('status {status}', { status: res.status }))
        return
      }
      setTurnId(body.turn_id)
      subscribe(sessionId, body.turn_id)
      loadSessions()
    } catch (err) {
      rollback(String(err))
    }
  }

  const toggleFileDiff = (path) => {
    setExpandedDiffs((prev) => ({ ...prev, [path]: !prev[path] }))
  }

  const selectSubagent = async (task) => {
    setSelection({ kind: 'subagent', id: task.id, item: task })
    setMobilePane('result')
    if (!sessionId) return
    try {
      const res = await api.agentDetail(sessionId, task.id)
      if (!res.ok) return
      const detail = await res.json()
      setSelection((current) => (
        current?.kind === 'subagent' && current.id === task.id
          ? { ...current, item: detail }
          : current
      ))
    } catch {
      // The list snapshot still shows the status and summary.
    }
  }

  const selectTeammate = (member) => {
    setSelection({ kind: 'teammate', agentId: member.agent_id, name: member.name, member })
    setTeammateMessages([])
    setWorktreeEntries([])
    setWorktreeDirEntries({})
    setWorktreeExpanded([])
    setWorktreeOpen(null)
    setWorktreeDiff({ diff: '', changes: [] })
    setWorktreeError('')
    setWorktreeMeta(member.worktree || null)
    setMobilePane('chat')
  }

  const backToLead = () => {
    setSelection(null)
    setTeammateMessages([])
    setWorktreeOpen(null)
    setWorktreeError('')
    setMobilePane('chat')
  }

  const toggleWorktreeDir = async (path) => {
    if (!sessionId || selection?.kind !== 'teammate') return
    const next = new Set(worktreeExpanded)
    if (next.has(path)) {
      next.delete(path)
      setWorktreeExpanded(Array.from(next))
      return
    }
    const res = await api.worktreeFiles(sessionId, selection.agentId, path)
    const body = await res.json().catch(() => ({}))
    if (!res.ok) {
      setWorktreeError(body.error || t('worktree files failed: {status}', { status: res.status }))
      return
    }
    setWorktreeError('')
    setWorktreeDirEntries((prev) => ({ ...prev, [path]: body.entries || [] }))
    next.add(path)
    setWorktreeExpanded(Array.from(next))
  }

  const openWorktreeFile = async (path) => {
    if (!sessionId || selection?.kind !== 'teammate') return
    const res = await api.worktreeFile(sessionId, selection.agentId, path)
    const body = await res.json().catch(() => ({}))
    if (!res.ok) {
      setWorktreeError(body.error || t('worktree file failed: {status}', { status: res.status }))
      return
    }
    setWorktreeError('')
    setWorktreeOpen({ path, content: body.content || '' })
  }

  const decide = async (payload) => {
    if (!sessionId || !turnId) return
    if (pending?.kind === 'approve' && !approvalReady) return
    try {
      const res = await api.postDecision(sessionId, turnId, payload)
      if (!res.ok) {
        const body = await res.json().catch(() => ({}))
        setEvents((e) => [...e, { event: 'error', data: { error: body.error || t('decision failed: {status}', { status: res.status }) } }])
        return
      }
      setEvents((prev) => [...prev, { event: 'tool_resume', data: {}, at: Date.now() }])
      setPending(null)
      setEditing(null)
      setApprovalReady(true)
      setTurnInfo((prev) => ({ ...(prev || {}), status: STATUS.WORKING }))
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
        setEvents((e) => [...e, { event: 'error', data: { error: body.error || t('background failed: {status}', { status: res.status }) } }])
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
        setEvents((e) => [...e, { event: 'error', data: { error: body.error || t('cancel failed: {status}', { status: res.status }) } }])
        return
      }
      setPending(null)
      setEditing(null)
      setApprovalReady(true)
      setTurnInfo((prev) => ({ ...(prev || {}), status: STATUS.STOPPED, latest_step: STATUS.STOPPED }))
    } catch (err) {
      setEvents((e) => [...e, { event: 'error', data: { error: String(err) } }])
    }
  }

  const newSession = async () => {
    closeEvents()
    const data = await api.createSession()
    await loadSessions()
    setSessionId(data.id)
    setSelection(null)
    setAgents({ subagents: [], team: null })
    setTeammateMessages([])
    setWorktreeEntries([])
    setWorktreeDirEntries({})
    setWorktreeExpanded([])
    setWorktreeOpen(null)
    setWorktreeDiff({ diff: '', changes: [] })
    setWorktreeError('')
    setMessages([])
    applyPlanState(data)
    setEvents([])
    setPending(null)
    setEditing(null)
    setApprovalReady(true)
    setExpandedDiffs({})
    setChanges([])
    setDiffOpen(false)
    setRunning(false)
    setTurnInfo({ status: STATUS.IDLE, duration: '0s', duration_ms: 0, reason: '', latest_step: '', started_at: '', finished_at: '' })
    loadAgents(data.id)
  }

  const setPlanAction = async (action) => {
    if (!sessionId || running) return
    const res = await api.postPlan(sessionId, action)
    const body = await res.json().catch(() => ({}))
    if (!res.ok) {
      setNotice(body.error || t('plan failed: {status}', { status: res.status }))
      return
    }
    setNotice('')
    applyPlanState(body)
  }

  const setModeAction = async (mode) => {
    if (!sessionId || running) return
    const res = await api.postMode(sessionId, mode)
    const body = await res.json().catch(() => ({}))
    if (!res.ok) {
      setNotice(body.error || t('mode failed: {status}', { status: res.status }))
      return
    }
    setNotice('')
    applyPlanState(body)
  }

  const pickSession = (id) => {
    setMobilePane('chat')
    if (id === sessionId) return
    openSession(id)
  }

  const removeSession = async (id) => {
    if (!window.confirm(t('Delete session {id}?', { id }))) return
    const res = await api.deleteSession(id)
    const body = await res.json().catch(() => ({}))
    if (!res.ok) {
      setNotice(body.error || t('delete failed: {status}', { status: res.status }))
      return
    }
    setNotice('')
    if (id === sessionId) {
      closeEvents()
      setSessionId(null)
      setSelection(null)
      setAgents({ subagents: [], team: null })
      setTeammateMessages([])
      setWorktreeEntries([])
      setWorktreeDirEntries({})
      setWorktreeExpanded([])
      setWorktreeOpen(null)
      setWorktreeDiff({ diff: '', changes: [] })
      setWorktreeError('')
      setMessages([])
      applyPlanState({})
      setEvents([])
      setPending(null)
      setEditing(null)
      setApprovalReady(true)
      setExpandedDiffs({})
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

  const toggleLang = () => setLang((value) => (value === 'zh' ? 'en' : 'zh'))

  const persistWidths = (next) => {
    window.localStorage.setItem(PANE_STORAGE_KEY, JSON.stringify(next))
  }

  const resetWidths = () => {
    setNavWidth(DEFAULT_NAV_WIDTH)
    setResultWidth(DEFAULT_RESULT_WIDTH)
    persistWidths({ nav: DEFAULT_NAV_WIDTH, result: DEFAULT_RESULT_WIDTH })
  }

  const startDrag = (side) => (event) => {
    event.preventDefault()
    const startX = event.clientX
    const startNav = navWidth
    const startResult = resultWidth
    setDragging(side)
    const onMove = (moveEvent) => {
      const dx = moveEvent.clientX - startX
      const viewport = window.innerWidth
      if (side === 'nav') {
        const next = clampPaneWidths(startNav + dx, startResult, viewport)
        setNavWidth(next.nav)
        setResultWidth(next.result)
      } else {
        const next = clampPaneWidths(startNav, startResult - dx, viewport)
        setNavWidth(next.nav)
        setResultWidth(next.result)
      }
    }
    const onUp = () => {
      setDragging('')
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }

  const activeSession = sessions.find((item) => item.id === sessionId) || null
  const teammateSelected = selection?.kind === 'teammate'
  const selectedSubagent = selection?.kind === 'subagent'
    ? (agents.subagents.find((item) => item.id === selection.id) || selection.item || null)
    : null
  const selectedTeammate = teammateSelected
    ? ((agents.team?.members || []).find((member) => member.agent_id === selection.agentId) || selection.member || null)
    : null
  const chatStatus = pending
    ? STATUS.WAITING
    : (turnInfo?.status || activeSession?.status || (running ? STATUS.WORKING : STATUS.IDLE))
  const chatTitle = activeSession?.title || (sessionId ? sessionId : t('No session'))
  const chatDuration = turnInfo?.duration || activeSession?.duration || formatDuration(activeSession?.duration_ms)
  const messageBlocks = blocksFromMessages(messages)
  const eventBlocks = blocksFromEvents(events)
  const showEndLine = ['Stopped', 'Failed', 'Done'].includes(turnInfo?.status)
  const reviewFiles = pending?.kind === 'approve' ? approvalFiles(pending) : []
  const groupedChanges = CHANGE_GROUP_ORDER.map((group) => ({
    ...group,
    items: changes.filter((file) => (file.action || 'modified') === group.key),
  })).filter((group) => group.items.length > 0)

  return (
    <div className={`app${narrow ? ' narrow' : ''}`} data-mobile-pane={mobilePane}>
      {narrow && (
        <div className="mobile-switch">
          <button type="button" className={mobilePane === 'nav' ? 'active' : ''} onClick={() => setMobilePane('nav')}>{t('Nav')}</button>
          <button type="button" className={mobilePane === 'chat' ? 'active' : ''} onClick={() => setMobilePane('chat')}>{t('Chat')}</button>
          <button type="button" className={mobilePane === 'result' ? 'active' : ''} onClick={() => setMobilePane('result')}>{t('Result')}</button>
        </div>
      )}
      <aside className="nav-pane" style={narrow ? undefined : { width: navWidth }}>
        <div className="workspace-row">
          <div className="workspace-label" title={workspace} translate="no">{workspace || t('Workspace')}</div>
          <button type="button" className="lang-toggle" onClick={toggleLang} title={t('Switch language')}>
            {lang === 'zh' ? 'EN' : '中文'}
          </button>
        </div>
        <div className="pane-title">{t('Sessions')}</div>
        <div className="session-bar">
          <button onClick={newSession}>{t('+ New session')}</button>
          <ul>
            {sessions.map((s) => {
              const sessionStatus = s.status || STATUS.IDLE
              const sessionDuration = s.duration || formatDuration(s.duration_ms)
              return (
                <li key={s.id} className="session-item">
                  <button
                    className={s.id === sessionId ? 'active' : ''}
                    onClick={() => pickSession(s.id)}
                    title={`${s.full_title || s.title || s.id} · ${statusLabel(sessionStatus)} · ${sessionDuration}${s.latest_step ? ` · ${s.latest_step}` : ''}`}
                  >
                    <span className="session-title">{s.title || s.id}</span>
                    <span className="session-meta">
                      <span className={`status-dot status-${sessionStatus.toLowerCase()}`} />
                      <span className="session-status">{statusLabel(sessionStatus)}</span>
                      <span className="session-duration"> · {sessionDuration}</span>
                    </span>
                  </button>
                  <button
                    type="button"
                    className="session-delete"
                    aria-label={t('Delete session {id}', { id: s.id })}
                    title={t('Delete session')}
                    onClick={() => removeSession(s.id)}
                  >
                    ×
                  </button>
                  <SessionHoverCard session={s} />
                </li>
              )
            })}
          </ul>
          {notice && <p className="sidebar-notice">{notice}</p>}
        </div>
        {(agents.subagents.length > 0 || agents.team) && (
          <div className="agent-tree" data-session-id={sessionId || ''}>
            <div className="pane-title">{t('Current session agents')}</div>
            {agents.subagents.length > 0 && (
              <div className="agent-group subagent-group">
                <div className="agent-group-title">{t('Sub-agents')}</div>
                {agents.subagents.map((task) => (
                  <button
                    type="button"
                    key={task.id}
                    className={`agent-node subagent-node${selection?.kind === 'subagent' && selection.id === task.id ? ' active' : ''}`}
                    onClick={() => selectSubagent(task)}
                  >
                    <span className="agent-node-main">
                      <span className="agent-name" translate="no">{task.name}</span>
                      <span className="agent-kind">{t('sub-agent · {type}', { type: task.agent_type })}</span>
                    </span>
                    <span className={`status-pill status-${String(task.status || 'idle').toLowerCase()}`}>{statusLabel(task.status)}</span>
                  </button>
                ))}
              </div>
            )}
            {agents.team && (
              <div className="agent-group team-group">
                <div className="agent-group-title">{t('Team · {team}', { team: agents.team.name })}</div>
                {(agents.team.members || []).map((member) => (
                  <button
                    type="button"
                    key={member.agent_id}
                    className={`agent-node teammate-node${selection?.kind === 'teammate' && selection.agentId === member.agent_id ? ' active' : ''}`}
                    onClick={() => selectTeammate(member)}
                  >
                    <span className="agent-node-main">
                      <span className="agent-name" translate="no">{member.name}</span>
                      <span className="agent-kind">{t('teammate · {type}', { type: member.agent_type })}</span>
                    </span>
                    <span className={`status-pill status-${String(member.status || 'idle').toLowerCase()}`}>{statusLabel(member.status)}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
        <div className="pane-title">{t('Files')}</div>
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
      {!narrow && (
        <div
          className={dragging === 'nav' ? 'splitter dragging' : 'splitter'}
          onMouseDown={startDrag('nav')}
          onDoubleClick={resetWidths}
          role="separator"
          aria-orientation="vertical"
          aria-label={t('Resize navigation pane')}
        />
      )}
      <main className="chat-pane" data-turn-status={chatStatus} data-readonly-view={teammateSelected ? 'teammate' : 'lead'}>
        <header className="chat-head">
          <span className="chat-title" title={chatTitle}>{chatTitle}</span>
          {teammateSelected && (
            <span className="view-badge">{t('Viewing teammate · {name}', { name: selectedTeammate?.name || selection.name })}</span>
          )}
          <span className={`status-pill status-${chatStatus.toLowerCase()}`}>{statusLabel(chatStatus)}</span>
          {chatStatus === STATUS.WORKING || chatStatus === STATUS.WAITING ? (
            <span className="chat-duration">{chatDuration}</span>
          ) : null}
          {teammateSelected && (
            <button type="button" className="back-to-lead" onClick={backToLead}>{t('Back to Lead')}</button>
          )}
          {running && (
            <button
              type="button"
              className="cancel-turn danger"
              onClick={cancel}
              disabled={!sessionId || !turnId}
            >
              {t('Cancel')}
            </button>
          )}
        </header>
        <div className="plan-bar">
          <span>{t('Plan only: {state}', { state: planOnly ? t('on') : t('off') })}</span>
          {planDecision ? <span>{t('decision: {decision}', { decision: planDecision })}</span> : null}
          <button type="button" onClick={() => setPlanAction('show')} disabled={!sessionId || running}>{t('View')}</button>
          <button type="button" onClick={() => setPlanAction('on')} disabled={!sessionId || running || planOnly}>{t('On')}</button>
          <button type="button" onClick={() => setPlanAction('off')} disabled={!sessionId || running || !planOnly}>{t('Off')}</button>
          <button type="button" onClick={() => setPlanAction('approve')} disabled={!sessionId || running || !planOnly}>{t('Approve')}</button>
          <button type="button" onClick={() => setPlanAction('reject')} disabled={!sessionId || running || !planOnly}>{t('Reject')}</button>
        </div>
        <div className="plan-bar mode-bar">
          <span>{t('Permission mode: {mode}', { mode: permissionModeLabel(permissionMode) })}</span>
          <button type="button" onClick={() => setModeAction('ask')} disabled={!sessionId || running || permissionMode === 'ask'}>{t('Ask')}</button>
          <button type="button" onClick={() => setModeAction('yes')} disabled={!sessionId || running || permissionMode === 'yes'}>{t('Auto-approve')}</button>
          <button type="button" onClick={() => setModeAction('read')} disabled={!sessionId || running || permissionMode === 'read'}>{t('Read-only')}</button>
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
        {teammateSelected ? (
          <div className="teammate-transcript read-only" data-readonly="true" aria-readonly="true">
            <div className="teammate-banner">
              <span className="teammate-banner-title">
                {t('Read-only transcript · {name}', { name: selectedTeammate?.name || selection.name })}
              </span>
              <span className="teammate-banner-note">{t('Lead remains active in its own turn. Use Back to Lead to talk.')}</span>
            </div>
            {teammateMessages.length === 0 ? (
              <div className="editor-empty">{t('No transcript yet')}</div>
            ) : (
              teammateMessages.map((msg, index) => <TeammateMessage key={`tm-${index}`} msg={msg} />)
            )}
          </div>
        ) : (
          <div className="transcript">
            {messageBlocks.map((block, i) =>
              block.type === 'chat' ? (
                <MessageBody key={`m-${i}`} msg={block.msg} />
              ) : (
                <ToolCard key={`mt-${i}`} block={block} now={now} />
              )
            )}
            {eventBlocks.map((block, i) => {
              if (block.type === 'token') return <div key={`t-${i}`} className="ev token">{block.text}</div>
              if (block.type === 'thinking') return <div key={`h-${i}`} className="ev thinking">{block.text}</div>
              if (block.type === 'tool') return <ToolCard key={`et-${i}`} block={block} now={now} />
              if (block.type === 'end') return null
              return <EventLine key={`v-${i}`} ev={block.ev} />
            })}
            {showEndLine ? <EndLine info={turnInfo} /> : null}
            <div ref={bottomRef} />
          </div>
        )}

        {pending?.kind === 'approve' && (
          <div className="decision-panel" data-approval-ready={approvalReady ? 'true' : 'false'}>
            <div className="panel-title">
              {editing !== null ? t('Editing {path}', { path: pending.path || t('file') }) : (reviewFiles.length ? t('Approve write?') : t('Approve command?'))}
            </div>
            <div className="row">
              {editing === null ? (
                <>
                  <button disabled={!approvalReady} onClick={() => decide({ decision: 'yes' })}>{t('Yes')}</button>
                  <button disabled={!approvalReady} onClick={() => decide({ decision: 'session' })}>{t('Session')}</button>
                  <button disabled={!approvalReady} onClick={() => decide({ decision: 'always' })}>{t('Always')}</button>
                  {pending.proposed !== undefined && pending.proposed !== null && (
                    <button disabled={!approvalReady} onClick={() => setEditing(pending.proposed ?? '')}>{t('Edit')}</button>
                  )}
                  <button disabled={!approvalReady} className="danger" onClick={() => decide({ decision: 'no' })}>{t('No')}</button>
                  <button className="danger" onClick={cancel}>{t('Cancel')}</button>
                </>
              ) : (
                <>
                  <button disabled={!approvalReady} onClick={() => decide({ decision: 'edit', content: editing })}>{t('Confirm write')}</button>
                  <button className="danger" onClick={() => setEditing(null)}>{t('Back')}</button>
                  <button className="danger" onClick={cancel}>{t('Cancel')}</button>
                </>
              )}
            </div>
            {editing === null && (
              <div className="approval-scope">
                {t('Session remembers this exact {kind} for this session.', { kind: reviewFiles.length ? t('file') : t('command') })}
                {' '}{t('Always remembers this exact {kind} in permissions.local.yaml.', { kind: reviewFiles.length ? t('file') : t('command') })}
                {' '}{t('To skip prompts for all new commands and writes, switch Permission mode to Auto-approve.')}
              </div>
            )}
          </div>
        )}
        {pending?.kind === 'ask' && (
          <div className="decision-panel">
            <div className="panel-title">{t('Answer')}</div>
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
              <button className="danger" onClick={cancel}>{t('Cancel')}</button>
            </div>
          </div>
        )}

        {!pending && (teammateSelected ? (
          <div className="composer-wrap read-only-composer">
            <div className="composer">
              <input
                value={input}
                readOnly
                disabled
                placeholder={t('Read-only teammate view — return to Lead to send')}
                aria-readonly="true"
              />
              <button type="button" className="back-to-lead" onClick={backToLead}>{t('Back to Lead')}</button>
            </div>
          </div>
        ) : (
          <div className="composer-wrap">
            {showCompletions && (
              <ul className="completions">
                {completions.map((c, i) => (
                  <li key={c.name}>
                    <button
                      className={i === compIndex % completions.length ? 'active' : ''}
                      onClick={() => complete(c)}
                    >
                      <code translate="no">{c.name}</code>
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
                placeholder={sessionId ? t('Send a message...') : t('Pick or create a session')}
                disabled={!sessionId || running}
              />
              <button onClick={send} disabled={!sessionId || running || !input.trim()}>
                {t('Send')}
              </button>
              {running && (
                <>
                  <button type="button" onClick={background} disabled={!sessionId || !turnId}>
                    {t('Background')}
                  </button>
                  <button type="button" className="danger" onClick={cancel} disabled={!sessionId || !turnId}>
                    {t('Cancel')}
                  </button>
                </>
              )}
            </div>
          </div>
        ))}
      </main>
      {!narrow && (
        <div
          className={dragging === 'result' ? 'splitter dragging' : 'splitter'}
          onMouseDown={startDrag('result')}
          onDoubleClick={resetWidths}
          role="separator"
          aria-orientation="vertical"
          aria-label={t('Resize result pane')}
        />
      )}
      <section className="result-pane" style={narrow ? undefined : { width: resultWidth }}>
        {pending?.kind === 'approve' && (
          <div className="approval-review" data-approval-review="true">
            <div className="approval-head">
              <span className="panel-title">{t(reviewFiles.length ? 'Review changes' : 'Review command')}</span>
              {pending.reason ? (
                <p className="approval-reason"><span className="approval-why">{t('Why')}</span> {pending.reason}</p>
              ) : null}
            </div>
            {editing !== null ? (
              <div className="approval-edit">
                <div className="approval-edit-head">{t('Edit {path}', { path: pending.path || t('file') })}</div>
                <textarea
                  className="approval-edit-area"
                  value={editing}
                  onChange={(e) => setEditing(e.target.value)}
                  spellCheck={false}
                  autoFocus
                  translate="no"
                />
              </div>
            ) : reviewFiles.length > 0 ? (
              <div className="approval-files">
                {reviewFiles.map((file) => (
                  <div className="approval-file" key={file.path}>
                    <div className="approval-file-head">
                      <span className={`action-badge action-${file.action || 'modified'}`}>{t(actionLabel(file.action))}</span>
                      <span className="approval-path" translate="no">{file.path}</span>
                      <span className="diff-add">+{Number(file.added ?? 0)}</span>
                      <span className="diff-del">-{Number(file.removed ?? 0)}</span>
                    </div>
                    <pre className="approval-diff" translate="no">{file.diff || t('(no textual diff)')}</pre>
                  </div>
                ))}
              </div>
            ) : (
              <pre className="approval-summary" translate="no">{pending.summary}</pre>
            )}
          </div>
        )}
        {pending?.kind !== 'approve' && teammateSelected && (
          <div className="teammate-worktree" data-readonly="true" aria-readonly="true">
            <div className="result-head">
              <span className="panel-title">{t('Teammate worktree · {name}', { name: selectedTeammate?.name || selection.name })}</span>
              <button type="button" className="back-to-lead" onClick={backToLead}>{t('Back to Lead')}</button>
            </div>
            {worktreeError && <p className="sidebar-notice">{worktreeError}</p>}
            <div className="worktree-meta">
              <div className="worktree-meta-row">
                <span className="meta-key">{t('Path')}</span>
                <code translate="no">{worktreeMeta?.path || selectedTeammate?.worktree?.path || selectedTeammate?.worktree_path || ''}</code>
              </div>
              <div className="worktree-meta-row">
                <span className="meta-key">{t('Branch')}</span>
                <code translate="no">{worktreeMeta?.branch || selectedTeammate?.worktree?.branch || ''}</code>
              </div>
              <div className="worktree-meta-row">
                <span className="meta-key">{t('Changes')}</span>
                <span className={`worktree-state${worktreeMeta?.dirty ? ' dirty' : ''}`}>
                  {worktreeMeta?.dirty ? t('Unmerged changes') : t('Clean')}
                </span>
              </div>
            </div>
            <div className="worktree-section-title">Diff</div>
            {worktreeDiff.changes.length > 0 && (
              <ul className="worktree-change-list">
                {worktreeDiff.changes.map((change) => (
                  <li key={`${change.status}-${change.path}`}>
                    <span className="change-code">{change.status}</span>
                    <code>{change.path}</code>
                  </li>
                ))}
              </ul>
            )}
            <pre className="worktree-diff" translate="no">{worktreeDiff.diff || t('(no diff)')}</pre>
            <div className="worktree-section-title">{t('Worktree files (read-only)')}</div>
            {worktreeEntries.length === 0 ? (
              <div className="editor-empty">{t('No worktree files')}</div>
            ) : (
              <TreeList
                entries={worktreeEntries}
                depth={0}
                expanded={worktreeExpanded}
                dirEntries={worktreeDirEntries}
                activePath={worktreeOpen?.path || ''}
                onToggle={toggleWorktreeDir}
                onOpen={openWorktreeFile}
              />
            )}
            {worktreeOpen && (
              <div className="worktree-file-view">
                <div className="worktree-file-head">
                  <code translate="no">{worktreeOpen.path}</code>
                  <span className="readonly-badge">{t('Read-only')}</span>
                </div>
                <pre className="worktree-file-content" data-readonly="true" translate="no">{worktreeOpen.content}</pre>
              </div>
            )}
          </div>
        )}
        {pending?.kind !== 'approve' && !teammateSelected && selectedSubagent && (
          <div className="agent-result" data-agent-id={selectedSubagent.id}>
            <div className="result-head">
              <span className="panel-title">{t('Sub-agent result')}</span>
              <button type="button" className="back-to-lead" onClick={backToLead}>{t('Back to Lead')}</button>
            </div>
            <div className="agent-result-head">
              <span className="agent-name" translate="no">{selectedSubagent.name}</span>
              <span className={`status-pill status-${String(selectedSubagent.status || 'idle').toLowerCase()}`}>{statusLabel(selectedSubagent.status)}</span>
            </div>
            <div className="agent-result-meta">
              <span>{selectedSubagent.agent_type}</span>
              <span> · {formatDuration((selectedSubagent.duration_seconds || 0) * 1000)}</span>
            </div>
            <div className="agent-result-section">
              <span className="meta-key">{t('Summary')}</span>
              <pre className="agent-summary" translate="no">{selectedSubagent.summary || t('(no summary)')}</pre>
            </div>
            <div className="agent-result-section">
              <span className="meta-key">{t('Result')}</span>
              <pre className="agent-result-body" translate="no">{selectedSubagent.result || selectedSubagent.error || t('(no result yet)')}</pre>
            </div>
          </div>
        )}
        {pending?.kind !== 'approve' && !teammateSelected && !selectedSubagent && (
          editor ? (
            <>
              <div className="file-editor-head">
                <span translate="no">{editor.path}{editor.content !== editor.saved ? ` · ${t('unsaved')}` : ''}</span>
                <span className="row">
                  <button type="button" onClick={saveEditor} disabled={editor.content === editor.saved}>{t('Save')}</button>
                  <button type="button" className="danger" onClick={() => setEditor(null)}>{t('Close')}</button>
                </span>
              </div>
              <textarea
                ref={editorRef}
                value={editor.content}
                onChange={(e) => setEditor((current) => (current ? { ...current, content: e.target.value } : current))}
                spellCheck={false}
                translate="no"
              />
            </>
          ) : (
            <div className="editor-empty">{t('Open a file')}</div>
          )
        )}
        {pending?.kind !== 'approve' && !teammateSelected && !selectedSubagent && changes.length > 0 && (
          <div className="diff-bar">
            <button type="button" className="diff-toggle" aria-expanded={diffOpen} onClick={() => setDiffOpen((open) => !open)}>
              <span>{diffOpen ? '▾' : '▸'}</span>
              <span>{changes.length === 1 ? t('1 file changed') : t('{count} files changed', { count: changes.length })}</span>
            </button>
            {diffOpen && (
              <div className="diff-groups">
                {groupedChanges.map((group) => (
                  <div className="diff-group" key={group.key} data-group={group.key}>
                    <div className="diff-group-title">{t(group.label)} · {group.items.length}</div>
                    <ul className="diff-list">
                      {group.items.map((file) => {
                        const expandedFile = Boolean(expandedDiffs[file.path])
                        return (
                          <li key={file.path} className="diff-item">
                            <div className="diff-row">
                              <button
                                type="button"
                                className="diff-path"
                                onClick={() => file.action !== 'deleted' && openFile(file.path)}
                                disabled={file.action === 'deleted'}
                                translate="no"
                              >
                                {file.path}
                              </button>
                              <span className="diff-add">+{file.added}</span>
                              <span className="diff-del">-{file.removed}</span>
                              <button
                                type="button"
                                className="diff-expand"
                                aria-expanded={expandedFile}
                                onClick={() => toggleFileDiff(file.path)}
                              >
                                {expandedFile ? t('Hide diff') : t('Show diff')}
                              </button>
                            </div>
                            {expandedFile && (
                              <pre className="diff-detail" translate="no">{file.diff || t('(no textual diff)')}</pre>
                            )}
                          </li>
                        )
                      })}
                    </ul>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  )
}
