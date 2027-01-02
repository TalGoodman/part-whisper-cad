import type { Recipe } from '../../src/api/schema.ts'
import { loadExamples } from '../../mock/answers.ts'

export const examples = loadExamples()

export const example = (id: string) => {
  const found = examples.find((other) => other.info.id === id)
  if (!found) throw new Error(`No example ${id}`)
  return structuredClone(found)
}

export const bracket = (): Recipe => example('wall_bracket').recipe
export const valueOf = (recipe: Recipe | null, id: string) => recipe?.parameters.find((parameter) => parameter.id === id)?.value
