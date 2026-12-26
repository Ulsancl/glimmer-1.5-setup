'use strict'

const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const base = path.join(__dirname, '..', 'app', 'reports')
const data = require(path.join(base, 'bench-data.js'))
const { requests, fields, workload, table } = require(path.join(base, 'bench-core.js'))
const source = JSON.parse(fs.readFileSync(path.join(base, 'summary.json'), 'utf8').replace(/^\uFEFF/, ''))
const md = fs.readFileSync(path.join(base, 'Glimmer-실측.md'), 'utf8')

test('the entire offline snapshot can be located in the original summary', () => {
  const { samples, ...more } = data
  for (const [key, value] of Object.entries(more)) assert.deepEqual(source[key], value)
  assert.deepEqual(samples, source.samples.map(({ name, tokens, sec, first, tps }) =>
    ({ name, tokens, sec, first, tps })))
  for (const item of requests(data).rows) {
    const name = item.label
    assert.ok(md.includes('| ' + name + ' | ' + item.tokens.toLocaleString('ko-KR') +
      ' | ' + item.tps.toFixed(2) + ' | ' + item.first.toFixed(2) + '초 |'))
    for (const [key, spec] of Object.entries(fields)) {
      assert.ok(item[key] > 0 && item[key] <= spec.ceiling)
    }
  }
})
test('generation and elapsed rates agree with the recorded totals', () => {
  const all = requests(data)
  assert.equal(all.rows.length, 7)
  assert.equal(all.tokens, source.count)
  assert.equal(+all.elapsed.toFixed(3), source.seconds)
  assert.equal(+all.generation.toFixed(3), source.generation)
  assert.equal(+all.overall.toFixed(3), source.overall)
  assert.equal(+requests(data, 'code').generation.toFixed(3), source.code)
  assert.equal(+requests(data, 'prose').generation.toFixed(3), source.korean)
  assert.equal(requests(data, 'json').generation.toFixed(2), '105.04')
})
test('category filters form a partition and sorts do not mutate records', () => {
  const before = JSON.stringify(data)
  const names = ['code', 'prose', 'json'].flatMap(key => requests(data, key).rows.map(r => r.name))
  assert.deepEqual(names.sort(), data.samples.map(r => r.name).sort())
  for (const field of Object.keys(fields)) {
    for (const group of ['all', 'code', 'prose', 'json']) {
      const asc = requests(data, group, field, 'asc')
      const desc = requests(data, group, field, 'desc')
      assert.deepEqual(asc.rows.map(row => row[field]), desc.rows.map(row => row[field]).reverse())
      assert.ok(asc.rows.every((row, i, a) => !i || a[i - 1][field] <= row[field]))
    }
  }
  assert.equal(JSON.stringify(data), before)
})
test('workload medians, counts and speedups retain the measured conditions', () => {
  assert.equal(data.secondsMedian, [...data.benchSeconds].sort((a,b) => a - b)[1])
  assert.equal(data.tasks.reduce((s, t) => s + t.total, 0), 28)
  for (let i = 0; i < data.tasks.length; i++) {
    const row = workload(data, i)
    assert.equal(row.tps, [...row.rates].sort((a,b) => a - b)[1])
    assert.equal(row.speedup, row.before / row.after)
    assert.ok(row.dflash < row.before && row.after < row.dflash)
    assert.equal(row.scores.length, data.benchSeconds.length)
    assert.ok(row.scores.every(score => score === row.total))
  }
})
test('export preserves the chosen order, unit metadata and UTF-8 BOM', () => {
  const view = requests(data, 'code', 'tps', 'desc')
  const output = table(view)
  assert.ok(output.startsWith('\ufeff요청\t분류\t생성 속도 (TPS)'))
  const lines = output.trim().split('\r\n')
  assert.equal(lines.length, 4)
  for (const [index, row] of view.rows.entries()) {
    const cells = lines[index + 1].split('\t')
    assert.equal(cells.length, 10)
    assert.equal(cells[0], row.label)
    assert.equal(cells[1], '코딩')
    assert.equal(cells[7], '32768')
  }
})
test('malformed options and unavailable workloads are rejected', () => {
  assert.throws(() => requests(data, '__proto__'), RangeError)
  assert.throws(() => requests(data, 'all', 'constructor'), RangeError)
  assert.throws(() => requests(data, 'code', 'tps', 'last'), RangeError)
  for (const bad of [null, '0', 0.5, 3, -1]) assert.throws(() => workload(data, bad), RangeError)
})
