import { useLocation } from 'react-router'
import { useState } from 'react'
import { Alert, Button, Checkbox, ConfigProvider, Empty, Input, Modal, Pagination, Progress, Radio, Space, Spin, Tag } from 'antd'
import { labels, letter, request, useList, type Question } from '../../exams'
import ExamResult from './ExamResult'

const states = {
  pending: ['待作答', 'default'],
  in_progress: ['作答中', 'blue'],
  submitted: ['已交卷', 'orange'],
  graded: ['已判分', 'green'],
}

interface Attempt {
  id: number
  name: string
  status: keyof typeof states
}
type Sheet = Attempt & { questions: Question[] }

export function AnswerField({ question, value, change, formatOption }: {
  question: Question
  formatOption?: (option: string) => React.ReactNode
  value: string
  change: (answer: string) => void
}) {
  if (question.type === 'blank') {
    return <Input placeholder="填写答案" value={value} onChange={e => change(e.target.value)} />
  }
  const multiple = question.type === 'multiple'
  const Choice = multiple ? Checkbox : Radio
  const choices = (
    <Space orientation="vertical" style={{ width: '100%' }}>
      {question.options.map((option, i) => (
        <Choice value={letter(i)} key={i}>{letter(i)}. {formatOption ? formatOption(option) : option}</Choice>
      ))}
    </Space>
  )
  return multiple
    ? <Checkbox.Group value={value.split('')} onChange={values => change(values.sort().join(''))}>{choices}</Checkbox.Group>
    : <Radio.Group value={value} onChange={e => change(e.target.value)}>{choices}</Radio.Group>
}

export default function Exams() {
  const list = useList<Attempt>('/attempts', true)
  const { state } = useLocation()
  const [sheet, setSheet] = useState<Sheet>()
  const [answers, setAnswers] = useState<Record<number, string>>({})
  const [busy, setBusy] = useState(false)
  const [statusUnknown, setStatusUnknown] = useState(false)
  const [error, setError] = useState('')
  const [confirm, setConfirm] = useState<'submit' | 'blank'>()
  const [result, setResult] = useState<Pick<Attempt, 'id' | 'name'> | undefined>(state?.attempt ? { id: state.attempt, name: '考试结果' } : undefined)
  const total = sheet?.questions.length ?? 0
  const answered = Object.values(answers).filter(answer => answer.trim()).length

  function finish(attempt: Attempt) {
    setResult(attempt)
    setSheet(undefined)
    setAnswers({})
  }

  async function start(id: number) {
    setBusy(true)
    setError('')
    try {
      setSheet(await request<Sheet>(`/attempts/${id}/start`, {}))
    } catch (e) {
      setError((e as Error).message)
      list.reload()
    } finally {
      setBusy(false)
    }
  }

  async function checkSubmission() {
    if (!sheet) return
    setBusy(true)
    try {
      const latest = await request<Attempt>(`/attempts/${sheet.id}`)
      setStatusUnknown(false)
      if (latest.status === 'submitted') setError('')
      if (latest.status !== 'in_progress') finish(latest)
    } catch {
      // 保留交卷失败的原始原因和本地答案，重查只发 GET。
      setStatusUnknown(true)
    } finally {
      setBusy(false)
    }
  }

  async function submit() {
    if (!sheet || busy || statusUnknown) return
    if (!answered && confirm === 'submit') {
      setConfirm('blank')
      return
    }
    setBusy(true)
    setError('')
    try {
      const entries = sheet.questions.map(q => ({ question_id: q.id, answer: answers[q.id] ?? '' }))
      finish(await request<Attempt>(`/attempts/${sheet.id}/submit`, { answers: entries }))
    } catch (e) {
      setError(e instanceof TypeError ? '交卷请求未收到响应' : (e as Error).message)
      await checkSubmission()
    } finally {
      setConfirm(undefined)
      setBusy(false)
    }
  }

  return (
    <main className="exam">
      <div className="stack reading">
        <h1>{result?.name ?? sheet?.name ?? '我的考试'}</h1>
        {error && <Alert type="error" showIcon title={error}
          description={statusUnknown && '暂时无法确认交卷状态，请检查网络后重新查询。'} />}
        {result ? <ExamResult id={result.id} back={() => {
          setResult(undefined)
          setError('')
          list.reload()
        }} /> : sheet ? <>
          <section className="sheet">
            <div className="bar">
              <strong>已答 {answered} / 共 {total} 题</strong>
              <span className="muted">答案在交卷时统一提交，请不要刷新</span>
            </div>
            <Progress percent={Math.round(100 * answered / total)} showInfo={false} />
          </section>
          <ConfigProvider componentDisabled={busy || statusUnknown}>
            {sheet.questions.map((q, index) => (
              <section className="sheet stack" key={q.id} aria-label={`第 ${index + 1} 题`}>
                <div><Tag color="blue">{labels[q.type]}</Tag> 第 {index + 1} 题</div>
                <strong className="copy">{q.content}</strong>
                <AnswerField question={q} value={answers[q.id] ?? ''}
                  change={answer => setAnswers(prev => ({ ...prev, [q.id]: answer }))} />
              </section>
            ))}
          </ConfigProvider>
          {statusUnknown
            ? <Button size="large" type="primary" disabled={busy} onClick={checkSubmission}>重新查询交卷状态</Button>
            : <Button size="large" type="primary" disabled={busy} onClick={() => setConfirm('submit')}>交卷</Button>}
          <Modal open={!!confirm} title={confirm === 'blank' ? '确认交白卷？' : '确认交卷？'}
            okText={confirm === 'blank' ? '确认交白卷' : '确认交卷'} cancelText="继续作答"
            onCancel={() => !busy && setConfirm(undefined)} confirmLoading={busy} onOk={submit}>
            {confirm === 'blank' ? '你还没有作答任何题目。' : answered < total ? `还有 ${total - answered} 题没答。` : '所有题目已作答。'}
            交卷后将无法修改答案。
          </Modal>
        </> : list.error ? (
          <Alert type="error" title="考试列表加载失败" action={<Button onClick={list.reload}>重试</Button>} />
        ) : list.loading ? <Spin /> :
          <section className="sheet">
            {!list.items.length && <Empty description="暂无考试"><Button onClick={list.reload}>刷新考试列表</Button></Empty>}
            {list.items.map(a => (
              <div className="row bar" key={a.id}>
                <strong className="copy">{a.name}</strong>
                <Tag color={states[a.status][1]}>{states[a.status][0]}</Tag>
                {(a.status === 'graded' || a.status === 'submitted') &&
                  <Button disabled={busy} onClick={() => { setError(''); setResult(a) }}>查看结果</Button>}
                {(a.status === 'pending' || a.status === 'in_progress') &&
                  <Button type="primary" disabled={busy} onClick={() => start(a.id)}>
                    {a.status === 'pending' ? '开始作答' : '继续作答'}
                  </Button>}
              </div>
            ))}
            <Pagination {...list.pagination} />
          </section>}
      </div>
    </main>
  )
}
