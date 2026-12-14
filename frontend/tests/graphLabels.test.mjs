// اختبارات أدوات عرض تسميات الشبكة — تُشغَّل بـ: npm test
// (node --test مدمج في Node، بلا اعتماديات إضافية)

import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  isRtlText,
  truncateByWidth,
  rectsOverlap,
  resolveLabelCollisions
} from '../src/utils/graphLabels.js'

import {
  registerOntology,
  relationTypeLabel,
  entityTypeLabel
} from '../src/utils/ontologyLabels.js'

// قياس وهمي: 7 بكسل لكل محرف
const measure = (text) => String(text).length * 7

test('isRtlText يميّز العربية من اللاتينية', () => {
  assert.equal(isRtlText('يردّ على'), true)
  assert.equal(isRtlText('pressures'), false)
  assert.equal(isRtlText(''), false)
})

test('truncateByWidth: النص الذي يتّسع لا يُقصّ', () => {
  assert.equal(truncateByWidth(measure, 'يخضع لـ', 78), 'يخضع لـ')
  assert.equal(truncateByWidth(measure, 'RELATED', 78), 'RELATED')
})

test('truncateByWidth: النص الأعرض يُقصّ وعلامة الحذف في طرفه المنطقي', () => {
  const result = truncateByWidth(measure, 'Human Rights Activist', 78)
  assert.ok(result.endsWith('…'), 'علامة الحذف في النهاية')
  assert.ok(!result.startsWith('…'), 'ليست في البداية — هذا هو الخلل الذي أُصلح')
  assert.ok(result.startsWith('Human'))
  assert.ok(measure(result) <= 78, 'الناتج ضمن العرض المتاح')
})

test('truncateByWidth: النص العربي يُقصّ وعلامة الحذف في آخره', () => {
  const result = truncateByWidth(measure, 'يندرج تحتDiagnosis للعلاج', 78)
  assert.ok(result.endsWith('…'))
})

test('truncateByWidth: الحالات الحدّية', () => {
  assert.equal(truncateByWidth(measure, '', 78), '')
  assert.equal(truncateByWidth(measure, 'نص', 0), 'نص')
  assert.equal(truncateByWidth(measure, 'نص', -5), 'نص')
})

test('rectsOverlap يميّز التداخل من التماس', () => {
  const a = { left: 0, top: 0, right: 10, bottom: 10 }
  assert.equal(rectsOverlap(a, { left: 5, top: 5, right: 15, bottom: 15 }), true)
  assert.equal(rectsOverlap(a, { left: 20, top: 0, right: 30, bottom: 10 }), false)
})

test('resolveLabelCollisions: التميات المتباعدة لا تتحرك', () => {
  const rects = [
    { left: 0, top: 0, right: 40, bottom: 12 },
    { left: 200, top: 0, right: 240, bottom: 12 }
  ]
  assert.deepEqual(resolveLabelCollisions(rects), [0, 0])
})

test('resolveLabelCollisions: التسمية الثانية تُزاح عن الأولى', () => {
  const rects = [
    { left: 0, top: 0, right: 40, bottom: 12 },
    { left: 10, top: 2, right: 50, bottom: 14 }
  ]
  const shifts = resolveLabelCollisions(rects)
  assert.notEqual(shifts[1], 0, 'التسمية المتداخلة حُرّكت')
  assert.equal(shifts[0], 0, 'الأولى (الأهمّية) لم تتحرك')
})

test('resolveLabelCollisions: المستطيلات المحجوزة لا تُغطّى', () => {
  const rects = [{ left: 10, top: 0, right: 50, bottom: 12 }]
  const reserved = [{ left: 0, top: 0, right: 60, bottom: 12 }]
  const shifts = resolveLabelCollisions(rects, { reserved, maxSteps: 6 })
  assert.notEqual(shifts[0], 0, 'التسمية ابتعدت عن المحجوز')
})

test('resolveLabelCollisions: الإزاحة محدودة بخطوة واحدة', () => {
  const rects = Array.from({ length: 12 }, () => ({ left: 0, top: 0, right: 40, bottom: 12 }))
  const shifts = resolveLabelCollisions(rects, { step: 11, maxSteps: 6 })
  const limit = 11 * 6
  for (const shift of shifts) {
    assert.ok(Math.abs(shift) <= limit, `الإزاحة ${shift} ضمن الحد`)
  }
})

// ── الاختبار الجذري: التسمية العربية لعلاقة اسمها في الشبكة عبارة إنجليزية ──
test('علاقة اسمها UPPER_SNAKE في المخطط تُعرض باسمها العربي في الشبكة', () => {
  registerOntology({
    edge_types: [
      { name: 'SUBORDINATE_TO', label_ar: 'يخضع لـ' },
      { name: 'PRESSURES', label_ar: 'يضغط على' }
    ],
    entity_types: [
      { name: 'HUMAN_RIGHTS_ACTIVIST', label_ar: 'منشط حقوق إنسان' }
    ]
  })

  // الشبكة تحمل العبارة الإنجليزية، والمخطط يحمل الاسم التقني
  assert.equal(relationTypeLabel('subordinate to'), 'يخضع لـ')
  assert.equal(relationTypeLabel('SUBORDINATE_TO'), 'يخضع لـ')
  assert.equal(relationTypeLabel('Subordinate_To'), 'يخضع لـ')
  assert.equal(relationTypeLabel('pressures'), 'يضغط على')

  // والعناصر كذلك
  assert.equal(entityTypeLabel('human rights activist'), 'منشط حقوق إنسان')
  assert.equal(entityTypeLabel('HUMAN_RIGHTS_ACTIVIST'), 'منشط حقوق إنسان')
})

test('العلاقة غير المعروفة تبقى بنصها الأصلي', () => {
  assert.equal(relationTypeLabel('SOME_UNKNOWN_TYPE'), 'SOME UNKNOWN TYPE')
})

test('القاموس الثابت ما زال يعمل', () => {
  assert.equal(relationTypeLabel('RESPONDS_TO'), 'يردّ على')
  assert.equal(relationTypeLabel('responds to'), 'يردّ على')
})
