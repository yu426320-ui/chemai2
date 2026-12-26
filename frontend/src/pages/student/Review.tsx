import { useState } from 'react'
import { Alert, Button, Checkbox, ConfigProvider, Pagination, Select, Skeleton, Tabs, Tag } from 'antd'
import { Link, useLocation, useNavigate } from 'react-router'
import { Chemistry } from './Chemistry'
import './review.css'
import { labels, letter, request, useList, type Question } from '../../exams'
import { AnswerField } from './Exams'

type Task = Question & (
  | { kind: 'scheduled'; taskId: number; level: number }
  | { kind: 'retry' }
)
type DueTask = Question & { question_id: number; level: number; due_at: string }
type Mistake = Question & (
  | { task_id: number; level: number }
  | { task_id: null; level: number | null }
) & { source: string; submitted_at: string | null; answer: string | null; correct_answer: string; analysis: string }
type Feedback = {
  answer: string
  previous_answer: string | null
  correct_answer: string
  analysis: string
  is_correct: boolean
  level: number | null
  due_at: string | null
}
type Point = {
  knowledge_point_id: number
  name: string
  wrong_count: number
  answer_count: number
  error_rate: number
}

function date(value: string) {
  return new Date(value).toLocaleString('zh-CN')
}

function dueDate(value: string) {
  const day = (date: Date) => date.toLocaleDateString('zh-CN', { timeZone: 'Asia/Shanghai' })
  const target = day(new Date(value))
  if (target === day(new Date())) return '今天'
  if (target === day(new Date(Date.now() + 86400000))) return '明天'
  return new Date(value).toLocaleDateString('zh-CN', { timeZone: 'Asia/Shanghai', month: 'long', day: 'numeric' })
}

function Notice({ message, reset }: { message: string; reset?: () => void }) {
  return <div className="review-empty">
    <svg width="40" height="40" viewBox="0 0 40 40" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
      <path d="M12 5h16M15 5v10L6 31q-2 4 3 4h22q5 0 3-4l-9-16V5M11 23h18" />
      <circle cx="17" cy="28" r="1" /><circle cx="23" cy="31" r="1" />
    </svg>
    <div>{message}</div>
    {reset ? <Button onClick={reset}>清除筛选</Button> : <Link to="/student/exams">去考试页</Link>}
  </div>
}

function WeakPoints() {
  const list = useList<Point>('/reports/weak-points')
  return <section className="sheet stack">
    <h2>弱项前三</h2>
    {list.loading ? <Skeleton active /> : list.error
      ? <Alert type="error" title="弱项加载失败" action={<Button onClick={list.reload}>重试</Button>} />
      : !list.items.length ? <Notice message="暂无弱项。样本不足两次或全部答对的知识点不参与排名。" />
      : list.items.map(p => <div key={p.knowledge_point_id} className="bar">
          <strong>{p.name}</strong>
          <span>答错 {p.wrong_count} / 作答 {p.answer_count} · 错误率 {(p.error_rate * 100).toFixed(1)}%</span>
        </div>)}
  </section>
}

function Due({ open }: { open: (task: Task) => void }) {
  const list = useList<DueTask>('/reviews/due', true)
  if (list.loading) return <Skeleton active />
  if (list.error) return <Alert type="error" title="复习任务加载失败" action={<Button onClick={list.reload}>重试</Button>} />
  if (!list.items.length) return <Notice message="今天没有要复习的" />
  return <section className="sheet">
    {list.items.map(task => <div className="row bar" key={task.id}>
      <div className="copy">
        <div className="muted">{dueDate(task.due_at)} 到期 · 第 {task.level} 级 · {labels[task.type]}</div>
        <strong><Chemistry text={task.content} /></strong>
      </div>
      <Button type="primary" onClick={() => open({ ...task, id: task.question_id, taskId: task.id, kind: 'scheduled' })}>开始复习</Button>
    </div>)}
    <Pagination {...list.pagination} />
  </section>
}

function History({ open }: { open: (task: Task) => void }) {
  const [source, setSource] = useState('全部来源')
  const [queued, setQueued] = useState(false)
  const filtered = source !== '全部来源' || queued
  const list = useList<Mistake>('/wrong-questions?review=true' +
    (source !== '全部来源' ? '&source=' + encodeURIComponent(source) : '') + (queued ? '&queued=true' : ''), true)
  const rows = list.items
  return <section className="sheet stack">
    <div className="bar">
      <Select aria-label="错题来源" value={source} onChange={value => { setSource(value); list.pagination.onChange(1) }}
        options={['全部来源', '考试', '练习', '复习'].map(value => ({ value, label: value }))} />
      <Checkbox checked={queued} onChange={e => { setQueued(e.target.checked); list.pagination.onChange(1) }}>仅看复习队列</Checkbox>
    </div>
    {list.loading ? <Skeleton active /> : list.error
      ? <Alert type="error" title="错题加载失败" action={<Button onClick={list.reload}>重试</Button>} />
      : !rows.length ? <Notice message={filtered ? '没有符合条件的错题' : '暂无错题'}
          reset={filtered ? () => { setQueued(false); setSource('全部来源') } : undefined} />
      : rows.map(item => <div className="row bar" key={item.id}>
          <div className="copy">
            <div className="muted">{item.source} · {item.submitted_at ? date(item.submitted_at + 'Z') : '时间未记录'}
              {' · '}{item.task_id != null ? `第 ${item.level} 级` : '不在队列'}</div>
            <strong><Chemistry text={item.content} /></strong>
            <details name="review-history">
              <summary>查看错答与解析</summary>
              {item.options.map((option, i) => <div key={i}>{letter(i)}. <Chemistry text={option} /></div>)}
              <div className="incorrect">最近错答：<Chemistry text={item.answer === null ? '未记录' : item.answer || '未作答'} /></div>
              <div className="correct">标准答案：<Chemistry text={item.correct_answer} /></div>
              <div>解析：<Chemistry text={item.analysis || '暂无解析'} /></div>
            </details>
          </div>
          <Button onClick={() => open(item.task_id === null
            ? { ...item, kind: 'retry' }
            : { ...item, kind: 'scheduled', taskId: item.task_id })}>重新作答</Button>
        </div>)}
    <Pagination {...list.pagination} />
  </section>
}

function Practice({ task, back }: { task: Task; back: () => void }) {
  const [answer, setAnswer] = useState('')
  const [result, setResult] = useState<Feedback>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit() {
    setBusy(true)
    try {
      const path = task.kind === 'retry' ? `/wrong-questions/${task.id}/answer`
        : `/reviews/${task.taskId}/answer`
      setResult(await request<Feedback>(path, { answer }))
    } catch (e) {
      setError(e instanceof Error ? e.message : '提交失败')
    } finally {
      setBusy(false)
    }
  }

  return <section className="sheet stack">
    <div className="bar">
      <Tag>{labels[task.type]} · {task.kind === 'retry' ? '单独重做' : `第 ${task.level} 级`}</Tag>
      <Button disabled={busy} onClick={back}>返回列表</Button>
    </div>
    <strong className="copy"><Chemistry text={task.content} /></strong>
    {result ? <>
      <Alert type={result.is_correct ? 'success' : 'error'}
        title={result.is_correct ? '回答正确' : '回答错误'}
        description={result.level === null ? '单独重做，不改变复习安排' : result.due_at ? `第 ${result.level} 级 · 下次复习 ${dueDate(result.due_at)}` : '第 5 级 · 已完成复习'} />
      <div className={result.is_correct ? 'correct' : 'incorrect'}>我的答案：<Chemistry text={result.answer || '未作答'} /></div>
      <div>上次答案：<Chemistry text={result.previous_answer === null ? '未记录' : result.previous_answer || '未作答'} /></div>
      <div className="correct">标准答案：<Chemistry text={result.correct_answer} /></div>
      <div className="copy">解析：<Chemistry text={result.analysis || '暂无解析'} /></div>
    </> : error ? <Alert type="error" title={error} description="请返回列表核对复习进度。" /> : <>
      <fieldset disabled={busy} style={{ border: 0, margin: 0, padding: 0, minWidth: 0 }}>
        <AnswerField question={task} value={answer} change={setAnswer} formatOption={text => <Chemistry text={text} />} />
      </fieldset>
      <Button type="primary" loading={busy} disabled={busy} onClick={submit}>提交答案</Button>
    </>}
  </section>
}

export default function Review() {
  const { state, search } = useLocation()
  const navigate = useNavigate()
  const [tab, setTab] = useState(new URLSearchParams(search).get('tab') === 'mistakes' ? 'mistakes' : 'due')
  const [task, setTask] = useState<Task>()
  return <ConfigProvider theme={{ token: {
    colorPrimary: '#002147', colorText: '#0f172a', colorTextSecondary: '#475569',
    colorTextDisabled: '#94a3b8', colorTextPlaceholder: '#94a3b8', colorError: '#b43c28',
    colorSuccess: '#2c6e49', borderRadius: 8, fontFamily: '"JetBrains Mono", "PingFang SC", "Microsoft YaHei", "Noto Sans SC", sans-serif',
  } }}>
    <main className="exam review">
      <div className="stack reading">
        <h1>间隔复习</h1>
        {state?.attempt && <Button onClick={() => navigate('/student/exams', { replace: true, state })}>返回结果</Button>}
        {tab === 'mistakes' && <Link to="/student/chat?scene=mistake">请助教讲错题</Link>}
        {task ? <Practice task={task} back={() => setTask(undefined)} /> : <>
          <Tabs activeKey={tab} onChange={setTab} destroyOnHidden items={[
            { key: 'due', label: '今日到期', children: <Due open={setTask} /> },
            { key: 'mistakes', label: '全部错题', children: <History open={setTask} /> },
          ]} />
          <WeakPoints />
        </>}
      </div>
    </main>
  </ConfigProvider>
}
