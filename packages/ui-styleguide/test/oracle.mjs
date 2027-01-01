// Run in the isolated reference directory. The expected styles, painted
// pairs and color channels come from the pinned TypeScript implementation.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import * as ui from './src/index.ts'
import { PAINTED_PAIRS, ratioFor } from './tests/paintedPairs.ts'

const paper = ui.themeRegistry.paper
const points = []
let seed = 32771
const draw = n => {
  seed = (Math.imul(1664525, seed) + 1013904223) >>> 0
  return seed % n
}
const hex = () => '#' + draw(0x1000000).toString(16).padStart(6, '0')
for (let i = 0; i < 2500; i++) points.push({ a: hex(), b: hex(), amount: draw(1001) / 1000 })
for (const a of ['#000', '#fff', '#aF1', '#aaa0', '#AAbbCCff', '#abcdef44', '#abcdefgg', 'blue', '']) {
  for (const amount of [-0.1, 0, 0.1, 0.5, 1, 1.1]) points.push({ a, b: '#111', amount })
}
const tokens = [
  '', 'snow', '#afe', '#ffff', '#ff00ff', '#00000012', '#none', '#fff ', 'rgba(.2,13,0,1)', 'RGB(1, 2, 3)',
  '1  2 3', '1 .2 33', '1. 2 3', '0px 1px 2px 3px 4px #000', '1px 1px -1px #789',
  'inset 0 0 #aaa', 'rgb(1 2 3)', 'rgb(1,2,3,)', '0 0 rgb(var(--shadow-rgb) / .1)',
  '0 0 0 #111, inset 0 1px rgba(0,0,0,.25)', '0 1em #fff', '0 0 var(--text)', '雪',
]
for (const space of [' ', '\t', '\n', '\u000b', '\u00a0', '\u2004', '\ufeff', '\u0085']) {
  for (const n of [1, 150, 151]) tokens.push('rgb(' + space.repeat(n) + '1,2,3)')
}
for (const value of Object.values(paper.dark)) {
  for (const more of ['', ' ', 'x', '.', ',', '0px']) {
    const at = draw(value.length + 1)
    tokens.push(value.slice(0, at) + more + value.slice(at))
  }
}
for (let i = 0; i < 500; i++) {
  const prefix = draw(2) ? 'inset ' : ''
  const lengths = Array.from({length: 1 + draw(5)}, () => (draw(30) - 15) + 'px').join(' ')
  const end = draw(2) ? hex() : 'rgb(var(--shadow-rgb) / .07)'
  tokens.push(prefix + lengths + ' ' + end)
}
const output = JSON.parse(execFileSync(process.argv[2], [], {
  input: JSON.stringify({points, tokens}), maxBuffer: 4 << 20, timeout: 45000,
}))
assert.deepEqual(output.paper, paper)
const css = [ui.themeCss(), ui.workflowUiPrimitiveCss, ui.workflowUiThemeCss, ui.workflowUiLayoutCss,
  ui.workflowUiStyles, ui.standaloneThemeCss(), ui.serializeThemeVariant(paper.light),
  ui.serializeThemeVariant(paper.dark, {fonts:true})]
css.forEach((expected,i) => assert.equal(output.css[i], expected, 'CSS mismatch at ' + i))
const branded = ui.standaloneThemeCss()
  .replace(ui.serializeThemeVariant(paper.light, {fonts:true}), ui.serializeThemeVariant(output.brand.light, {fonts:true}))
  .replaceAll(ui.serializeThemeVariant(paper.dark),ui.serializeThemeVariant(output.brand.dark))
assert.equal(output.css[8],branded,'standalone custom theme')
const result = fn => { try { return fn() } catch { return null } }
assert.equal(output.tokens.length, tokens.length)
for (const [i, token] of tokens.entries()) {
  const valid = result(() => ui.serializeThemeVariant({...paper.dark, shadow3:token})) !== null
  assert.equal(output.tokens[i],valid,JSON.stringify(token))
}
const near = (a,b,i) => assert.ok(a === b || (Number.isFinite(a) && Number.isFinite(b) && Math.abs(a-b)<1e-12), 'ratio at ' + i)
assert.equal(output.points.length, points.length)
for (const [i, {a,b,amount}] of points.entries()) {
  const row = output.points[i]
  assert.equal(row.hex,result(() => ui.mixColors(a,b,amount)),'hex at ' + i)
  const channels = result(() => ui.mixChannels(a,b,amount))
  const actual = row.channels && [row.channels.r, row.channels.g, row.channels.b]
  if (channels) channels.forEach((c,n) => near(actual[n],c,i))
  else assert.equal(actual,null)
  near(row.ratio,result(() => ui.contrastRatio(a,b)),i)
}
for (const palette of [paper,output.brand]) {
  for (const mode of ['light','dark']) {
    const ratios = PAINTED_PAIRS.map(pair => ratioFor(pair,palette[mode]))
    const min = Math.min(...ratios)
    assert.ok(min >= 4.5, palette.key + ' ' + mode + ' ' + PAINTED_PAIRS[ratios.indexOf(min)].label)
    console.log(palette.key,mode,ratios.length,'pairs',min.toFixed(4),'minimum')
  }
}
console.log('Matched',css.length,'sheets and declarations,',points.length,'channel cases and',tokens.length,'token decisions')
