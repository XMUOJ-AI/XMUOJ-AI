export const levels = Object.freeze({ weak: '优先复习', learning: '练习中', unknown: '待观察', mastered: '初步掌握' })

export function validMastery (value) {
  return value && Object.hasOwn(levels, value.level) && value.label === levels[value.level] &&
    Number.isInteger(value.problems) && value.problems >= 0 && value.problems <= 5 &&
    Number.isInteger(value.accepted) && value.accepted >= 0 && value.accepted <= value.problems
}

export function practiceRows (data, userId) {
  if (!data || String(data.student_id) !== String(userId) || !Array.isArray(data.knowledge_states) ||
    data.knowledge_states.length > 100 || !data.knowledge_states.every(row => row?.name && /^[a-z][a-z0-9_]{0,63}$/.test(row.knowledge_code || '') &&
      validMastery(row.mastery) && row.mastery_level === row.mastery.level)) {
    throw new Error('掌握度记录与当前账号不符或内容不完整，请重新加载。')
  }
  const priority = Object.keys(levels)
  return data.knowledge_states.filter(row => row.mastery.problems > 0)
    .sort((a, b) => priority.indexOf(a.mastery.level) - priority.indexOf(b.mastery.level))
}
