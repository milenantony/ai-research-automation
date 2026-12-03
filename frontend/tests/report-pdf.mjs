import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { chromium } from 'playwright'
import { createServer } from 'vite'

const [fixturePath, pdfPath] = process.argv.slice(2)
const responses = JSON.parse(await readFile(fixturePath, 'utf8'))
const [job] = responses['/research-jobs']
const papersPath = `/research-jobs/${job.id}/papers`
responses[`/research-jobs/${job.id}/reports/review`] ??= {
  revision: job.id, status: 'pending_review', note: null,
}
const retriedPaper = responses[papersPath].find((paper) => paper.pdf_ingestion_status === 'ready')
assert.ok(retriedPaper)
retriedPaper.pdf_ingestion_status = 'unavailable'
const server = await createServer({ server: { host: '127.0.0.1', port: 0, proxy: {} } })
await server.listen()

let browser
try {
  browser = await chromium.launch({ executablePath: process.env.PAPERX_CHROMIUM_PATH })
  const page = await browser.newPage()
  await page.route(/\/(?:research-jobs|auth\/session)(?:\/|\?|$)/, (route) => {
    const resource = new URL(route.request().url()).pathname
    if (resource === `${papersPath}/${retriedPaper.id}/pdf:retry` && route.request().method() === 'POST') {
      retriedPaper.pdf_ingestion_status = 'ready'
      return route.fulfill({ json: retriedPaper })
    }
    return route.fulfill({ status: resource in responses ? 200 : 404, json: responses[resource] ?? {} })
  })
  await page.addInitScript(() => {
    window.print = () => { window.printRequested = true }
  })
  await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/#/workspace/jobs/${job.id}`)
  const report = page.locator('.printable-report')
  await page.getByText('PDF text unavailable · Abstract fallback', { exact: true }).waitFor()
  await page.getByRole('button', { name: 'Retry PDF' }).click()
  await page.getByText('Full text ready', { exact: true }).waitFor()
  const sourcePage = 'https://arxiv.org/pdf/1706.03762#page=7'
  const jobCitation = page.locator('.gap-citations').getByRole('link', { name: 'PDF page 7' }).first()
  await jobCitation.waitFor()
  assert.equal(await jobCitation.getAttribute('href'), sourcePage)
  assert.equal(await jobCitation.getAttribute('target'), '_blank')

  // Intercept the external request to verify the source link opens in a new tab.
  await page.context().route('https://arxiv.org/pdf/**', (route) => route.fulfill({ body: 'PDF source' }))
  const popupPromise = page.waitForEvent('popup')
  await jobCitation.click()
  const popup = await popupPromise
  await popup.waitForURL(sourcePage)
  await popup.close()
  assert.equal(await report.count(), 0)
  await page.getByRole('link', { name: 'View saved report' }).click()
  await page.waitForURL(`**/#/workspace/jobs/${job.id}/report`)
  await report.getByRole('heading', { name: 'Research report', exact: true }).waitFor()
  assert.equal(await page.getByRole('heading', { name: /^Saved papers/ }).count(), 0)
  assert.equal(await page.getByRole('button', { name: 'Find papers' }).count(), 0)
  const methods = report.getByRole('table')
  const reportCitation = methods.getByRole('link', { name: 'PDF page 7' })
  await report.getByRole('heading', { name: 'Literature review' }).waitFor()
  await report.getByRole('heading', { name: 'Methods comparison' }).waitFor()
  await methods.getByRole('cell', { name: 'Satellite imagery model' }).waitFor()
  await methods.getByRole('cell', { name: 'Battery storage model' }).waitFor()
  assert.equal(await methods.locator('tbody tr').count(), 2)
  await report.getByText('solar forecasts from satellite imagery', { exact: true }).first().waitFor()
  await page.reload()
  await report.getByRole('heading', { name: 'Research report', exact: true }).waitFor()
  assert.equal(await page.getByRole('heading', { name: /^Saved papers/ }).count(), 0)
  await report.getByText('solar forecasts from satellite imagery', { exact: true }).first().waitFor()
  assert.equal(await reportCitation.getAttribute('href'), sourcePage)
  assert.equal(await report.getByText('Rejected control gap.', { exact: false }).count(), 0)
  await page.getByRole('button', { name: 'Approve report' }).waitFor()
  await report.getByRole('button', { name: 'Save report as PDF' }).click()
  assert.equal(await page.evaluate(() => window.printRequested), true)
  await page.pdf({ path: pdfPath, preferCSSPageSize: true })
} finally {
  await browser?.close()
  await server.close()
}
