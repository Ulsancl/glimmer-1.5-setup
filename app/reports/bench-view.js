'use strict'

;(() => {
  const data = GlimmerMeasurements
  const { groups, fields, requests, workload, table } = GlimmerBench
  const byId = id => document.getElementById(id)
  const put = (id, value) => { byId(id).textContent = value }
  const format = (n, digits) => n.toLocaleString('ko-KR', {
    minimumFractionDigits: digits, maximumFractionDigits: digits,
  })
  function node(tag, text, cls) {
    const e = document.createElement(tag)
    if (text != null) e.textContent = text
    if (cls) e.className = cls
    return e
  }
  function svg(name, attrs) {
    const e = document.createElementNS('http://www.w3.org/2000/svg', name)
    for (const [key, value] of Object.entries(attrs)) e.setAttribute(key, String(value))
    return e
  }
  function meter(amount, limit) {
    const bar = svg('svg', { viewBox: '0 0 1000 10', preserveAspectRatio: 'none', 'aria-hidden': true, class: 'bar' })
    bar.append(svg('rect', { width: 1000, height: 10, class: 'track' }),
      svg('rect', { width: 1000 * amount / limit, height: 10, class: 'fill' }))
    return bar
  }

  function overview() {
    const plot = byId('trace')
    const rates = data.samples.map(s => s.tps)
    put('span', format(Math.min(...rates), 2) + ' – ' + format(Math.max(...rates), 2) + ' TPS')
    for (const y of [14, 42, 70, 98]) {
      plot.append(svg('line', { x1: 8, x2: 332, y1: y, y2: y, class: 'grid' }))
    }
    const points = rates.map((value, i) => [8 + 54 * i, 98 - value * 0.8])
    const line = points.map(pt => pt.join(',')).join(' ')
    plot.append(svg('polygon', { points: '8,98 ' + line + ' 332,98', class: 'area' }),
      svg('polyline', { points: line, class: 'stroke' }))
    for (const [cx, cy] of points) {
      plot.append(svg('circle', { cx, cy, r: 5 }))
    }
  }

  function addChoices(id, labels, onChange) {
    const wrap = byId(id)
    for (const [key, label] of Object.entries(labels)) {
      const button = node('button', label)
      button.type = 'button'
      button.dataset.key = key
      button.setAttribute('aria-pressed', String(!wrap.firstElementChild))
      button.addEventListener('click', () => {
        for (const child of wrap.children) child.setAttribute('aria-pressed', String(child === button))
        onChange(key)
      })
      wrap.append(button)
    }
  }

  let group = 'all'
  let view
  function showRequests(announce = true) {
    const field = byId('field').value
    const f = fields[field]
    view = requests(data, group, field, byId('order').value)
    put('count', view.rows.length + '건')
    for (const [id, digits, unit] of [['generation', 2, 'TPS'], ['overall', 2, 'TPS'],
      ['tokens', 0, '토큰'], ['elapsed', 3, '초']]) {
      byId(id).replaceChildren(document.createTextNode(format(view[id], digits) + ' '), node('small', unit))
    }
    byId('legend').replaceChildren(node('strong', f.title),
      node('span', '눈금 0 – ' + format(f.ceiling, f.ceiling === 1.5 ? 1 : 0) + ' ' + f.unit))
    const list = byId('results')
    list.replaceChildren()
    for (const item of view.rows) {
      const row = node('li', null, item.type)
      const title = node('div', null, 'name')
      title.append(node('span', groups[item.type], 'tag'), node('b', item.label))
      const info = node('div', null, 'info')
      for (const [key, spec] of Object.entries(fields)) {
        if (key !== field) info.append(node('span', spec.title + ' ' + format(item[key], spec.digits) + ' ' + spec.unit))
      }
      const amount = node('strong', format(item[field], f.digits) + ' ' + f.unit, 'value')
      row.append(title, meter(item[field], f.ceiling), amount, info)
      list.append(row)
    }
    if (announce) {
      const [first] = view.rows
      const parts = [groups[group], byId('count').textContent, f.title, byId('order').selectedOptions[0].text]
      if (first) parts.push('첫 항목 ' + first.label, format(first[field], f.digits) + ' ' + f.unit)
      put('status', parts.join(', '))
    }
  }

  function showJob(index, announce = true) {
    const task = workload(data, index)
    const chart = byId('duration')
    chart.replaceChildren()
    for (const [key, label] of [['before', '원본 BF16'], ['dflash', 'BF16 가속'], ['after', '최종판']]) {
      const row = node('div', null, 'time ' + key)
      row.append(node('span', label), meter(task[key], task.before), node('b', format(task[key], 3) + '초'))
      chart.append(row)
    }
    put('job', task.label)
    put('ratio', format(task.speedup, 2) + '배')
    put('inspect', '최종판 ' + format(task.tps, 2) + ' TPS · 검사 ' +
      task.scores.map(score => score + '/' + task.total).join(' · '))
    if (announce) put('status', task.label + ', ' + format(task.after, 3) + '초, 원본 대비 ' + byId('ratio').textContent)
  }

  const back = byId('back')
  const from = new URLSearchParams(location.search).get('from')
  if (from === 'plan' || from === 'summary') {
    back.href = from === 'plan' ? '../../Plan.html' : 'Glimmer-성능표.html'
    back.textContent = from === 'plan' ? '← 설치 계획' : '← 성능표'
    back.hidden = false
  }
  overview()
  addChoices('groups', groups, key => { group = key; showRequests() })
  addChoices('tasks', data.tasks.map(t => t.label), key => showJob(Number(key)))
  for (const [key, spec] of Object.entries(fields)) byId('field').add(new Option(spec.title, key))
  for (const id of ['field', 'order']) byId(id).addEventListener('change', () => showRequests())
  byId('export').addEventListener('click', () => {
    const url = URL.createObjectURL(new Blob([table(view)], { type: 'text/tab-separated-values;charset=utf-8' }))
    const a = node('a')
    a.href = url
    a.download = 'glimmer-32k-' + view.group + '-' + view.field + '-' + view.order + '.tsv'
    document.body.append(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 30000)
    put('status', view.rows.length + '건을 TSV로 저장 요청했습니다.')
  })
  const fast = data.tasks.reduce((sum, task) => sum + task.dflash, 0)
  put('runs', '원본 ' + format(data.baseSeconds, 2) + '초 · BF16 가속판 약 ' + format(fast, 2) +
    '초 · 최종판 중앙값 ' + format(data.secondsMedian, 3) + '초')
  put('series', '최종판 ' + data.benchSeconds.map((t, i) =>
    (i + 1) + '차 ' + format(t, 3) + '초 (' + data.score[i] + '/28)').join(' · ') +
    '. 원본과 BF16 가속판은 각 27/28입니다. 전체 중앙값은 회차별 합계로 구합니다.')
  put('originalStandard', data.oldStandard + '/46')
  put('standard', data.standard)
  put('originalHard', data.oldHard + '/32')
  put('hard', data.fixedHard)
  put('natural', data.naturalHard)
  showRequests(false)
  showJob(0, false)
})()
