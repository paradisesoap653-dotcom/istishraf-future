// أدوات عرض تسميات الشبكة — دوال خالصة (بلا DOM) يمكن اختبارها وحدها.
//
// المشكلة التي تحلّها:
//   1) قصّ النص بعدد محارف ثابت كان يضع علامة الحذف في الطرف الخطأ داخل
//      صفحة عربية (RTL) فيظهر «…Human R» بدل «Human Ri…».
//   2) التسميات كانت تتداخل فوق بعضها (علاقة فوق اسم عقدة، علاقة فوق أخرى)
//      لأن موضعها هو midpoint المنحنى فقط، بلا أي حساب لتفادي التداخل.

const RTL_PATTERN = /[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]/

/** هل النص عربي (أي يبدأ من اليمين لليسار)؟ */
export function isRtlText(text) {
  return RTL_PATTERN.test(String(text || ''))
}

/**
 * يقصّ النص إلى عرض محدّد بالبكسل مع وضع علامة الحذف في طرفه المنطقي.
 *
 * measure: (نص) => عرض النص بالبكسل — نمرّر getComputedTextLength من المتصفح.
 * تُعيد النص المقصوص. إن كان العرض المجهول (0) نُبقي النص كاملًا.
 */
export function truncateByWidth(measure, fullText, maxWidth) {
  const text = String(fullText || '')
  if (!text) return ''
  if (!Number.isFinite(maxWidth) || maxWidth <= 0) return text
  if (measure(text) <= maxWidth) return text

  // بحث ثنائي على أطول بادئة تتّسع في العرض المتاح.
  let low = 0
  let high = text.length - 1
  while (low < high) {
    const mid = Math.ceil((low + high) / 2)
    const candidate = text.slice(0, mid).trimEnd() + '…'
    if (measure(candidate) <= maxWidth) low = mid
    else high = mid - 1
  }
  return text.slice(0, low).trimEnd() + '…'
}

/** هل يتقاطع مستطيلان؟ (padding للعامل المشترك في الصورة) */
export function rectsOverlap(a, b, pad = 1) {
  return !(
    a.right + pad < b.left ||
    b.right + pad < a.left ||
    a.bottom + pad < b.top ||
    b.bottom + pad < a.top
  )
}

/**
 * يزيح التميات رأسيًا حتى لا تتداخل مع تسميات محجوزة أو مع تسميات سبق
 * معالجتها. الإزاحة رأسية فقط (تبقى التسمية على حافتها)، والحد الأقصى محدود
 * حتى لا تبتعد التسمية كثيرًا عن حافتها.
 *
 * rects: [{ left, top, right, bottom }]
 * reserved: مستطيلات محجوزة (مثل تسميات العقد) يجب ألا تلامسها.
 * يُعيد مصفوفة إزاحات رأسية (dy) بنفس ترتيب المدخلات.
 */
export function resolveLabelCollisions(
  rects,
  { step = 11, maxSteps = 6, reserved = [] } = {}
) {
  const placed = reserved.slice()
  const shifts = []

  for (const rect of rects) {
    let dy = 0
    for (let attempt = 0; attempt <= maxSteps; attempt++) {
      const shifted = { ...rect, top: rect.top + dy, bottom: rect.bottom + dy }
      const clash = placed.some((other) => rectsOverlap(other, shifted))
      if (!clash) break
      // تناوب: أعلى، ثم أسفل، ثم أعلى أبعد…
      const ring = Math.ceil(attempt / 2) * step
      dy = attempt % 2 === 0 ? -ring : ring
    }
    placed.push({ ...rect, top: rect.top + dy, bottom: rect.bottom + dy })
    shifts.push(dy)
  }

  return shifts
}
