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
 * The user may move a slider while the AI is still writing. Those newer values win over the answer,
 * as long as the parameter still exists and allows the value.
 */
export function keepNewerValues(asked: Recipe, now: Recipe, answer: Recipe): Recipe {
  let result = answer
  for (const parameter of now.parameters) {
    const before = asked.parameters.find((other) => other.id === parameter.id)
    const after = result.parameters.find((other) => other.id === parameter.id)
    if (!before || !after || before.value === parameter.value) continue
    if (parameter.value < after.min || parameter.value > after.max) continue
    result = withParameter(result, parameter.id, { value: parameter.value, source: parameter.source })
  }
  return result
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
