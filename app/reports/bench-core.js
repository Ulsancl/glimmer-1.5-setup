'use strict'

const GlimmerBench = (() => {
  const groups = { all: '전체', code: '코딩', prose: '한국어', json: 'JSON' }
  const tasks = {
    plan: ['예약 서비스 설계', 'prose'],
    code: ['배열 병합 코드와 테스트', 'code'],
    experiment: ['전환율 실험 설계', 'prose'],
    logic: ['문자 비교 함수', 'code'],
    transfer: ['TypeScript 이식', 'code'],
    chat: ['한국어 일정 공지', 'prose'],
    structured: ['이벤트 JSON', 'json'],
  }
  const fields = {
    tps: { title: '생성 속도', unit: 'TPS', digits: 2, ceiling: 120 },
    first: { title: '첫 토큰 대기', unit: '초', digits: 3, ceiling: 1.5 },
    sec: { title: '전체 시간', unit: '초', digits: 3, ceiling: 60 },
    tokens: { title: '생성량', unit: '토큰', digits: 0, ceiling: 2000 },
  }

  function requests(data, group = 'all', field = 'tps', order = 'original') {
    if (!Object.hasOwn(groups, group) || !Object.hasOwn(fields, field) ||
        !['original', 'asc', 'desc'].includes(order)) throw new RangeError('잘못된 비교 조건')
    const rows = data.samples.map(item => {
      const [label, type] = tasks[item.name]
      return { ...item, label, type }
    }).filter(row => group === 'all' || group === row.type)
    if (order !== 'original') {
      const sign = order === 'asc' ? 1 : -1
      rows.sort((a, b) => sign * (a[field] - b[field]))
    }
    const tokens = rows.reduce((total, row) => total + row.tokens, 0)
    const elapsed = rows.reduce((total, row) => total + row.sec, 0)
    // Derive generation time from each rate, not the arithmetic mean of rates.
    const generating = rows.reduce((total, row) => total + row.tokens / row.tps, 0)
    return { group, field, order, rows, tokens, elapsed,
      generation: tokens / generating, overall: tokens / elapsed }
  }

  function workload(data, index) {
    const task = data.tasks[index]
    if (!Number.isInteger(index) || !task) throw new RangeError('과제를 선택하세요.')
    return { ...task, speedup: task.before / task.after }
  }

  function table(view) {
    const header = ['요청', '분류', '생성 속도 (TPS)', '첫 토큰 대기 (초)', '전체 시간 (초)', '생성 토큰',
      '기록일', '문맥 토큰', '엔진', '장치']
    const rows = view.rows.map(row => [
      row.label, groups[row.type], row.tps.toFixed(6), row.first.toFixed(3), row.sec.toFixed(3),
      row.tokens, '2026-12-22', 32768, 'Gufo2 HIP', 'Radeon 8060S',
    ])
    return '\ufeff' + [header, ...rows].map(row => row.join('\t')).join('\r\n') + '\r\n'
  }
  return { groups, fields, requests, workload, table }
})()
if (typeof module !== 'undefined') module.exports = GlimmerBench
