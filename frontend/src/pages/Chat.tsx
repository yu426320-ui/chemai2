import { Children, createElement, memo, useEffect, useRef, useState, type ReactNode } from 'react'
import { Alert, Button, Input } from 'antd'
import { Link, useSearchParams } from 'react-router'
import Markdown, { type ExtraProps } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { loadHistory, streamAnswer } from '../chat'
import { Chemistry } from './student/Chemistry'
import './chat.css'

type Turn = { practiceIds?: number[]; scene?: string; question: string; answer: string; hints?: string[]; error?: string }

function Prose({ node, children }: ExtraProps & { children?: ReactNode }) {
  return createElement(node!.tagName, null, Children.map(children, child =>
    typeof child === 'string' ? <Chemistry text={child} /> : child))
}

const Answer = memo(function Answer({ text }: { text: string }) {
  return <Markdown skipHtml remarkPlugins={[remarkGfm]} components={{
    p: Prose, li: Prose, strong: Prose, em: Prose, td: Prose, th: Prose,
    h1: Prose, h2: Prose, h3: Prose, h4: Prose, h5: Prose, h6: Prose,
    img: ({ alt }) => alt,
  }}>{text}</Markdown>
})

export default function Chat() {
  const [params] = useSearchParams()
  const scene = params.get('scene') ?? undefined
  const [draft, setDraft] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  const [revision, setRevision] = useState(0)
  const active = useRef<AbortController | null>(null)
  const log = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const controller = new AbortController()
    active.current = controller
    loadHistory(controller.signal).then(messages => {
      const saved: Turn[] = []
      for (const { role, content, scene } of messages) {
        if (role === 'user') saved.push({ question: content, scene, answer: '', error: '上次回答未完成' })
        else if (saved.length) {
          const last = saved[saved.length - 1]
          last.answer = content
          delete last.error
        }
      }
      if (!controller.signal.aborted) setTurns(saved)
    }).catch(() => {
      if (!controller.signal.aborted) setFailed(true)
    }).finally(() => {
      if (!controller.signal.aborted) {
        active.current = null
        setLoading(false)
      }
    })
    return () => active.current?.abort()
  }, [revision])

  function reloadHistory() {
    setLoading(true)
    setFailed(false)
    setRevision(previous => previous + 1)
  }

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [turns])

  async function send(question: string, index = turns.length) {
    if (!question || active.current) return
    const controller = new AbortController()
    active.current = controller
    setBusy(true)
    if (index === turns.length) setDraft('')
    const previous = turns[index]
    const turn: Turn = { question, answer: '', scene: previous ? previous.scene : scene }
    function update() {
      if (controller.signal.aborted) return
      const snapshot = { ...turn }
      setTurns(previous => [...previous.slice(0, index), snapshot, ...previous.slice(index + 1)])
    }
    update()
    try {
      turn.practiceIds = await streamAnswer(question, turn.scene, controller.signal, text => {
        turn.answer += text
        update()
      }, hint => {
        turn.hints = [...(turn.hints ?? []), hint]
        update()
      })
      update()
    } catch (error) {
      turn.error = error instanceof Error && !(error instanceof TypeError || error instanceof SyntaxError)
        ? error.message : '连接中断，请重试'
      update()
    } finally {
      active.current = null
      if (!controller.signal.aborted) setBusy(false)
    }
  }

  return (
    <main className="chat">
      <header>
        <h1>化学助教</h1>
        <Button disabled={busy || loading} onClick={reloadHistory}>对话历史</Button>
      </header>
      {loading && <div role="status">正在读取历史…</div>}
      {failed && <Alert type="warning" title="暂时无法读取对话历史"
        action={<Button disabled={busy} onClick={reloadHistory}>重新加载</Button>} />}
      <div ref={log} role="log" aria-label="对话记录" className="chat-log">
        {!turns.length && !loading && !failed && <section className="chat-empty">
          <svg width="48" height="48" viewBox="0 0 48 48" fill="none" stroke="currentColor"
            strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M8 6h30l-3 6v26a4 4 0 0 1-4 4H15a4 4 0 0 1-4-4V12Z" />
            <path d="M11 24q6-4 12 0t12 0v14a4 4 0 0 1-4 4H15a4 4 0 0 1-4-4Z" fill="#e0f2f1" />
            <path d="M11 14h7m-7 5h4m-4 10h7m-7 5h4" />
          </svg>
          <h2>今天想弄懂哪个化学问题？</h2>
          <p>可以接着上次的话题提问。重新打开页面时，会恢复你的对话。</p>
        </section>}
        {turns.map(({ question, answer, error, hints, practiceIds }, i) => (
          <section key={i}>
            <p className="chat-question"><Chemistry text={question} /></p>
            <strong>化学助教</strong>
            {hints?.map((hint, index) => <div className="chat-tool" key={index}>{hint}</div>)}
            {(answer || !error) && <div className="chat-answer">
              {answer ? <Answer text={answer} /> : '正在思考…'}
            </div>}
            {!!practiceIds?.length && <Link to="/student/practice" state={{ practiceIds }}>去练（{practiceIds.length} 题）</Link>}
            {error && <Alert type="error" title={error} action={
              <Button disabled={busy || loading} onClick={() => send(question, i)}>重试</Button>
            } />}
          </section>
        ))}
      </div>
      <form onSubmit={event => { event.preventDefault(); send(draft.trim()) }}>
        <Input.TextArea aria-label="问题" placeholder="输入化学问题" autoSize={{ minRows: 2, maxRows: 5 }}
          value={draft} disabled={busy || loading} onChange={event => setDraft(event.target.value)} />
        <Button type="primary" htmlType="submit" disabled={busy || loading || !draft.trim()} loading={busy}>发送</Button>
      </form>
    </main>
  )
}
