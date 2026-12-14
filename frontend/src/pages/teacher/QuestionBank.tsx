import { apiFetch } from '../../auth'
import { useEffect, useState } from 'react'
import { Alert, Button, Form, Input, Modal, Select, Space, Table, Tag, Typography } from 'antd'
import type { TableColumnsType } from 'antd'

const typeLabels = { single: '单选', multiple: '多选', blank: '填空' }
const statuses = {
  draft: { label: '草稿', color: undefined },
  pending: { label: '待复核', color: 'orange' },
  approved: { label: '已通过', color: 'green' },
}

interface QuestionForm {
  content: string
  type: keyof typeof typeLabels
  options: string[]
  answer: string
  analysis?: string
  difficulty: number
}

interface Question extends Omit<QuestionForm, 'answer' | 'analysis'> {
  id: number
  answer?: string
  analysis?: string
  review_status?: keyof typeof statuses
}

const sharedColumns: TableColumnsType<Question> = [
  { title: '题干', dataIndex: 'content' },
  {
    title: '题型',
    dataIndex: 'type',
    width: 100,
    render: (type: Question['type']) => typeLabels[type],
  },
  { title: '难度', dataIndex: 'difficulty', width: 80 },
]

const teacherColumns: TableColumnsType<Question> = [
  ...sharedColumns,
  {
    title: '审核状态',
    dataIndex: 'review_status',
    width: 120,
    render: (status: Question['review_status']) => status && (
      <Tag color={statuses[status].color}>{statuses[status].label}</Tag>
    ),
  },
]

function optionLabel(index: number) {
  return String.fromCharCode(65 + index)
}

function validateAnswer({ type, options, answer }: QuestionForm) {
  if (type === 'blank' || !type || !answer?.trim()) return
  if (!/^[a-zA-Z](?:\s*(?:[,，]\s*)?[a-zA-Z])*$/.test(answer.trim())) {
    throw new Error('选择题答案请填写选项字母')
  }
  const letters = answer.toUpperCase().replace(/[\s,，]/g, '')
  if ([...letters].some(letter => letter > optionLabel(options.length - 1))) {
    throw new Error('答案超出选项范围')
  }
  if (type === 'single' && letters.length !== 1) {
    throw new Error('单选题只能有一个答案')
  }
  if (type === 'multiple' && (letters.length < 2 || new Set(letters).size !== letters.length)) {
    throw new Error('多选题需要至少两个不同的字母，且不能重复')
  }
}

function QuestionBank({ readOnly }: { readOnly: boolean }) {
  const [form] = Form.useForm<QuestionForm>()
  const type = Form.useWatch('type', form)
  const [editor, setEditor] = useState<Question | 'new' | null>(null)
  const editing = editor === 'new' ? null : editor
  const open = editor !== null
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [questions, setQuestions] = useState<Question[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [refresh, setRefresh] = useState({ saved: false })

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      setLoading(true)
      setLoadError('')
      try {
        const response = await apiFetch('/api/questions', { signal: controller.signal })
        const result = await response.json()
        if (response.status === 403) {
          setLoadError(result.error || '无权访问题库')
          return
        }
        if (!response.ok || !result.success) throw new Error()
        setQuestions(result.data)
      } catch {
        if (!controller.signal.aborted) {
          setLoadError(refresh.saved ? '题目已保存，列表刷新失败' : '题目加载失败')
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    load()
    return () => controller.abort()
  }, [refresh])

  function startEditing(question: Question | 'new') {
    setSaveError('')
    setEditor(question)
  }

  const columns: TableColumnsType<Question> = readOnly ? sharedColumns : [
    ...teacherColumns,
    {
      title: '操作',
      width: 80,
      render: (_, question) => question.review_status !== 'approved' && (
        <Button type="link" size="small" onClick={() => startEditing(question)}>编辑</Button>
      ),
    },
  ]

  async function save(values: QuestionForm) {
    setSaving(true)
    setSaveError('')
    try {
      const response = await apiFetch(editing ? `/api/questions/${editing.id}` : '/api/questions', {
        method: editing ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...values, options: values.type === 'blank' ? [] : values.options }),
      })
      const result = await response.json()
      if (response.status === 403) {
        setEditor(null)
        setSaveError(result.error || '无权执行此操作')
        setRefresh({ saved: false })
        return
      }
      if (!response.ok || !result.success) {
        setSaveError(result.error || '题目保存失败，请重试')
        return
      }
      setEditor(null)
      setRefresh({ saved: true })
    } catch {
      setSaveError('题目保存失败，请检查网络后重试')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div style={{ padding: 24 }}>
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          marginBottom: 16,
        }}
      >
        <Typography.Title level={4} style={{ margin: 0 }}>
          题库
        </Typography.Title>
        {!readOnly && (
          <Button type="primary" onClick={() => startEditing('new')}>
            新建题目
          </Button>
        )}
      </div>

      {!open && saveError && <Alert type="error" title={saveError} showIcon />}
      {loadError ? (
        <Alert
          type="error"
          showIcon
          title={loadError}
          action={<Button onClick={() => setRefresh({ saved: false })}>重试</Button>}
        />
      ) : (
        <Table
          rowKey="id"
          columns={columns}
          dataSource={questions}
          loading={loading}
          locale={{
            emptyText: loading ? '加载中…' : (
              <Space orientation="vertical">
                <Typography.Text>
                  {readOnly ? '还没有已通过的题目，请稍后刷新' : '还没有题目，点击“新建题目”开始出题'}
                </Typography.Text>
                <Button onClick={() => setRefresh({ saved: false })}>刷新列表</Button>
              </Space>
            ),
          }}
          pagination={false}
        />
      )}

      <Modal
        title={editing ? '编辑题目' : '新建题目'}
        open={!readOnly && open}
        okText={editing ? '保存修改' : '提交'}
        cancelText="取消"
        confirmLoading={saving}
        cancelButtonProps={{ disabled: saving }}
        onOk={() => form.submit()}
        onCancel={() => {
          if (!saving) {
            setEditor(null)
            setSaveError('')
          }
        }}
        destroyOnHidden
      >
        <Form
          layout="vertical"
          form={form}
          onFinish={save}
          disabled={saving}
          clearOnDestroy
          initialValues={{ ...editing, options: editing?.options.length ? editing.options : ['', ''] }}
        >
          <Form.Item label="题干" name="content" rules={[{ required: true, whitespace: true, message: '请输入题干' }]}>
            <Input.TextArea rows={3} placeholder="请输入题干" />
          </Form.Item>
          <Form.Item label="题型" name="type" rules={[{ required: true, message: '请选择题型' }]}>
            <Select
              placeholder="请选择题型"
              options={Object.entries(typeLabels).map(([value, label]) => ({ value, label }))}
            />
          </Form.Item>
          {type !== 'blank' && (
            <Form.List name="options">
              {(fields, { add, remove }) => (
                <Form.Item label="选项" required>
                  {fields.map(({ key, name }) => (
                    <Space.Compact key={key} block>
                      <Form.Item
                        name={name}
                        style={{ flex: 1, marginBottom: 8 }}
                        rules={[{ required: true, whitespace: true, message: '请输入选项内容' }]}
                      >
                        <Input prefix={optionLabel(name) + '.'} placeholder="请输入选项内容" />
                      </Form.Item>
                      {fields.length > 2 && <Button onClick={() => remove(name)}>移除</Button>}
                    </Space.Compact>
                  ))}
                  <Button type="dashed" block disabled={saving || fields.length >= 26} onClick={() => add('')}>
                    添加选项
                  </Button>
                </Form.Item>
              )}
            </Form.List>
          )}
          <Form.Item
            label="标准答案"
            name="answer"
            dependencies={['type', 'options']}
            rules={[
              { required: true, whitespace: true, message: '请输入标准答案' },
              { validator: async () => validateAnswer(form.getFieldsValue()) },
            ]}
          >
            <Input placeholder="单选填字母；多选字母连写，如 AC；填空写原文" />
          </Form.Item>
          <Form.Item label="解析" name="analysis">
            <Input.TextArea rows={3} placeholder="选填" />
          </Form.Item>
          <Form.Item label="难度" name="difficulty" rules={[{ required: true, message: '请选择难度' }]}>
            <Select
              placeholder="请选择难度"
              options={[{ value: 1 }, { value: 2 }, { value: 3 }]}
            />
          </Form.Item>
          {open && saveError && <Alert type="error" title={saveError} showIcon />}
        </Form>
      </Modal>
    </div>
  )
}

export default QuestionBank
