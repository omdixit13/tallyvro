import {test,expect} from '@playwright/test';

test('trace the original deposit, correction and missing bank entry',async({page})=>{
  const errors:string[]=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.goto('/');
  await expect(page.locator('h1')).toHaveText('₹500 short');
  await expect(page.locator('canvas')).toHaveAttribute('data-engine',/three/i);
  await page.getByRole('button',{name:/Fees/}).click();
  await expect(page.locator('.steps strong')).toHaveText('₹93,000');
  await page.waitForTimeout(600);
  if(process.env.CAPTURE)await page.screenshot({path:'../docs/screenshots/explorer.png',fullPage:true});
  await page.getByText('After adjustment',{exact:true}).click();
  await expect(page.locator('h1')).toHaveText('Paid in full');
  await page.getByRole('button',{name:/04Adjustment|04 Adjustment/i}).click();
  await expect(page.locator('.steps strong')).toHaveText('₹92,500');
  await page.setViewportSize({width:375,height:812});
  await page.getByText('Hinglish').click();
  await expect(page.locator('h1')).toHaveText('Poore paise aaye');
  await page.getByText('S106').click();
  await expect(page.locator('dd').last()).toHaveText('Pata nahi');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  expect(errors).toEqual([]);
});
test('keyboard controls remain usable without WebGL',async({page})=>{
  await page.route('**/stack-*.js',route=>route.abort());
  await page.goto('/');
  await expect(page.locator('.steps:only-child')).toBeVisible();
  await page.getByRole('button',{name:/Refunds/}).press('Enter');
  await expect(page.locator('.steps strong')).toHaveText('₹95,000');
});
