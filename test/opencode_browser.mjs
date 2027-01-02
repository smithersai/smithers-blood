// Optional regression for recorded OpenCode reports. It opens only
// the locally rendered pages and requires a preinstalled Playwright browser.
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const require = createRequire(import.meta.url)
const { chromium } = require('playwright')
const [bun, blood, ...audits] = process.argv.slice(2)
const start = audits.indexOf('--profiles')
const profiles = start < 0 ? [] : audits.splice(start).slice(1)
if (start >= 0 && !profiles.length) throw new Error('Expected HTML profiles with matching JSON files')
if (!bun || !blood) throw new Error('Expected rendered #77775 and #77922 HTML files')
const browser = await chromium.launch({
  headless: true,
  executablePath: process.env.CHROME_BIN || undefined,
  args: ['--disable-background-networking', '--disable-sync', '--disable-component-update', '--no-first-run'],
})
try {
  const context = await browser.newContext({ offline: true, reducedMotion: 'reduce', acceptDownloads: true })
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  page.on('request', r => { if (!/^(file|data|blob):/.test(r.url())) errors.push(r.url()) })
  page.on('console', msg => { if (msg.type() === 'error') errors.push(msg.text()) })
  page.setDefaultTimeout(5000)
  const widths = [1440, 1280, 1024, 1001, 961, 800, 781, 768, 700, 681, 680, 512, 481, 480, 430, 421, 420, 400, 390, 386, 375, 360, 320]
  const text = selector => page.locator(selector).textContent()
  const click = selector => page.locator(selector).click()
  async function exportView() {
    const [download] = await Promise.all([
      page.waitForEvent('download', { timeout: 90000 }),
      page.locator('#export').click({ timeout: 90000 }),
    ])
    return JSON.parse(await readFile(await download.path(), 'utf8'))
  }
  async function checkLayout(file, heading, action = 'related') {
    await page.goto(pathToFileURL(resolve(file)).href)
    await page.evaluate(() => document.fonts.ready)
    assert.deepEqual(await page.evaluate(() => [...document.querySelectorAll('use')]
      .map(use => use.getAttribute('href')).filter(href => !href?.startsWith('#') ||
        document.getElementById(href.slice(1))?.localName !== 'symbol')), [], 'Missing local icon in ' + file)
    for (const width of widths) {
      await page.setViewportSize({ width, height: 900 })
      await page.locator('#' + action).focus()
      await page.keyboard.press('Enter')
      assert.match(await text('#title'), heading)
      const spill = await page.evaluate(() => [document.documentElement, ...document.querySelectorAll(
        '.panel,.hero,.verdict,.impact,#legend,.top,.controls,#tabs,.row,.filters,.table,.search,#count,.test,.numbers,.intro,dialog,article,dl,.group,.group button,.filterToken'
      )].filter(node => node.scrollWidth > node.clientWidth + 1).map(node => node.id || node.className || node.tagName))
      assert.deepEqual(spill, [], 'Overflow at ' + width + 'px in ' + spill.join(', '))
      await page.keyboard.press('Escape')
      assert.equal(await page.evaluate(() => document.activeElement.id), action)
    }
    await click('#' + action)
    await page.getByRole('button', { name: 'Close', exact: true }).click()
    assert.equal(await page.locator('dialog').isVisible(), false)
    assert.equal(await page.evaluate(() => document.activeElement.id), action)
    await page.setViewportSize({ width: 1280, height: 900 })
  }
  await checkLayout(bun, /cutoff/)
  assert.equal(await text('#count'), '5 / 1320')
  await click('#related')
  const controls = page.locator('.trial-controls button')
  await controls.nth(1).click()
  assert.match(await text('article'), /5 → 6/)
  assert.match(await text('article'), /video-restart.test.ts/)
  await controls.nth(2).click()
  await controls.first().click()
  assert.match(await text('article'), /5 → 4/)
  assert.match(await text('article'), /session-project-fallback.test.ts/)
  await page.keyboard.press('Escape')
  const selected = await exportView()
  assert.equal(selected.files.length, 5)
  assert.ok(selected.files.every(file => file.run && file.batch.code === 0))
  await click('#tabs [data-key="predicted-skip"]')
  assert.equal(await text('#page-count'), '1–12 of 1315 files')
  await page.locator('.row').first().click()
  assert.match(await text('article'), /--include-excluded/)
  await page.keyboard.press('Escape')
  await checkLayout(blood, /media_provider_preset/)
  assert.equal(await text('#count'), '465 / 465')
  assert.equal(await page.locator('#matrix .edited').count(), 20)
  await click('#tabs [data-key="reachable"]')
  assert.equal(await page.locator('.row').count(), 1)
  const related = await exportView()
  assert.equal(related.count, 1)
  assert.equal(related.tests[0].distance, 1)
  await click('.row')
  const query = await page.locator('textarea').inputValue()
  assert.equal(query, 'return await tools.ci.test({target:' + JSON.stringify(related.tests[0].target) + '})')
  await page.keyboard.press('Escape')
  await click('#legend [data-key="edited"]')
  await click('#next')
  assert.equal(await text('#page-count'), '13–20 of 20 tests')
  await page.keyboard.press('/')
  await page.keyboard.type('no__match')
  assert.ok(await page.locator('#clear').isVisible())
  await click('#clear')
  assert.equal(await text('#page-count'), '1–12 of 465 tests')
  for (const file of audits) {
    await checkLayout(file, /31 packages/)
    const { coverage: c } = JSON.parse(await text('#data'))
    assert.equal(c.total, 1320)
    assert.equal(c.selected, 5)
    assert.equal(c.selected + c.audited + c.remaining, c.total)
    const covered = (c.total - c.remaining).toLocaleString('en-US')
    assert.equal(await text('#count'), covered + ' / 1,320')
    assert.equal(await page.locator('#matrix .audited').count(), c.audited)
    assert.equal(await page.locator('#matrix .pending').count(), c.remaining)
    await click('#details')
    assert.equal(await page.locator('#body .attempt').count(), c.failedBatches)
    assert.match(await text('article'), /Safe headNone/)
    await page.keyboard.press('Escape')
    await click('#tabs [data-key="audited"]')
    assert.equal(await page.locator('#matrix :not(.muted)').count(), c.audited)
    if (c.auditFailed) {
      await page.locator('#scope').selectOption('failed')
      const failed = await exportView()
      const names = new Set(c.batches.filter(b => b.exitCode && b.phase === 'audit')
        .flatMap(b => b.files.map(f => b.project + '/' + f.slice(2))))
      assert.equal(failed.count, names.size)
      assert.deepEqual(new Set(failed.files.map(f => f.file)), names)
      for (const f of failed.files) {
        assert.equal(f.status, 'failed')
        const attempts = c.batches.filter(b => b.project === f.project && b.files.includes('./' + f.file.slice(f.project.length + 1)))
        assert.deepEqual(f.attempts, attempts.map(({ files, ...batch }) => ({ ...batch, batchSize: files.length })))
      }
      await page.locator('.row').first().click()
      assert.equal(await page.locator('#body .attempt').count(), failed.files[0].attempts.filter(a => a.exitCode).length)
      const command = await page.getByLabel('Audit command').inputValue()
      const query = await page.getByLabel('Code Mode query').inputValue()
      assert.equal(query, 'return await tools.ci.history({file:' + JSON.stringify(failed.files[0].file) + '})')
      assert.ok(command.includes('--base ' + c.base + ' --at-ms ' + c.scoredAtMs))
      assert.ok(command.endsWith('--targets ' + failed.files[0].project + ' --run --audit'))
      await page.keyboard.press('Escape')
    }
    await click('#related')
    const project = await page.locator('.group code').first().textContent()
    await page.locator('.group button').first().click()
    assert.equal(await text('#package-filter code'), project)
    const pkg = await exportView()
    assert.ok(pkg.files.every(f => f.project === project))
    assert.equal(pkg.count, c.projects.find(p => p.project === project).total)
    await click('#package-filter button')
    assert.equal(await page.evaluate(() => document.activeElement.id), 'q')
    await page.locator('#guide').focus()
    await page.keyboard.press('/')
    await page.keyboard.type('packages/client/')
    assert.equal(await page.locator('#q').inputValue(), 'packages/client/')
    assert.ok(await page.locator('#export').isEnabled())
    const client = await exportView()
    assert.equal(client.count, c.projects.find(p => p.project === 'packages/client').total)
    assert.ok(client.files.every(f => f.project === 'packages/client'))
    await click('#guide')
    assert.match(await text('#title'), /counts/)
    await page.keyboard.press('Escape')
  }
  // Compare each scoped page against its original plan, independently of
  // the renderer projection. Legacy same-head reports must stay unrecorded.
  for (const file of profiles) {
    assert.ok(file.endsWith('.html'))
    const raw = JSON.parse(await readFile(file.slice(0, -5) + '.json', 'utf8'))
    const { packageLockSha256: lock, providerCatalog: catalog, native, base } = raw.opencode
    const { files, candidates } = raw.evidence.change
    await checkLayout(file, native ? /^Run details$/ : /^Plan details$/, 'details')
    const { suite } = JSON.parse(await text('#data'))
    assert.equal(suite.packageLockSha256, lock)
    assert.deepEqual(suite.providerCatalog, catalog)
    const byId = new Map(candidates.map(c => [c.target, c]))
    const expected = raw.decisions.map(({target}) => {
      const {graphDistance: d, mandatory} = byId.get(target)
      const reason = !base ? 'full-package' : !d ? 'edited' : d > 0 ? 'reachable' : mandatory ? 'conservative' : 'retained'
      return {target, reason}
    })
    assert.deepEqual(suite.tests.map(({target, reason}) => ({target, reason})), expected)
    for (const trigger of ['#details', '#files']) {
      await click(trigger)
      const rows = await page.locator('article dt').evaluateAll(values =>
        Object.fromEntries(values.map(dt => [dt.textContent, dt.nextElementSibling.textContent])))
      assert.equal(rows.Profile, lock ? 'AI library with http.Client' : 'AI library')
      assert.equal(rows['Lock SHA-256'], lock)
      assert.equal(rows.Catalog, catalog?.root ?? (lock ? 'Not recorded' : undefined))
      assert.equal(rows['Catalog SHA-256'], catalog?.sha256)
      assert.equal(rows['Git tree'], catalog?.tree)
      if (trigger === '#files') assert.deepEqual(await page.locator('article li').allTextContents(), files)
      assert.doesNotMatch(await text('article'), /leaves out .*HTTP tests/)
      await page.keyboard.press('Escape')
    }
    const required = expected.filter(t => t.reason === 'conservative')
    if (required.length) {
      assert.equal(await text('#legend [data-key="conservative"]'), 'Conservative' + required.length)
      await click('#legend [data-key="conservative"]')
      await page.locator('.row').first().click()
      assert.match(await text('article'), /MandatoryYes/)
      if (files.some(s => ['package.blood', 'package.lock'].includes(s))) {
        assert.match(await text('article'), /Package metadata changed/)
      }
      await page.keyboard.press('Escape')
    }
    const extract = await exportView()
    assert.equal(extract.packageLockSha256, lock)
    assert.deepEqual(extract.providerCatalog, catalog)
    assert.deepEqual(extract.tests.map(t => t.target), (required.length ? required : expected).map(t => t.target))
  }
  assert.deepEqual(errors, [])
  console.log(2 + audits.length + profiles.length, 'OpenCode reports passed at', widths.length, 'widths with no external requests')
} finally {
  await browser.close()
}
