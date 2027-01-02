// Exercise the offline comparison for the recorded OpenCode #77775 parent and merge.
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const { chromium } = createRequire(import.meta.url)('playwright')
const [html, json] = process.argv.slice(2)
if (!html || !json) throw new Error('Pass the rendered comparison page and its CLI comparison JSON')
const file = pathToFileURL(resolve(html)).href
const comparison = JSON.parse(await readFile(json, 'utf8'))
assert.equal(comparison.safeHead, null)
assert.equal(comparison.merge.falseGreen, true)
const browser = await chromium.launch({
  headless: true,
  executablePath: process.env.CHROME_BIN,
  args: ['--disable-background-networking', '--disable-sync', '--disable-component-update', '--no-first-run'],
})
const errors = []
async function open(javaScriptEnabled) {
  const page = await browser.newPage({ offline: true, javaScriptEnabled, reducedMotion: 'reduce', acceptDownloads: true })
  page.on('pageerror', e => errors.push(e.message))
  page.on('request', r => { if (!/^(file|data|blob):/.test(r.url())) errors.push(r.url()) })
  page.on('console', msg => { if (msg.type() === 'error') errors.push(msg.text()) })
  page.setDefaultTimeout(8000)
  await page.goto(file)
  assert.equal(await page.locator('.run').count(), 32)
  assert.equal(await page.locator('.paths li').count(), 1320)
  assert.equal(await page.locator('.lead h2').textContent(), '42 failures')
  assert.match(await page.locator('footer').textContent(), /No safe head/)
  assert.deepEqual(JSON.parse(await page.locator('#comparison').textContent()), comparison)
  return page
}
try {
  const staticPage = await open(false)
  assert.equal(await staticPage.locator('#actions').isVisible(), false)
  await staticPage.locator('#notes > summary').click()
  assert.match(await staticPage.locator('.notes').innerText(), /671,656/)
  await staticPage.locator('.run > summary').first().click()
  await staticPage.locator('.run[open] .paths > summary').click()
  assert.ok(await staticPage.locator('.run[open] .paths code').first().isVisible())
  await staticPage.close()
  const page = await open(true)
  const widths = [1440, 1280, 1024, 1001, 1000, 864, 801, 800, 768, 700, 641, 640, 540, 480, 430, 390, 375, 371, 370, 360, 320]
  const click = selector => page.locator(selector).click()
  const text = selector => page.locator(selector).textContent()
  for (const colorScheme of ['light', 'dark']) {
    await page.emulateMedia({ colorScheme })
    for (const width of widths) {
      await page.setViewportSize({ width, height: 900 })
      await page.locator('#details').focus()
      await page.keyboard.press('Enter')
      assert.equal(await page.locator('dialog').isVisible(), true)
      const spill = await page.evaluate(() => [document.documentElement, ...document.querySelectorAll(
        '.panel,.intro,.plot,.stats,.verdict,.lead,.key,.track,.rows,.run,.run>summary,dialog,.notes,.filters,#actions,.tablefoot'
      )].filter(n => n.scrollWidth > n.clientWidth + 1).map(n => n.id || n.className || n.tagName))
      assert.deepEqual(spill, [], 'Overflow at ' + width + 'px in ' + spill.join(', '))
      await page.keyboard.press('Escape')
      assert.equal(await page.evaluate(() => document.activeElement.id), 'details')
    }
  }
  // Escape can still work when an SVG symbol intercepts the button handler.
  await click('#details')
  await page.getByRole('button', { name: 'Close', exact: true }).click()
  assert.equal(await page.locator('dialog').isVisible(), false, 'Close must dismiss the comparison')
  assert.equal(await page.evaluate(() => document.activeElement.id), 'details')
  assert.equal(await page.locator('#close').count(), 1)
  await click('[data-filter="failed"]')
  assert.equal(await text('#visible'), '6 of 32 batches')
  await click('[data-filter="changed"]')
  assert.equal(await text('#visible'), '0 of 32 batches')
  await click('#zero button')
  assert.equal(await text('#visible'), '32 of 32 batches')
  await page.keyboard.press('Tab')
  await page.keyboard.press('/')
  assert.equal(await page.evaluate(() => document.activeElement.id), 'find')
  await page.keyboard.insertText('test/PLUGIN/warming.test.ts')
  assert.equal(await text('#visible'), '1 of 32 batches')
  assert.equal(await page.locator('.paths li:visible').count(), 1)
  assert.match(await text('.paths li:visible'), /warming.test.ts/)
  await page.keyboard.press('Escape')
  assert.equal(await page.locator('.run[open]').count(), 0)
  await page.locator('#find').fill('packages/core/test/plugin/warming.test.ts')
  assert.equal(await text('#visible'), '1 of 32 batches')
  const [download] = await Promise.all([page.waitForEvent('download', { timeout: 90000 }), click('#export')])
  assert.deepEqual(JSON.parse(await readFile(await download.path(), 'utf8')), comparison)
  assert.deepEqual(errors, [])
  console.log('Comparison verified offline at ' + widths.length + ' widths in both themes, plus static HTML and JSON export')
} finally {
  await browser.close()
}
