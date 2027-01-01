import type { BuildResult, ChecksResult, Recipe, RequirementRow } from '../src/api/schema.ts'
import { factorText, plain } from '../src/units.ts'

export interface ReportPart {
  id: string
  name: string
  description: string
  recipe: Recipe | null
  build: BuildResult
  checks: ChecksResult | null
}

const SIGNS: Record<RequirementRow['status'], string> = {
  met: '✓ Met',
  warning: '! Look at this',
  not_met: '✗ Not met',
  could_not_check: '? Could not check',
  checking: '… Not checked yet',
}

/** Text from a recipe must not change the structure of the page. */
const cell = (text: string) => text.replaceAll(/\s+/g, ' ').replaceAll(/[\\|<>*_`[\]]/g, (sign) => `\\${sign}`).trim()
const picture = (name: string, text: string, width: number) => `<img src="pictures/${name}" alt="${text}" width="${width}">`

/** docs/visual/REPORT.md: what every example part looks like and what was measured on it. */
export function reportPage(parts: ReportPart[], has: (picture: string) => boolean, withBefore: boolean): string {
  const lines = ['# What the example parts look like', '', 'Written by `npm run pictures` in `web/`. The pictures come from the same 3D view as in the app, and all', 'numbers were measured on the finished parts.', '']
  for (const { id, name, description, build, checks } of parts) {
    const title = cell(name)
    const show = (kind: string, text: string, width: number) => (has(`${id}-${kind}.webp`) ? picture(`${id}-${kind}.webp`, `${title}, ${text}`, width) : 'No picture')
    lines.push(`## ${title}`, '', ...(description ? [`> ${cell(description)}`, ''] : []))
    if (withBefore && has(`${id}-before.webp`)) lines.push('| Before | Now |', '| --- | --- |', `| ${show('before', 'before this change', 400)} | ${show('main', 'now', 400)} |`, '')
    else lines.push(show('main', 'the part', 480), '')
    lines.push('| Front | Right side | Top |', '| --- | --- | --- |', `| ${show('front', 'from the front', 270)} | ${show('side', 'from the right side', 270)} | ${show('top', 'from above', 270)} |`, '')
    const stress = checks?.stress
    const printing = checks?.printing
    lines.push(
      '| Stress | Bending | Print direction |',
      '| --- | --- | --- |',
      `| ${stress?.field ? show('stress', 'stress, darker means more', 270) : cell(stress?.reason ?? 'Not checked')} | ${stress?.field ? show('bending', 'bending, drawn larger than it is', 270) : ''} | ${printing?.chosen ? show('print', 'print direction', 270) : cell(printing?.reason ?? printing?.headline ?? 'Not checked')} |`,
      '',
    )
    const measured = build.measurements
    const facts = [
      measured && `${measured.size.map((value) => plain(value)).join(' x ')} mm`,
      build.weight_g !== null && `${plain(build.weight_g, 1)} g`,
      stress && `Strength: ${cell(stress.headline)}${stress.safety_factor === null ? '' : `, safety factor ${factorText(stress.safety_factor)}`}${stress.max_bending_mm === null ? '' : `, bends ${plain(stress.max_bending_mm, 2)} mm`}`,
      printing && `Printing: ${cell(printing.headline)}`,
    ]
    lines.push(...facts.filter(Boolean).map((fact) => `- ${fact}`), '')
    const rows = [...build.rows, ...(checks?.rows ?? [])]
    if (rows.length) lines.push('| Asked for | Got | Result |', '| --- | --- | --- |', ...rows.map((row) => `| ${cell(row.asked)} | ${cell(row.got)} | ${SIGNS[row.status]} |`), '')
  }
  return `${lines.join('\n').trimEnd()}\n`
}
