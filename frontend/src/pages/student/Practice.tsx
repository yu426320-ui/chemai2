import { Link, useLocation, useNavigate } from 'react-router'
import { useEffect, useState } from 'react'
import { Alert, Button, ConfigProvider, Progress, Tag } from 'antd'
import { labels, request, type Question } from '../../exams'
import { AnswerField } from './Exams'
import { Chemistry } from './Chemistry'
import './review.css'

type Next = {
  progress_id?: number
  question: (Question & { difficulty: number }) | null
  message: string | null
}
type Feedback = { answer: string; correct_answer: string; is_correct: boolean; analysis: string }

function Round({ next, id, last }: { next: () => void; id?: number; last: boolean }) {
  const [retry, setRetry] = useState(0)
  const [data, setData] = useState<Next>()
  const [answer, setAnswer] = useState('')
  const [feedback, setFeedback] = useState<Feedback>()
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    request<Next>(id ? '/practice/questions/' + id : '/practice/next', undefined, 'GET', signal)
      .then(result => { if (!signal.aborted) setData(result) })
      .catch(e => { if (!signal.aborted) setError(e.message) })
    return () => controller.abort()
  }, [id, retry])

  if (!data && !error) return <div role="status">正在加载练习题…</div>
  const question = data?.question
  if (!question) return <section className="sheet review-empty">
    <div role="status">{error ? '加载失败：' + error : data?.message}</div>
    <Button onClick={() => { setError(''); setRetry(retry + 1) }}>重试</Button>
    {id && <Button onClick={next}>跳过此题</Button>}
  </section>

  async function submit(id: number) {
    setSending(true)
    setError('')
    try {
      setFeedback(await request<Feedback>('/practice/answer', { question_id: id, answer, progress_id: data?.progress_id }))
    } catch (e) {
      setError(e instanceof Error ? e.message : '请检查网络连接')
    } finally {
      setSending(false)
    }
  }

  return <>
    <div className="bar">
      <Tag color="blue">{labels[question.type]}</Tag>
      <div className="bar">
        难度 {question.difficulty} / 3
        <Progress steps={3} percent={question.difficulty * 100 / 3} showInfo={false} />
      </div>
    </div>
    {data.message && <Alert type="info" showIcon title={data.message} />}
    <section className="sheet stack">
      <h2 className="copy"><Chemistry text={question.content} /></h2>
      <ConfigProvider componentDisabled={sending || !!feedback}>
        <AnswerField question={question} value={answer} change={setAnswer}
          formatOption={option => <Chemistry text={option} />} />
      </ConfigProvider>
      {error && <Alert type="error" showIcon title={'提交失败：' + error} />}
      {feedback ? <>
        <div className="row" role="status">
          <strong className={feedback.is_correct ? 'correct' : 'incorrect'}>
            {feedback.is_correct ? '回答正确' : '回答错误'}
          </strong>
          <div>你的答案：<Chemistry text={feedback.answer} /></div>
          <div>标准答案：<Chemistry text={feedback.correct_answer} /></div>
          <div className="copy">解析：<Chemistry text={feedback.analysis || '暂无解析'} /></div>
        </div>
        <Button type="primary" onClick={next}>{last ? '完成题单' : '下一题'}</Button>
      </> : <Button type="primary" loading={sending} disabled={sending || !answer.trim()}
        onClick={() => submit(question.id)}>{error ? '重试提交' : '提交答案'}</Button>}
    </section>
  </>
}

export default function Practice() {
  const { state } = useLocation()
  const navigate = useNavigate()
  const [ids] = useState<number[]>(() => state?.practiceIds ?? [])
  const [round, setRound] = useState(0)
  useEffect(() => {
    if (state?.practiceIds) void navigate('/student/practice', { replace: true, state: null })
  }, [state, navigate])
  return <main className="exam review">
    <div className="stack reading">
      <h1>自适应练习</h1>
      <Link to="/student/chat?scene=practice">向助教要提示</Link>
      {ids[round] && <p>助教题单 · {round + 1} / {ids.length} · 题号 {ids[round]}</p>}
      {ids.length > 0 && round === ids.length
        ? <section className="sheet">题单已结束 <Button onClick={() => setRound(round + 1)}>继续自适应练习</Button></section>
        : <Round key={round} id={ids[round]} last={round + 1 === ids.length} next={() => setRound(round + 1)} />}
    </div>
  </main>
}
