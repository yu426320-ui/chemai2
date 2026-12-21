import { Children, createElement, memo, useEffect, useRef, useState, type ReactNode } from 'react'
import { Alert, Button, Input } from 'antd'
import Markdown, { type ExtraProps } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { streamAnswer } from '../chat'
import { Chemistry } from './student/Chemistry'
import './chat.css'

type Turn = { question: string; answer: string; error?: string }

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
  const [draft, setDraft] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const [busy, setBusy] = useState(false)
  const active = useRef<AbortController | null>(null)
  const log = useRef<HTMLDivElement>(null)

  useEffect(() => () => active.current?.abort(), [])
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [turns])

  async function send(question: string, index = turns.length) {
    if (!question || active.current) return
    const controller = new AbortController()
    active.current = controller
    setBusy(true)
    if (index === turns.length) setDraft('')
    const turn: Turn = { question, answer: '' }
    function update() {
      if (controller.signal.aborted) return
      const snapshot = { ...turn }
      setTurns(previous => [...previous.slice(0, index), snapshot, ...previous.slice(index + 1)])
    }
    update()
    try {
      await streamAnswer(question, controller.signal, text => {
        turn.answer += text
        update()
      })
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
      <h1>化学助教</h1>
      <div ref={log} role="log" aria-label="对话记录" className="chat-log">
        {!turns.length && <section className="chat-empty">
          <svg width="48" height="48" viewBox="0 0 48 48" fill="none" stroke="currentColor"
            strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M8 6h30l-3 6v26a4 4 0 0 1-4 4H15a4 4 0 0 1-4-4V12Z" />
            <path d="M11 24q6-4 12 0t12 0v14a4 4 0 0 1-4 4H15a4 4 0 0 1-4-4Z" fill="#e0f2f1" />
            <path d="M11 14h7m-7 5h4m-4 10h7m-7 5h4" />
          </svg>
          <h2>今天想弄懂哪个化学问题？</h2>
          <p>每次提问相互独立，请写清题目和你的疑惑。离开页面后对话会清空。</p>
        </section>}
        {turns.map(({ question, answer, error }, i) => (
          <section key={i}>
            <p className="chat-question"><Chemistry text={question} /></p>
            <strong>化学助教</strong>
            {(answer || !error) && <div className="chat-answer">
              {answer ? <Answer text={answer} /> : '正在思考…'}
            </div>}
            {error && <Alert type="error" title={error} action={
              <Button disabled={busy} onClick={() => send(question, i)}>重试</Button>
            } />}
          </section>
        ))}
      </div>
      <form onSubmit={event => { event.preventDefault(); send(draft.trim()) }}>
        <Input.TextArea aria-label="问题" placeholder="输入化学问题" autoSize={{ minRows: 2, maxRows: 5 }}
          value={draft} disabled={busy} onChange={event => setDraft(event.target.value)} />
        <Button type="primary" htmlType="submit" disabled={busy || !draft.trim()} loading={busy}>发送</Button>
      </form>
    </main>
  )
}
