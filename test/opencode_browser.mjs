// Optional regression for the two recorded OpenCode merges. It opens only
// the locally rendered pages and requires a preinstalled Playwright browser.
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const require = createRequire(import.meta.url)
const { chromium } = require('playwright')
const [bun, blood] = process.argv.slice(2)
if (!bun || !blood) throw new Error('Expected rendered #77775 and #77922 HTML files')
const browser = await chromium.launch({
  headless: true,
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
  const widths = [1440, 1280, 1024, 1001, 961, 800, 781, 768, 700, 681, 680, 512, 481, 480, 430, 400, 390, 386, 375, 360, 320]
  const text = selector => page.locator(selector).textContent()
  const click = selector => page.locator(selector).click()
  async function exportView() {
    const [download] = await Promise.all([
      page.waitForEvent('download', { timeout: 90000 }),
      page.locator('#export').click({ timeout: 90000 }),
    ])
    return JSON.parse(await readFile(await download.path(), 'utf8'))
  }
  async function checkLayout(file, heading) {
    await page.goto(pathToFileURL(resolve(file)).href)
    await page.evaluate(() => document.fonts.ready)
    for (const width of widths) {
      await page.setViewportSize({ width, height: 900 })
      await page.locator('#related').focus()
      await page.keyboard.press('Enter')
      assert.match(await text('#title'), heading)
      const spill = await page.evaluate(() => [document.documentElement, ...document.querySelectorAll(
        '.panel,.hero,.verdict,.impact,#legend,.top,.controls,#tabs,.row,.filters,.table,.search,#count,.test,.numbers,.intro,dialog,article,dl'
      )].filter(node => node.scrollWidth > node.clientWidth + 1).map(node => node.id || node.className || node.tagName))
      assert.deepEqual(spill, [], 'Overflow at ' + width + 'px in ' + spill.join(', '))
      await page.keyboard.press('Escape')
      assert.equal(await page.evaluate(() => document.activeElement.id), 'related')
    }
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
  assert.deepEqual(errors, [])
  console.log('Both OpenCode reports passed at', widths.length, 'widths with no external requests')
} finally {
  await browser.close()
}
