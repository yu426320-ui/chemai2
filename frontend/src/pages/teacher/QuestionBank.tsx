import { useState } from 'react'
import { Button, Form, Input, Modal, Select, Table, Tag, Typography } from 'antd'
import type { TableColumnsType } from 'antd'

type QuestionType = '单选' | '多选' | '填空'
type ReviewStatus = '草稿' | '待复核' | '已通过'

interface Question {
  id: number
  content: string
  type: QuestionType
  difficulty: number
  status: ReviewStatus
}

const questions: Question[] = [
  {
    id: 1,
    content: '下列物质中属于电解质的是',
    type: '单选',
    difficulty: 2,
    status: '已通过',
  },
  {
    id: 2,
    content: '配平：Fe + O2 → Fe3O4',
    type: '填空',
    difficulty: 2,
    status: '草稿',
  },
  {
    id: 3,
    content: '关于氧化还原反应，下列说法正确的是',
    type: '多选',
    difficulty: 3,
    status: '待复核',
  },
]

const statusColor: Record<ReviewStatus, string | undefined> = {
  草稿: undefined,
  待复核: 'orange',
  已通过: 'green',
}

const columns: TableColumnsType<Question> = [
  { title: '题干', dataIndex: 'content' },
  { title: '题型', dataIndex: 'type', width: 100 },
  { title: '难度', dataIndex: 'difficulty', width: 80 },
  {
    title: '审核状态',
    dataIndex: 'status',
    width: 120,
    render: (status: ReviewStatus) => (
      <Tag color={statusColor[status]}>{status}</Tag>
    ),
  },
  {
    title: '操作',
    key: 'action',
    width: 80,
    render: () => (
      <Button type="link" size="small">
        编辑
      </Button>
    ),
  },
]

function QuestionBank() {
  const [open, setOpen] = useState(false)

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
        <Button type="primary" onClick={() => setOpen(true)}>
          新建题目
        </Button>
      </div>

      <Table
        rowKey="id"
        columns={columns}
        dataSource={questions}
        pagination={false}
      />

      <Modal
        title="新建题目"
        open={open}
        okText="提交"
        cancelText="取消"
        onOk={() => setOpen(false)}
        onCancel={() => setOpen(false)}
        destroyOnHidden
      >
        <Form layout="vertical">
          <Form.Item label="题干" name="content">
            <Input.TextArea rows={3} placeholder="请输入题干" />
          </Form.Item>
          <Form.Item label="题型" name="type">
            <Select
              placeholder="请选择题型"
              options={[
                { value: '单选' },
                { value: '多选' },
                { value: '填空' },
              ]}
            />
          </Form.Item>
          <Form.Item label="选项" name="options">
            <Input.TextArea rows={4} placeholder="每行一个选项，如：A. 氯化钠" />
          </Form.Item>
          <Form.Item label="标准答案" name="answer">
            <Input placeholder="单选填字母；多选字母连写，如 AC；填空写原文" />
          </Form.Item>
          <Form.Item label="解析" name="analysis">
            <Input.TextArea rows={3} placeholder="选填" />
          </Form.Item>
          <Form.Item label="难度" name="difficulty">
            <Select
              placeholder="请选择难度"
              options={[{ value: 1 }, { value: 2 }, { value: 3 }]}
            />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}

export default QuestionBank
