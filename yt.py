# YouTube Shorts: загрузка с отложенной публикацией через YouTube Studio
import os, re, time
from common import set_file, CFG, CAPTION, LINKS, caption, VN, HERE, at, video_path, log, open_page, submitting

CH = CFG['youtube_channel']
MON = ['янв.', 'февр.', 'мар.', 'апр.', 'мая', 'июн.', 'июл.', 'авг.', 'сент.', 'окт.', 'нояб.', 'дек.']


def title(item):
    return (item['topic'] + ' #shorts')[:100]


def shot(pg, name):
    pg.screenshot(path=os.path.join(HERE, 'shots', 'yt_' + name + '.png'))


def upload(pg, item):
    desc = caption(item, shorts=True)
    open_page(pg, f'https://studio.youtube.com/channel/{CH}/videos/upload?d=ud', 'input[type=file]')
    set_file(pg.locator('input[type=file]').first, video_path(item))
    pg.wait_for_selector('#title-textarea #textbox', timeout=60000); time.sleep(3)
    if pg.get_by_text('Достигнут дневной лимит').count() or pg.get_by_text('daily upload limit').count():
        raise LimitError('дневной лимит загрузок YouTube')
    pg.locator('#title-textarea #textbox').click(); pg.keyboard.press('Control+A'); pg.keyboard.type(title(item))
    pg.locator('#description-textarea #textbox').click(); pg.keyboard.type(desc)
    pg.locator('tp-yt-paper-radio-button[name="VIDEO_MADE_FOR_KIDS_NOT_MFK"]').click()
    try:                                       # «Изменённый / синтетический контент»: Да
        pg.locator('#toggle-button').first.click(); time.sleep(1.5)
        pg.locator('tp-yt-paper-radio-button[name="VIDEO_HAS_ALTERED_CONTENT_YES"]').first.click(timeout=5000)
    except Exception as e:
        log('  YT: отметка ИИ-контента не найдена:', str(e)[:80])
    for _ in range(3):
        pg.locator('#next-button').click(); time.sleep(2)
    set_schedule(pg, item)
    if not finish(pg):
        raise RuntimeError('YouTube не подтвердил отложенную публикацию')


class LimitError(Exception):
    pass


def set_schedule(pg, item):
    t = at(item).astimezone(VN)
    pg.locator('#second-container-expand-button').click(); time.sleep(1.5)
    pg.locator('#datepicker-trigger').click(); time.sleep(1)
    di = pg.locator('ytcp-date-picker tp-yt-paper-input input').first
    di.fill(f'{t.day} {MON[t.month - 1]} {t.year} г.'); di.press('Enter'); time.sleep(1)
    ti = pg.locator('#time-of-day-container input').first
    ti.fill(t.strftime('%H:%M')); ti.press('Enter'); time.sleep(1)


def finish(pg):
    """«Запланировать публикацию» → закрыть «Проверка ещё продолжается» → дождаться закрытия окна загрузки."""
    btn = pg.locator('#done-button')
    for _ in range(300):                       # кнопка активна, только когда YouTube принял файл
        if btn.get_attribute('aria-disabled') != 'true': break
        time.sleep(2)
    submitting(); btn.click(); time.sleep(4)
    for _ in range(30):
        ok = pg.get_by_role('button', name=re.compile(r'^\s*(OK|ОК)\s*$'))   # в русском интерфейсе «ОК» кириллицей
        for i in range(ok.count()):
            try:
                if ok.nth(i).is_visible(): ok.nth(i).click(timeout=3000); time.sleep(3); break
            except Exception: pass
        close = pg.locator('ytcp-video-share-dialog #close-button, ytcp-uploads-still-processing-dialog #close-button')
        if close.count() and close.first.is_visible():
            close.first.click(); time.sleep(2)
        if not pg.locator('ytcp-uploads-dialog #done-button').is_visible():
            return True
        time.sleep(2)
    shot(pg, 'done_fail'); return False


def fix_drafts(pg, items):
    """Черновики, застрявшие после сбоя, доводим до отложенной публикации. Возвращает id исправленных."""
    by_title = {title(i): i for i in items}
    fixed = []
    for _ in range(30):
        pg.goto(f'https://studio.youtube.com/channel/{CH}/videos/short', wait_until='domcontentloaded', timeout=90000); time.sleep(8)
        rows = [r for r in pg.locator('ytcp-video-row').all() if 'Редактировать черновик' in r.inner_text()]
        if not rows: break
        r = rows[0]
        item = by_title.get(r.locator('#video-title').inner_text().strip())
        if not item:
            log('  YT: черновик не из очереди, пропускаю'); break
        r.locator('ytcp-button', has_text='Редактировать черновик').first.click()
        pg.wait_for_selector('#next-button', timeout=30000); time.sleep(2)
        for _ in range(4):
            if pg.locator('#second-container-expand-button').is_visible(): break
            pg.locator('#next-button').click(); time.sleep(2)
        set_schedule(pg, item)
        if finish(pg):
            fixed.append(item['id'])
        else:
            break
    return fixed


PIN_TEXT = '👉 Такой ролик собирается за 2 минуты из одной темы — попробуй бесплатно: https://videorils.com/?utm_source=youtube&utm_medium=comment&utm_campaign=exp30'
WHO = CFG.get('youtube_handle', '')            # @handle канала — комментарий только от его имени


def published_ids():
    """id → название вышедших Shorts канала (в отложке их ещё нет). yt-dlp в UTF-8 — иначе пишет в cp1251 и чтение падает"""
    import subprocess, sys
    out = subprocess.run([sys.executable, '-m', 'yt_dlp', '--flat-playlist', '-I', '1:30', '--print', '%(id)s\t%(title)s',
                          f'https://www.youtube.com/channel/{CH}/shorts'], capture_output=True, text=True, encoding='utf-8', errors='replace',
                         timeout=120, env={**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONUTF8': '1'}).stdout or ''
    return {t.strip(): v for v, _, t in (l.partition('\t') for l in out.splitlines()) if t}


def pin_comment(pg, vid, text=PIN_TEXT):
    """Закреплённый комментарий со ссылкой на сайт под вышедшим роликом — только от имени канала VideoRils"""
    pg.goto(f'https://www.youtube.com/watch?v={vid}', wait_until='domcontentloaded', timeout=90000); time.sleep(6)
    pg.locator('#avatar-btn').first.click(); time.sleep(2)
    me = pg.locator('ytd-active-account-header-renderer').first.inner_text()
    pg.keyboard.press('Escape')
    if not WHO or WHO not in me:
        raise RuntimeError(f'в браузере не тот канал: {me.splitlines()[0][:40]}')
    for _ in range(10):                          # блок комментариев подгружается при прокрутке
        if pg.locator('#simplebox-placeholder').count(): break
        pg.mouse.wheel(0, 700); time.sleep(2)
    pg.locator('#simplebox-placeholder').click(); time.sleep(1)
    pg.locator('#contenteditable-root').first.fill(text); time.sleep(1)
    pg.locator('ytd-commentbox #submit-button').click(); time.sleep(5)
    c = pg.locator('ytd-comment-thread-renderer').first     # свой свежий — сверху
    c.hover(); time.sleep(1)
    c.locator('#action-menu button').first.click(timeout=8000); time.sleep(2)
    pg.locator('tp-yt-iron-dropdown yt-formatted-string', has_text=re.compile(r'^\s*(Закрепить|Pin)\s*$')).first.click(timeout=8000); time.sleep(2)
    pg.locator('yt-confirm-dialog-renderer #confirm-button, tp-yt-paper-dialog #confirm-button').first.click(timeout=8000); time.sleep(3)
    if not pg.get_by_text(re.compile('Закреплено|Pinned by')).count():
        raise RuntimeError('комментарий не закрепился')
