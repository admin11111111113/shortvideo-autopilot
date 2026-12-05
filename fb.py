# Facebook Reels (профиль VideoRils): загрузка с отложенной публикацией
import os, time
from common import set_file, CAPTION, LINKS, caption, VN, HERE, at, video_path, log, open_page, submitting

DRY = False
AI_JS = """()=>{const l=[...document.querySelectorAll('span,div')].find(e=>e.children.length==0&&e.textContent.trim()=='Добавить метку ИИ');if(!l)return 'nolabel';let c=l;for(let i=0;i<8;i++){c=c.parentElement;const s=c.querySelector('input[type=checkbox]');if(s){if(!s.checked)s.click();return s.checked}}return 'noswitch'}"""


def shot(pg, name):
    pg.screenshot(path=os.path.join(HERE, 'shots', 'fb_' + name + '.png'))


def visible_text_inputs(pg):
    return [i for i in pg.locator('input[type=text]').all() if i.is_visible()]


def close_notices(pg):
    """Окна «Мы удалили ваше видео» и т.п. перекрывают «Далее» — закрываем крестиком (01.11: #97 падал 6 раз из-за такого)"""
    for _ in range(3):
        dlg = pg.locator('[role=dialog]').filter(has_text='Что произошло')
        if not dlg.count() or not dlg.first.is_visible(): return
        log('  FB: закрываю уведомление:', dlg.first.inner_text()[:80].replace(chr(10), ' '))
        dlg.first.get_by_role('button', name='Закрыть').first.click(timeout=8000); time.sleep(2)


def upload(pg, item):
    t = at(item).astimezone(VN)                 # время в часовом поясе браузера (Вьетнам)
    open_page(pg, 'https://www.facebook.com/reels/create/', 'input[type=file]'); time.sleep(5)
    set_file(pg.locator('input[type=file]').first, video_path(item))
    close_notices(pg)
    nxt = pg.get_by_role('button', name='Далее').first
    for _ in range(300):                         # «Далее» активна после загрузки (до 10 мин)
        close_notices(pg)
        if nxt.get_attribute('aria-disabled') != 'true': break
        time.sleep(2)
    else:
        raise RuntimeError('файл не догрузился за 10 мин')
    box = pg.locator('[contenteditable=true][role=textbox]').first
    box.click(); time.sleep(0.5)
    for para in caption(item).split('\n'):
        if para: pg.keyboard.insert_text(para)
        pg.keyboard.press('Shift+Enter')
    time.sleep(1)
    nxt.click(); time.sleep(4)
    if pg.get_by_role('button', name='Далее').count() and pg.get_by_text('Добавить метку ИИ').count() == 0:
        pg.get_by_role('button', name='Далее').first.click(); time.sleep(4)
    r = pg.evaluate(AI_JS)
    if r is not True: log('  FB: метка ИИ не выставилась:', r)
    pg.get_by_role('button', name='Запланировать', exact=True).last.click(); time.sleep(2)
    d, tm = visible_text_inputs(pg)[-2:]
    d.click(); time.sleep(0.6); pg.keyboard.press('Control+A'); pg.keyboard.type(t.strftime('%d.%m.%Y')); pg.keyboard.press('Enter'); time.sleep(0.8)
    tm.click(); time.sleep(0.6); pg.keyboard.press('Control+A'); pg.keyboard.type(t.strftime('%H:%M')); pg.keyboard.press('Enter'); time.sleep(0.8)
    got = (d.input_value(), tm.input_value())
    if not got[0].startswith(f'{t.day} ') or got[1] != t.strftime('%H:%M'):
        shot(pg, 'bad_time'); raise RuntimeError(f'дата/время не выставились: {got}')
    if DRY: shot(pg, 'dry'); return
    old = pg.get_by_role('button', name='Запланировать на будущее')
    if old.count() and old.first.is_visible():
        old.first.click(); time.sleep(3)
    else:                                        # 24.11: новое окно «Настройки планирования» — радио + «Готово»
        rb = pg.get_by_role('radio', name='Запланировать на будущее')
        if rb.count() and not rb.first.is_checked(): rb.first.click(); time.sleep(0.5)
        for loc in (pg.get_by_role('button', name='Готово', exact=True), pg.get_by_text('Готово', exact=True)):
            vis = [x for x in loc.all() if x.is_visible()]
            if vis: vis[-1].click(); break
        else:
            raise RuntimeError('нет кнопки «Готово» в окне планирования')
        time.sleep(3)
    shot(pg, 'before_final')
    final = pg.get_by_role('button', name='Запланировать публикацию').last
    if not final.count():                        # после «Готово» нижняя кнопка называется просто «Запланировать»
        final = pg.get_by_role('button', name='Запланировать', exact=True).last
    for _ in range(60):
        if final.get_attribute('aria-disabled') != 'true': break
        time.sleep(2)
    submitting(); final.click(); time.sleep(8)
    for _ in range(10):                          # всплывашки «Добавить кнопку WhatsApp» и т.п.
        ns = pg.get_by_role('button', name='Не сейчас')
        if ns.count() and ns.first.is_visible(): ns.first.click(); time.sleep(3)
        if 'reels/create' not in pg.url: break
        time.sleep(3)
    shot(pg, 'after')
    if 'reels/create' in pg.url and pg.get_by_role('button', name='Запланировать публикацию').count():
        raise RuntimeError('Facebook не принял публикацию')
