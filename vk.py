# VK Клипы: загрузка в сообщество clubvideorils с отложенной публикацией
import os, re, time
from common import set_file, CFG, CAPTION, LINKS, caption, VN, HERE, at, video_path, log, open_page, submitting

GROUP = CFG.get('vk_group_name', '')

DRY = False
MONTHS = ['январь', 'февраль', 'март', 'апрель', 'май', 'июнь', 'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь']
GEN = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря']
# ячейки календаря VK содержат скрытый текст «четверг, 1 октября 2026 г.»
DAY_JS = r"""(lbl)=>{const c=[...document.querySelectorAll('[role=gridcell]')].filter(e=>e.offsetParent&&e.getAttribute('aria-disabled')!='true'&&e.textContent.replace(/\s+/g,' ').includes(lbl));if(!c.length)return 'noday';c[0].click();return 'ok'}"""


def shot(pg, name):
    pg.screenshot(path=os.path.join(HERE, 'shots', 'vk_' + name + '.png'))


def pick(pg, idx, val):
    pg.locator('input.vkuiInput__el').nth(idx).click(); time.sleep(0.8)
    for o in pg.locator('[role=option]').all():
        if o.inner_text().strip() == val:
            o.scroll_into_view_if_needed(); o.click(); time.sleep(0.6); return
    raise RuntimeError(f'нет варианта {val}')


def upload(pg, item):
    open_page(pg, 'https://vk.com/clips', 'text=Опубликовать'); time.sleep(4)
    pg.get_by_text('Опубликовать', exact=True).last.click(); time.sleep(3)
    # 18.11: VK убрал data-testid=video_upload_modal — теперь [role=dialog][aria-label="Новый клип"]
    M = '[data-testid=video_upload_modal], [role=dialog][aria-label="Новый клип"]'
    pg.locator(M).locator('[role=button][aria-expanded]').first.click(); time.sleep(1.5)
    pg.get_by_text(GROUP).last.click(); time.sleep(1.5)
    set_file(pg.locator(M).locator('input[type=file]'), video_path(item))
    pg.wait_for_url('**/clips/upload-*', timeout=60000); time.sleep(4)
    return fill(pg, item)


def fill(pg, item):
    """Страница «Публикация клипа» уже открыта: описание, время, «Запланировать клип»."""
    t = at(item).astimezone(VN)                 # календарь VK — в часовом поясе браузера (Вьетнам)
    desc = caption(item)                         # своё описание у ролика, без внешней ссылки (с ней VK не показывал клипы)
    d = pg.get_by_placeholder('О чём ваш клип?')
    d.click(); pg.keyboard.insert_text(desc); time.sleep(1)
    # «Когда опубликовать» → дата и время
    pg.get_by_text('Когда опубликовать', exact=True).first.click(); time.sleep(1.5)
    lbl = f', {t.day} {GEN[t.month - 1]}'          # скрытый текст ячейки: «четверг, 1 октября»
    for _ in range(14):                         # листаем к нужному месяцу по полям «месяц» / «год»
        r = pg.evaluate(DAY_JS, lbl)
        if r == 'ok': break
        vals = [i.input_value().lower() for i in pg.locator('input[type=text]').all() if i.is_visible()]
        mon = next((MONTHS.index(v) for v in vals if v in MONTHS), None)
        year = next((int(v) for v in vals if v.isdigit() and len(v) == 4), None)
        if mon is None or year is None: break
        nav = 'Следующий месяц' if (year, mon) < (t.year, t.month - 1) else 'Предыдущий месяц'
        pg.get_by_role('button', name=re.compile(nav)).first.click(); time.sleep(0.7)
    if r != 'ok': raise RuntimeError('календарь VK: нет дня ' + lbl)
    time.sleep(0.8)
    pick(pg, 0, f'{t.hour:02d}'); pick(pg, 1, f'{t.minute:02d}')
    pg.keyboard.press('Escape'); time.sleep(0.4); pg.keyboard.press('Escape'); time.sleep(0.4)
    pg.get_by_text('Описание', exact=True).first.click(); time.sleep(0.8)      # закрыть календарь
    summary = pg.get_by_text(re.compile(r'^(\d{1,2} \S+|Сегодня|Завтра) в \d{1,2}:\d{2}$')).first.inner_text().strip()
    day_ok = summary.startswith(f'{t.day} {GEN[t.month - 1][:3]}') or summary.split(' в ')[0] in ('Сегодня', 'Завтра')
    if not day_ok or not summary.endswith(f'в {t.hour}:{t.minute:02d}'):
        shot(pg, 'bad_time'); raise RuntimeError('дата/время не выставились: ' + summary)
    if DRY: shot(pg, 'dry'); return summary
    # ждём обработку, жмём «Запланировать публикацию»
    btn = pg.get_by_role('button', name=re.compile('^Запланировать'))
    for _ in range(450):                         # «Клип загружен. Обработка…» у VK бывает и 5+ минут — ждём до 15
        if btn.count() and btn.first.is_enabled() and btn.first.get_attribute('aria-disabled') != 'true': break
        time.sleep(2)
    else:
        shot(pg, 'stuck'); raise RuntimeError('VK не обработал клип за 15 мин')
    btn.first.scroll_into_view_if_needed()
    submitting(); btn.first.click(timeout=60000); time.sleep(6)
    shot(pg, 'after')
    return summary
