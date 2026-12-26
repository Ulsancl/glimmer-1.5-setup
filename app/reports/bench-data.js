// Measured values only. Read by both the offline page and tests/benchmarks.test.cjs.
// Source: app/reports/summary.json, 2026-12-22, context 32,768.
'use strict'
const GlimmerMeasurements = {
  "tasks": [
    {
      "label": "코드 수정",
      "before": 133.376,
      "dflash": 40.233,
      "after": 9.236,
      "tps": 60.102,
      "rates": [
        60.129,
        59.98,
        60.102
      ],
      "scores": [
        9,
        9,
        9
      ],
      "total": 9
    },
    {
      "label": "장애 인계",
      "before": 94.756,
      "dflash": 46.191,
      "after": 7.434,
      "tps": 54.42,
      "rates": [
        54.42,
        54.124,
        54.448
      ],
      "scores": [
        11,
        11,
        11
      ],
      "total": 11
    },
    {
      "label": "전표 집계와 정정",
      "before": 338.168,
      "dflash": 108.71,
      "after": 23.224,
      "tps": 55.559,
      "rates": [
        55.559,
        55.669,
        55.343
      ],
      "scores": [
        8,
        8,
        8
      ],
      "total": 8
    }
  ],
  "benchSeconds": [
    39.894,
    39.923,
    39.915
  ],
  "score": [
    28,
    28,
    28
  ],
  "baseSeconds": 566.3,
  "secondsMedian": 39.915,
  "standard": "44/46",
  "fixedHard": "26/32",
  "naturalHard": "29/32",
  "oldStandard": 45,
  "oldHard": 29,
  "samples": [
    {
      "name": "plan",
      "tokens": 935,
      "sec": 39.485,
      "first": 0.263,
      "tps": 23.789091179192525
    },
    {
      "name": "code",
      "tokens": 1346,
      "sec": 27.127,
      "first": 0.257,
      "tps": 49.93509457923944
    },
    {
      "name": "experiment",
      "tokens": 1292,
      "sec": 53.537,
      "first": 0.292,
      "tps": 24.227976149447738
    },
    {
      "name": "logic",
      "tokens": 683,
      "sec": 15.688,
      "first": 0.366,
      "tps": 44.308120747608406
    },
    {
      "name": "transfer",
      "tokens": 1930,
      "sec": 39.964,
      "first": 1.459,
      "tps": 50.013101229872674
    },
    {
      "name": "chat",
      "tokens": 275,
      "sec": 9.923,
      "first": 0.386,
      "tps": 28.577134497358646
    },
    {
      "name": "structured",
      "tokens": 918,
      "sec": 9.034,
      "first": 0.382,
      "tps": 105.03986657694269
    }
  ]
}
if (typeof module !== 'undefined') module.exports = GlimmerMeasurements
