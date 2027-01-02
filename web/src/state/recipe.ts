import type { Parameter, Recipe } from '../api/schema.ts'

/** Same for two recipes that give the same part and the same checks. Names and notes don't count. */
export function partKey(recipe: Recipe): string {
  return JSON.stringify({ ...recipe, name: '', summary: '', assumptions: [] })
}

export function withParameter(recipe: Recipe, id: string, change: Partial<Parameter>): Recipe {
  return {
    ...recipe,
    parameters: recipe.parameters.map((parameter) => (parameter.id === id ? { ...parameter, ...change } : parameter)),
  }
}

/**
 * The user may move or lock a slider while the AI is still writing. What they did last wins over the
 * answer, as long as the parameter still exists. A value of the user also widens the range. A new
 * name stays too.
 */
export function keepNewerValues(asked: Recipe, now: Recipe, answer: Recipe): Recipe {
  let result = now.name === asked.name ? answer : { ...answer, name: now.name }
  for (const { id, value, source } of now.parameters) {
    const before = asked.parameters.find((other) => other.id === id)
    const after = result.parameters.find((other) => other.id === id)
    if (!before || !after || (before.value === value && before.source === source)) continue
    const fits = value >= after.min && value <= after.max
    if (!fits && source !== 'user') continue
    result = withParameter(result, id, { value, source, min: Math.min(after.min, value), max: Math.max(after.max, value) })
  }
  return result
}

/** True when two recipes differ in the values of their sliders at most, not in their features. */
export function sameFeatures(one: Recipe, other: Recipe): boolean {
  const features = (recipe: Recipe) =>
    partKey({ ...recipe, parameters: recipe.parameters.map((parameter) => ({ ...parameter, value: 0, source: 'assumed', min: 0, max: 0 })) })
  return features(one) === features(other)
}

/** Ids of parameters that are new or have another value. */
export function changedParameters(before: Recipe, after: Recipe): string[] {
  return after.parameters
    .filter((parameter) => before.parameters.find((other) => other.id === parameter.id)?.value !== parameter.value)
    .map((parameter) => parameter.id)
}

export function groups(recipe: Recipe): [string, Parameter[]][] {
  const found = new Map<string, Parameter[]>()
  for (const parameter of recipe.parameters) {
    const group = found.get(parameter.group)
    if (group) group.push(parameter)
    else found.set(parameter.group, [parameter])
  }
  return [...found]
}
