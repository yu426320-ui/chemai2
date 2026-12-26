import { pointLabel, usePoints } from '../../knowledge'
import { apiFetch } from '../../auth'
import { useEffect, useState } from 'react'
import { Alert, Button, Drawer, Form, Input, Modal, Select, Space, Table, Tag, TreeSelect, Typography } from 'antd'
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
  primary_point_id?: number | null
  knowledge_point_ids?: number[]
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

interface Filters {
  difficulty?: number
  review_status?: Question['review_status']
  keyword?: string
}

function QuestionBank({ readOnly }: { readOnly: boolean }) {
  const [editor, setEditor] = useState<Question | 'new' | null>(null)
  const [editConflict, setEditConflict] = useState(false)
  const editing = editor === 'new' ? null : editor
  const open = editor !== null
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [questions, setQuestions] = useState<Question[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [filters] = Form.useForm<Filters>()
  const [query, setQuery] = useState('')
  const [refresh, setRefresh] = useState({ message: '' })
  const [deleting, setDeleting] = useState<Question | null>(null)
  const [previousReadOnly, setPreviousReadOnly] = useState(readOnly)

  // 身份变化时先清掉上一个角色的行和操作，再按新权限取数。
  if (previousReadOnly !== readOnly) {
    setPreviousReadOnly(readOnly)
    setQuestions([])
    setQuery('')
    setEditor(null)
    setDeleting(null)
  }

  function search(values: Filters) {
    const params = new URLSearchParams()
    if (values.difficulty) params.set('difficulty', String(values.difficulty))
    if (!readOnly && values.review_status) params.set('review_status', values.review_status)
    if (values.keyword?.trim()) params.set('keyword', values.keyword.trim())
    setQuery(params.toString())
    setRefresh({ message: '' })
    setSaveError('')
  }

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      setLoading(true)
      setLoadError('')
      try {
        const response = await apiFetch(query ? '/api/questions?' + query : '/api/questions', { signal: controller.signal })
        const result = await response.json()
        if (controller.signal.aborted) return
        if (response.status === 403) {
          const reason = result.error || '无权访问题库'
          setLoadError(refresh.message ? refresh.message + '，列表刷新失败：' + reason : reason)
          return
        }
        if (!response.ok || !result.success) throw new Error()
        setQuestions(result.data)
      } catch {
        if (!controller.signal.aborted) {
          setLoadError(refresh.message ? refresh.message + '，列表刷新失败' : '题目加载失败')
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    load()
    return () => controller.abort()
  }, [refresh, query, readOnly])

  function startEditing(question: Question | 'new') {
    setSaveError('')
    setEditConflict(false)
    setEditor(question)
  }

  function closeEditor() {
    if (saving) return
    setEditor(null)
    setSaveError('')
  }

  const columns: TableColumnsType<Question> = readOnly ? sharedColumns : [
    ...teacherColumns,
    {
      title: '操作',
      width: 260,
      render: (_, question) => (
        <Space size={4}>
          {question.review_status !== 'approved' && (
            <Button type="link" size="small" disabled={saving} onClick={() => startEditing(question)}>编辑</Button>
          )}
          {question.review_status === 'draft' && (
            <Button type="link" size="small" disabled={saving} onClick={() => review(question, 'pending')}>标待复核</Button>
          )}
          {question.review_status !== 'approved' && (
            <Button type="link" size="small" disabled={saving} onClick={() => review(question, 'approved')}>通过</Button>
          )}
          <Button type="link" size="small" danger disabled={saving}
            onClick={() => run('查询引用', question, 'GET', '/usage')}>删除</Button>
        </Space>
      ),
    },
  ]

  function review(question: Question, status: 'pending' | 'approved') {
    return run('审核', question, 'POST', '/review', { review_status: status })
  }

  function save(values: QuestionForm) {
    if (editConflict) return
    return run('保存', editing, editing ? 'PUT' : 'POST', '', {
      ...values,
      ...(editing?.primary_point_id && !values.primary_point_id ? { primary_point_id: null } : {}),
      options: values.type === 'blank' ? [] : values.options,
    })
  }

  async function run(action: string, question: Question | null, method: string, suffix = '', body?: object) {
    if (saving) return
    setSaving(true)
    setSaveError('')
    try {
      const path = question ? `/api/questions/${question.id}${suffix}` : '/api/questions'
      const response = await apiFetch(path, {
        method,
        headers: body ? { 'Content-Type': 'application/json' } : undefined,
        body: JSON.stringify(body),
      })
      const result = await response.json()
      if (!response.ok || !result.success) {
        setSaveError(result.error || action + '失败，请重试')
        if ([403, 404, 409].includes(response.status)) {
          if (editing && response.status !== 403) {
            setEditConflict(true)
            setSaveError(result.error + '，请复制需要保留的内容后关闭')
          } else {
            setEditor(null)
          }
          setRefresh({ message: '' })
        }
        return
      }
      if (method === 'GET') {
        const count = result.data.paper_count
        if (result.data.has_history) setSaveError('这道题已有练习或复习记录，不能删除')
        else if (count === 0) setDeleting(question)
        else setSaveError(`这道题已被 ${count} 份卷子使用，不能删除`)
        return
      }
      setEditor(null)
      setRefresh({ message: '题目已' + action })
    } catch {
      setSaveError(action + '失败，请检查网络后重试')
    } finally {
      if (method === 'DELETE') setDeleting(null)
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
          <Button type="primary" disabled={saving} onClick={() => startEditing('new')}>
            新建题目
          </Button>
        )}
      </div>

      <Form key={String(readOnly)} form={filters} layout="inline" onFinish={search}
        clearOnDestroy style={{ gap: 8, marginBottom: 16 }}>
        <Form.Item name="difficulty">
          <Select style={{ width: 120 }} allowClear placeholder="全部难度" aria-label="筛选难度"
            options={[1, 2, 3].map(value => ({ value, label: '难度 ' + value }))} />
        </Form.Item>
        {!readOnly && (
          <Form.Item name="review_status">
            <Select style={{ width: 140 }} allowClear placeholder="全部审核状态" aria-label="筛选审核状态"
              options={Object.entries(statuses).map(([value, { label }]) => ({ value, label }))} />
          </Form.Item>
        )}
        <Form.Item name="keyword">
          <Input placeholder="题干关键词" allowClear />
        </Form.Item>
        <Space>
          <Button htmlType="submit" type="primary">筛选</Button>
          <Button onClick={() => { filters.resetFields(); search({}) }}>清除筛选</Button>
        </Space>
      </Form>

      {!open && saveError && <Alert type="error" title={saveError} showIcon />}
      {loadError ? (
        <Alert
          type="error"
          showIcon
          title={loadError}
          action={<Button onClick={() => setRefresh({ message: '' })}>重试</Button>}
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
                  {query ? '没有符合筛选条件的题目' : readOnly ? '还没有已通过的题目，请稍后刷新' : '还没有题目，点击“新建题目”开始出题'}
                </Typography.Text>
                <Button onClick={() => setRefresh({ message: '' })}>刷新列表</Button>
              </Space>
            ),
          }}
          pagination={false}
        />
      )}

      <Modal
        title="删除题目"
        open={!readOnly && !!deleting}
        okText="确认删除"
        cancelText="取消"
        okButtonProps={{ danger: true }}
        confirmLoading={saving}
        onOk={() => deleting && run('删除', deleting, 'DELETE')}
        onCancel={() => !saving && setDeleting(null)}
      >
        <Typography.Paragraph>{deleting?.content}</Typography.Paragraph>
        这道题将被删除，且不能恢复。
      </Modal>

      <Drawer
        title={editing ? '编辑题目' : '新建题目'}
        open={!readOnly && open}
        size={520}
        extra={
          <Space>
            <Button disabled={saving} onClick={closeEditor}>取消</Button>
            <Button type="primary" loading={saving} disabled={editConflict} htmlType="submit" form="question-editor">
              {editing ? '保存修改' : '提交'}
            </Button>
          </Space>
        }
        onClose={closeEditor}
        destroyOnHidden
      >
        {open && <QuestionEditor editing={editing} saving={saving} save={save} saveError={saveError} />}
      </Drawer>
    </div>
  )
}

function QuestionEditor({ editing, saving, save, saveError }: {
  editing: Question | null
  saving: boolean
  save: (values: QuestionForm) => void
  saveError: string
}) {
  const [form] = Form.useForm<QuestionForm>()
  const { roots, status, reload } = usePoints()
  const type = Form.useWatch('type', form)
  const selected = Form.useWatch('knowledge_point_ids', form) ?? []

  return (
    <Form
      id="question-editor"
      layout="vertical"
      form={form}
      onFinish={save}
      disabled={saving}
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
      <Form.Item label="知识点" name="knowledge_point_ids" extra={
        (status === 'error' || saveError) && <Button type="link" onClick={reload}>重新加载知识点</Button>
      }>
        <TreeSelect multiple allowClear onChange={ids => {
            if (!ids.includes(form.getFieldValue('primary_point_id'))) form.setFieldValue('primary_point_id', undefined)
          }} treeDefaultExpandAll loading={status === 'loading'}
          placeholder="选择已有知识点（可多选）" treeNodeFilterProp="title"
          notFoundContent={status === 'error' ? '知识点加载失败' : '没有匹配的知识点'}
          treeData={roots.map(root => ({
            value: root.id, title: pointLabel(root),
            children: root.children.map(child => ({ value: child.id, title: pointLabel(child) })),
          }))} />
      </Form.Item>
      <Form.Item label="主知识点" name="primary_point_id">
        <Select allowClear disabled={!selected.length} placeholder="可选，默认所有知识点等权"
          options={roots.flatMap(p => [p, ...p.children]).filter(p => selected.includes(p.id))
            .map(p => ({ value: p.id, label: pointLabel(p) }))} />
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
      {saveError && <Alert type="error" title={saveError} showIcon />}
    </Form>
  )
}

export default QuestionBank
