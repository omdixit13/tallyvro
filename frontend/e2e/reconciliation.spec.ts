import { expect, test } from '@playwright/test';
import { mkdir, readFile } from 'node:fs/promises';
import { join } from 'node:path';

const screenshotDirectory = process.env.TALLYVRO_SCREENSHOT_DIR;

test('follows historical reconciliation evidence through the workspace', async ({ page }) => {
  const pageErrors: string[] = [];
  page.on('pageerror', error => pageErrors.push(error.message));
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  if (screenshotDirectory) {
    await mkdir(screenshotDirectory, { recursive: true });
    await page.screenshot({ path: join(screenshotDirectory, 'login.png'), animations: 'disabled' });
  }
  await page.getByRole('button', { name: 'Sign in to synthetic demo' }).click();
  await expect(page.getByText('SYNTHETIC DEMO', {exact: true})).toBeVisible();
  await page.getByRole('button', { name: 'Load initial demo' }).click();
  await expect(page.getByText('Initial demo snapshot loaded.', {exact: true})).toBeVisible();
  const snapshotSelect = page.getByRole('combobox', {name: 'Snapshot', exact: true});
  const initialSnapshot = await snapshotSelect.inputValue();
  await page.getByRole('button', { name: 'S104', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Payout S104' })).toBeVisible();
  await expect(page.getByText('1,00,000 − 5,000 − 2,000 = 93,000')).toBeVisible();
  await expect(page.getByText('93,000 − 92,500 = 500')).toBeVisible();
  await page.getByRole('button', {name: 'Close source drawer'}).waitFor({state: 'hidden'});
  const firstSource = page.getByRole('table').getByRole('button').first();
  await firstSource.click();
  await expect(page.getByRole('dialog')).toContainText('Original CSV fields');
  await expect(page.getByRole('dialog')).toContainText('Logical CSV record');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);

  await page.getByRole('button', { name: 'Why does S104 show a difference?' }).click();
  await page.getByRole('button', { name: 'Ask question' }).click();
  await expect(page.locator('.answer')).toContainText(/unexplained/i);
  const downloading = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Export evidence', exact: true }).click();
  const exported = await downloading;
  const filename = await exported.path();
  const report = await readFile(filename!, 'utf8');
  expect(report).toMatch(/S104/);
  expect(report).toMatch(/events.csv/);
  expect(report).toMatch(/SYNTHETIC_DEMO/);
  if (screenshotDirectory) await page.screenshot({ path: join(screenshotDirectory, 'payout-s104.png'), animations: 'disabled', fullPage: true });

  await page.getByRole('button', { name: 'Overview', exact: true }).click();
  await page.getByRole('button', { name: 'Load adjustment', exact: true }).click();
  await expect(page.getByText(/Adjustment snapshot loaded/)).toBeVisible();
  await page.getByRole('button', { name: 'S104', exact: true }).click();
  await expect(page.getByText('93,000 − 92,500 = 500')).toHaveCount(0);
  await expect(page.getByText('1,00,000 − 5,000 − 2,000 − 500 = 92,500')).toBeVisible();
  await expect(page.getByText('92,500 − 92,500 = 0')).toBeVisible();
  await snapshotSelect.selectOption(initialSnapshot);
  await expect(page.getByText('93,000 − 92,500 = 500')).toBeVisible();

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole('heading', { name: 'Payout S104' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  if (screenshotDirectory) await page.screenshot({ path: join(screenshotDirectory, 'payout-s104-mobile.png'), animations: 'disabled', fullPage: true });

  await page.getByLabel('Your question').fill('Does the uploaded demo policy explain this fee?');
  await page.getByRole('button', {name: 'Ask question'}).click();
  await expect(page.locator('.answer')).toContainText(/fictional demo policy/i);
  await page.getByRole('button', {name: /Fictional demo payout policy/}).first().click();
  await expect(page.getByRole('dialog').locator('blockquote')).toContainText(/processing fees/i);
  await page.getByRole('button', {name: 'Close source drawer'}).click();

  await page.reload();
  await expect(page.getByRole('heading', { name: 'Payouts', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'S104', exact: true }).click();
  await expect(page.getByText('92,500 − 92,500 = 0')).toBeVisible();
  expect(pageErrors).toEqual([]);
});

test('stages three CSVs and records a reviewer decision', async ({page}) => {
  const ref = 'UI-' + Date.now().toString(36);
  await page.goto('/');
  await page.getByRole('button', {name: 'Sign in to synthetic demo'}).click();
  await page.getByRole('button', {name: 'Manage merchants'}).click();
  await page.getByRole('button', {name: 'Add merchant'}).click();
  await page.getByLabel('Merchant reference').fill(ref);
  await page.getByLabel('Merchant name').fill(ref);
  await page.getByRole('combobox', {name: 'Data classification'}).selectOption('TEST_MODE');
  await page.getByRole('button', {name: 'Create merchant'}).click();
  await expect(page.getByText('TEST MODE', {exact: true})).toBeVisible();
  await page.getByRole('button', {name: 'Imports', exact: true}).click();

  for (const [source, name, header, row] of [
    ['orders', 'orders.csv', 'merchant_ref,order_id,ordered_at,amount_minor,currency,status', `${ref},0001,2026-11-04T04:00:00Z,5000,INR,PAID`],
    ['events', 'events.csv', 'merchant_ref,event_id,event_type,payment_id,order_id,related_event_id,payout_id,occurred_at,amount_minor,currency', `${ref},EV001,CAPTURE,PM01,0001,,P101,2026-11-04T04:01:00Z,5000,INR`],
    ['bank', 'bank.csv', 'merchant_ref,bank_entry_id,booked_at,amount_minor,currency,payout_reference,bank_reference', `${ref},BK01,2026-11-04T04:05:00Z,4900,INR,P101,bank-ref-1`],
  ]) {
    await page.getByRole('combobox', {name: 'Source type'}).selectOption(source);
    await page.getByLabel('CSV file').setInputFiles({name, mimeType: 'text/csv', buffer: Buffer.from(header + '\n' + row + '\n')});
    await page.getByRole('button', {name: 'Stage CSV', exact: true}).click();
    const rowLocator = page.getByRole('row').filter({has: page.getByRole('button', {name, exact:true})});
    await expect(rowLocator).toContainText('Staged', {timeout: 15000});
    await rowLocator.getByRole('checkbox').check();
  }
  await page.getByRole('button', {name:'orders.csv', exact: true}).click();
  await expect(page.getByRole('dialog')).toContainText('Record 2');
  await page.keyboard.press('Escape');
  await page.getByLabel('Snapshot name').fill('Browser settlement fixture');
  await page.getByRole('button', {name: 'Publish snapshot (3 files)'}).click();
  await expect(page.getByText(/Snapshot published\. Open the overview/)).toBeVisible();
  await page.getByRole('button', {name: 'Overview', exact: true}).click();
  await page.getByRole('button', {name: 'Run reconciliation', exact: true}).click();
  await page.getByRole('button', {name: 'P101', exact: true}).click({timeout: 15000});
  await expect(page.getByText('50 − 49 = 1', {exact: true})).toBeVisible();
  await page.getByLabel('Reviewer note or decision').fill('Browser verification of the one-rupee difference.');
  await page.getByRole('button', {name: 'Add note', exact: true}).click();
  await expect(page.getByText('Browser verification of the one-rupee difference.')).toBeVisible();
  await page.getByLabel('Reviewer note or decision').fill('Reviewed the supplied records and accepted the exception.');
  page.on('dialog', confirmation => confirmation.accept());
  await page.getByRole('button', {name: 'Resolve case', exact: true}).click();
  await expect(page.getByText('Resolved', {exact: true})).toBeVisible();
  await expect(page.getByText('Reviewed the supplied records and accepted the exception.')).toBeVisible();
});
