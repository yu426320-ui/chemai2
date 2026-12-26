import { useNavigate } from 'react-router'
import { useEffect, useState } from 'react'
import { Alert, Button, Spin, Tag } from 'antd'
import { labels, letter, request, type Question } from '../../exams'

interface MarkedQuestion extends Question {
  answer: string
  correct_answer: string
  analysis: string
  is_correct: boolean | null
  position: number
}

type Result = { status: 'submitted'; score: null }
  | { status: 'graded'; score: number; questions: MarkedQuestion[] }

function Review({ item, showMistakes, teacher }: { item: MarkedQuestion; teacher: boolean; showMistakes?: () => void }) {
  return (
    <section className="sheet stack" aria-label={`第 ${item.position} 题`}>
      <div>
        <Tag color="blue">{labels[item.type]}</Tag>
        第 {item.position} 题{' '}
        {item.is_correct === null ? <Tag>无判定</Tag>
          : item.is_correct ? <Tag color="green">正确</Tag> : <Tag color="red">错误</Tag>}
      </div>
      <strong className="copy">{item.content}</strong>
      {item.options.map((option, i) => <div className="copy" key={i}>{letter(i)}. {option}</div>)}
      <div className="copy">{teacher ? '学生答案' : '我的答案'}：{item.answer || '未作答'}</div>
      <div className="copy">标准答案：{item.correct_answer}</div>
      <div className="copy">解析：{item.analysis || '暂无解析'}</div>
      {item.is_correct === false && showMistakes && <Button onClick={showMistakes}>看错题</Button>}
    </section>
  )
}

export default function ExamResult({ id, back, teacher = false }: { id: number; back: () => void; teacher?: boolean }) {
  const navigate = useNavigate()
  const showMistakes = () => navigate('/student/review?tab=mistakes', { state: { attempt: id } })
  const [result, setResult] = useState<Result>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [version, setVersion] = useState(0)
  const path = `/attempts/${id}`

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    request<Result>(path + '/result', undefined, 'GET', signal)
      .then(data => { if (!signal.aborted) setResult(data) })
      .catch(() => { if (!signal.aborted) setError('结果加载失败') })
    return () => controller.abort()
  }, [path, version])

  function reload() {
    setResult(undefined)
    setError('')
    setVersion(v => v + 1)
  }

  async function retry() {
    setBusy(true)
    try {
      await request(path + '/submit', undefined, 'POST')
    } catch {
      // 响应丢失或其他窗口已重判时，以重新读取的状态为准。
    } finally {
      setBusy(false)
      reload()
    }
  }

  return <>
    <div className="bar">
      {result?.status === 'graded' && <h2>总分 {result.score.toFixed(1)} 分</h2>}
      <Button disabled={busy} onClick={back}>返回列表</Button>
    </div>
    {error ? <Alert type="error" title={error} action={<Button onClick={reload}>重试</Button>} />
      : !result ? <Spin />
      : result.status === 'submitted'
        ? <Alert type="warning" title="答案已收，判分没完成"
            action={!teacher && <Button loading={busy} onClick={retry}>重试判分</Button>} />
        : <>
          {!teacher && <Button onClick={showMistakes}>全部错题</Button>}
          {result.questions.map(item =>
            <Review teacher={teacher} key={item.id} item={item} showMistakes={teacher ? undefined : showMistakes} />)}
        </>}
  </>
}
