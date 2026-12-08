import asyncio,re,json,sys
from pathlib import Path
from playwright.async_api import async_playwright
sys.path[:0]=[str(Path(__file__).resolve().parent),str(Path(__file__).resolve().parents[1])]
from report_fixtures import photo
OUT=Path(__file__).parent
(OUT/'wall.jpg').write_bytes(photo())

async def ready(page):
 await page.get_by_role('button',name='Diagnose with AI').wait_for()
async def nav(page,key):
 await page.locator('.st-key-nav_'+key).get_by_role('button').click()
async def menu(page,key):
 await page.get_by_role('button',name='Menu').click()
 await page.locator('.st-key-menu_'+key).get_by_role('button').click()
 await page.keyboard.press('Escape')
 await page.wait_for_timeout(300)
async def clickkey(page,key):
 await page.locator('.st-key-'+key).get_by_role('button').click()
 await page.wait_for_timeout(400)
async def field(page,key,text):
 await page.locator('.st-key-'+key).locator('input').fill(text)
 await page.locator('.st-key-'+key).locator('input').press('Tab')
async def check_no_hints(page):
 for el in await page.locator('[data-testid="InputInstructions"]').all():
  assert not await el.is_visible()
async def sign_in(page):
 await menu(page,'settings')
 await field(page,'li_id','browser_release')
 await field(page,'li_pw','SyntheticPass123!')
 await clickkey(page,'btn_login')
 await page.locator('.st-key-btn_logout').wait_for()

async def main():
 async with async_playwright() as p:
  browser=await p.chromium.launch(headless=True)
  # Genuine unconfigured app: actual upload/error path without a fake diagnosis.
  ctx=await browser.new_context(viewport={'width':390,'height':844})
  page=await ctx.new_page();await page.goto('http://localhost:8501');await ready(page)
  await page.set_input_files('input[type=file]',str(OUT/'wall.jpg'))
  await page.locator('.gd-thumbs img').wait_for()
  await page.locator('textarea').fill('Damp patch after rain.');await page.locator('textarea').press('Tab')
  await page.get_by_role('button',name='Diagnose with AI').click()
  await page.locator('.gd-note.danger').wait_for()
  assert await page.locator('.gd-thumbs img').count()==1
  assert await page.locator('textarea').input_value()=='Damp patch after rain.'
  await check_no_hints(page)
  print('PASS real guest upload, missing-key message and retained inputs')
  await ctx.close()
  # Full UI real DB / real photos / real PDFs, Gemini response explicitly mocked only.
  ctx=await browser.new_context(viewport={'width':390,'height':844},accept_downloads=True)
  page=await ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  await page.goto('http://localhost:8504');await ready(page)
  await page.set_input_files('input[type=file]',str(OUT/'wall.jpg'))
  await page.locator('.gd-thumbs img').wait_for()
  await page.get_by_role('button',name='Diagnose with AI').click()
  await page.locator('.gd-result').wait_for()
  assert 'Damp patches and peeling paint are visible.' in await page.locator('body').inner_text()
  async with page.expect_download() as d:
   await page.get_by_role('button',name='Download PDF Report').click()
  download=await d.value;await download.save_as(str(OUT/'browser_en.pdf'))
  print('PASS guest diagnosis and English PDF (mocked provider)')
  await menu(page,'settings')
  await page.get_by_role('tab',name='Sign up',exact=True).click()
  for key,text in [('su_user','browser_release'),('su_email','browser-release@example.com'),('su_name','Browser Test'),('su_pw','SyntheticPass123!')]:await field(page,key,text)
  await check_no_hints(page)
  await clickkey(page,'btn_signup')
  await page.locator('.st-key-btn_logout').wait_for()
  await nav(page,'home');await ready(page)
  # Guest result may survive signup; clear photos then upload and get a new result.
  if await page.locator('.st-key-scan_clr').count():await clickkey(page,'scan_clr')
  await page.set_input_files('input[type=file]',str(OUT/'wall.jpg'))
  await page.locator('.gd-thumbs img').wait_for();await page.get_by_role('button',name='Diagnose with AI').click()
  await page.locator('.st-key-save_report').wait_for();await clickkey(page,'save_report')
  await page.get_by_text('Report saved to your account on this installation.',exact=True).wait_for()
  await nav(page,'history');await page.locator('.gd-hist').wait_for()
  await page.screenshot(path=str(OUT/'saved_history_mobile.png'))
  await page.reload();await ready(page);await sign_in(page);await nav(page,'history')
  await page.locator('.gd-hist').wait_for()
  print('PASS signup, explicit saving, browser refresh, sign-in and read-back')
  await menu(page,'settings');await clickkey(page,'btn_logout')
  await page.locator('.st-key-btn_login').wait_for()
  await field(page,'li_id','browser_release');await field(page,'li_pw','SyntheticPass123!');await clickkey(page,'btn_login')
  await page.locator('.st-key-btn_logout').wait_for();await nav(page,'history');await page.locator('.gd-hist').wait_for()
  print('PASS logout/re-login preserves saved history')
  # Four tools, including actual calculations and checklist interaction.
  await nav(page,'home');await ready(page);await clickkey(page,'open_quote')
  await page.locator('.st-key-go_calc').wait_for();await clickkey(page,'go_calc')
  assert '16 kg' in await page.locator('body').inner_text()
  inputs=page.locator('.st-key-card_quote [data-testid=stNumberInput] input')
  await inputs.nth(1).fill('500');await inputs.nth(1).press('Tab')
  await clickkey(page,'go_quote');await page.locator('.gd-note').filter(has_text='Fair range for this work').wait_for()
  await page.screenshot(path=str(OUT/'calculator_mobile.png'))
  await nav(page,'home');await ready(page);await clickkey(page,'open_materials')
  await page.get_by_text('Ultra Chemicals Product Catalogue (10 Products)',exact=True).wait_for()
  assert await page.locator('[data-testid=stExpander]').count()==10
  await nav(page,'home');await ready(page);await clickkey(page,'open_seasonal')
  checkbox=page.locator('[data-testid=stCheckbox]').first
  await checkbox.click();await page.wait_for_timeout(300)
  assert await checkbox.locator('input').is_checked()
  await nav(page,'home');await ready(page);await clickkey(page,'open_tracker')
  await page.locator('.st-key-go_track').wait_for()
  await page.locator('.st-key-card_old input[type=file]').set_input_files(str(OUT/'wall.jpg'))
  await page.locator('.st-key-card_new input[type=file]').set_input_files(str(OUT/'wall.jpg'))
  old_date=page.locator('.st-key-old_d input');new_date=page.locator('.st-key-new_d input')
  print('date current',await old_date.input_value())
  await old_date.fill('2026/12/01');await old_date.press('Enter');await page.wait_for_timeout(400)
  await new_date.fill('2026/12/06');await new_date.press('Enter');await page.wait_for_timeout(400)
  await clickkey(page,'go_track')
  await page.screenshot(path=str(OUT/'tracker_debug.png'))
  print('tracker visible:',(await page.locator('body').inner_text())[-2200:])
  await page.locator('.gd-note').filter(has_text='The crack appears larger.').wait_for()
  print('PASS all four tools perform actual actions (tracker mocked provider)')
  # Language reports in guest mode avoid recovery-code screenshots.
  await menu(page,'settings');await clickkey(page,'btn_logout');await page.locator('.st-key-langpick').wait_for()
  for lang,label in [('roman','Roman Urdu'),('ur','اردو')]:
   await page.locator('.st-key-langpick').get_by_text(label,exact=True).click()
   await page.wait_for_timeout(400)
   await nav(page,'home');await page.locator('textarea').wait_for()
   await page.set_input_files('input[type=file]',str(OUT/'wall.jpg'))
   await page.locator('.gd-thumbs img').wait_for();await page.wait_for_timeout(600);await clickkey(page,'go_scan')
   expected = 'دیوار پر سیلن اور اکھڑتا پینٹ نظر آ رہا ہے۔' if lang=='ur' else 'Deewar par seelan aur ukhadta paint nazar aa raha hai.'
   await page.screenshot(path=str(OUT/f'{lang}_before_wait.png'))
   print('lang result',lang,(await page.locator('.gd-result').inner_text())[:500])
   await page.locator('.gd-result').filter(has_text=expected).wait_for()
   async with page.expect_download() as d:await page.locator('.stDownloadButton button').click()
   download=await d.value
   assert download.suggested_filename.endswith('_'+lang+'.pdf'),download.suggested_filename
   await download.save_as(str(OUT/f'browser_{lang}.pdf'))
   await check_no_hints(page)
   await page.locator('.gd-result').scroll_into_view_if_needed();await page.screenshot(path=str(OUT/f'{lang}_result_mobile.png'))
   assert not await page.evaluate('document.documentElement.scrollWidth>innerWidth')
   # Scroll the Streamlit main panel before opening its offscreen menu.
   await nav(page,'more')
   await page.locator('.st-key-openrow_settings').get_by_role('button').click()
   await page.locator('.st-key-langpick').wait_for()
   await page.wait_for_timeout(300)
   # menu via keyed popover avoids dependence on localized labels.

  print('PASS Roman Urdu and Urdu actual PDF downloads and mobile diagnosis layout')
  assert not errors,errors
  print('PASS no browser page errors')
  await ctx.close();await browser.close()
asyncio.run(main())
