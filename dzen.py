# Дзен: ролик в канал dzen.ru/videorils. Отложенной публикации у роликов Дзена НЕТ (только «Опубликовать» сразу),
# поэтому выкладываем в момент слота — ежечасным вызовом `autopilot.py pin` из соседнего автопилота (планировщик).
import os, re, json, time, datetime as dt
from common import CFG, HERE, MSK, at, video_path, log, open_page, submitting, mark, notify

STUDIO = 'https://dzen.ru/profile/editor/id/' + CFG.get('dzen_channel', '')
TAGS = 'факты, психология, интересно, почему, наука'
LATE_H = 6                                      # слот прошёл больше 6 ч назад (ПК был выключен) — не догоняем, ролик уже вышел везде
BACKLOG_DAY = 0                                 # бэклог: для аудитории Дзена старые ролики — новые; до 5 в день сверх новых, по 1 за проход, 9–22 МСК
WEAK = re.compile(r'магазин|цен[аыу]|скидк|нейросет|листать|монтаж|эксперимент|shorts|алгоритм', re.I)   # провалившиеся темы (разбор 31.10)


def shot(pg, name):
    pg.screenshot(path=os.path.join(HERE, 'shots', 'dzen_' + name + '.png'))


def upload(pg, item):
    open_page(pg, STUDIO, '[data-testid=add-publication-button]'); time.sleep(3)
    pg.keyboard.press('Escape'); time.sleep(1)  # промо-окна студии (донаты и т.п.) перекрывают кнопки
    pg.click('[data-testid=add-publication-button]'); time.sleep(1.5)
    pg.get_by_text('Загрузить видео', exact=True).click(); time.sleep(3)   # открывает окно с input[type=file], не системный диалог
    pg.locator('input[type=file]').last.set_input_files(video_path(item), timeout=300000)
    pg.wait_for_selector('[data-testid=publish-btn]', timeout=120000); time.sleep(3)
    # описание: Дзен подставляет имя файла («66») — заменяем; до 200 знаков, без внешних ссылок (ссылка — в описании канала)
    box = pg.get_by_text('Описание', exact=True).locator('xpath=following::*[@contenteditable="true" or self::textarea][1]').first
    box.click(); pg.keyboard.press('Control+A'); pg.keyboard.press('Delete')
    pg.keyboard.insert_text(f"{item['topic']}\n\nРолик собран в ВидеоРилс"[:200]); time.sleep(0.5)
    pg.get_by_placeholder('Добавьте теги').fill(TAGS); pg.keyboard.press('Enter'); time.sleep(0.5)
    for _ in range(60):                         # «Обрабатываем: N%» → «Готово: можно публиковать»
        if 'Готово: можно публиковать' in pg.inner_text('body'): break
        time.sleep(10)
    else:
        raise RuntimeError('Дзен не обработал ролик за 10 мин')
    pg.click('[data-testid=publish-btn]')
    asked = False
    for k in range(90):                          # Дзен иногда просит «Я не робот» — капчу не обходим: зовём владельца и ждём до 15 мин
        time.sleep(10 if k else 5)
        if not pg.locator('[data-testid=publish-btn]').count():
            break
        if any('captcha' in f.url for f in pg.frames) or 'не робот' in pg.inner_text('body'):   # капча Яндекса — в iframe, текста в body нет
            raise Captcha('Дзен просит «Я не робот» — капчу не обходим, пауза роликов на сутки')
        if k >= 6:
            raise RuntimeError('Дзен: кнопка «Опубликовать» не сработала')
    else:
        raise Captcha('Дзен: «Я не робот» не подтвердили за 15 мин — повтор в следующий проход')
    submitting()                                  # опубликовано (окно закрылось) — повторно не грузим
    time.sleep(3)


class Captcha(RuntimeError):
    pass


def todo(st):
    """Ролики, чей слот уже наступил (не раньше LATE_H ч назад) и которых нет в Дзене; + старт-бэклог из лучших вышедших"""
    now = dt.datetime.now(MSK)
    if st.get('dzen_pause', '') > now.isoformat():   # Дзен показал капчу — сутки не грузим ролики через браузер (капчу не обходим)
        return []
    out = [i for i in sorted(st['items'], key=at)
           if 'dzen' not in i.get('posted', {}) and now - dt.timedelta(hours=LATE_H) <= at(i) <= now and os.path.exists(video_path(i))]
    today = f"backlog:{now.date()}"
    if 9 <= now.hour < 22 and sum(1 for i in st['items'] if i.get('posted', {}).get('dzen') == today) < BACKLOG_DAY:
        best = backlog(st, now)
        out += [dict(best[0], _backlog=today)] if best else []
    return out


def backlog(st, now):
    """Вышедшие ролики, которых нет в Дзене, без провальных тем: сначала самые просматриваемые на YouTube"""
    key = lambda t: re.sub(r'\W+', '', (t or '').lower())[:25]
    try:
        yt = {key(v['title']): v['views'] for v in json.load(open(CFG.get('stats_json') or '', encoding='utf-8'))['last']['vr']['youtube']['videos']}
    except (OSError, ValueError, KeyError):
        yt = {}
    cand = [i for i in st['items'] if at(i) < now - dt.timedelta(hours=LATE_H) and 'dzen' not in i.get('posted', {})
            and not WEAK.search(i['topic']) and os.path.exists(video_path(i))]
    return sorted(cand, key=lambda i: -yt.get(key(i['topic']), 0))


def post(ctx, st):
    for item in todo(st):
        real = next(i for i in st['items'] if i['id'] == item['id'])
        pg = ctx.new_page()
        try:
            upload(pg, item)
            mark(st, real, 'dzen', item.get('_backlog') or 'ok')
            log(f"  Дзен ✅ {item['id']} «{item['topic'][:50]}»" + (' (старт канала)' if item.get('_backlog') else ''))
        except Exception as e:
            log(f"  Дзен ❌ {item['id']}: {str(e)[:150]}")
            try: shot(pg, 'fail_' + item['id'])
            except Exception: pass
            from common import STAGE
            if STAGE['submitted']:               # кнопку уже нажали — второй раз не грузим, чтобы не задвоить
                mark(st, real, 'dzen', 'check')
            if isinstance(e, Captcha):
                st['dzen_pause'] = (dt.datetime.now(MSK) + dt.timedelta(hours=24)).isoformat(); save_st(st)
                log('  Дзен: капча — пауза роликов на сутки')
                break                            # капча — остальное в следующий проход
        finally:
            time.sleep(90)                       # не подряд: два ролика за минуту + статья → Дзен включил капчу (31.10)
            try: pg.close()
            except Exception: pass


ART_PER_RUN = 2                                 # статей за проход: каждая ~3–5 мин (ИИ + набор), проход ежечасный


def articles(ctx, st):
    """Статья к ролику, который уже вышел в Дзене: Дзен платит за чтение статей. Не вышло — повтор в следующий проход (до 3 раз)"""
    import dzen_article
    todo = [i for i in sorted(st['items'], key=at, reverse=True)
            if str(i.get('posted', {}).get('dzen', '')).startswith(('ok', 'backlog')) and not i.get('dzen_art') and i.get('art_tries', 0) < 3][:ART_PER_RUN]
    if not todo:
        return
    import generate
    cwd = os.getcwd()
    try:
        _, api = generate.lite()                # ИИ — тот же, что пишет сценарии (Gemini из Лайт)
    finally:
        os.chdir(cwd)
    for item in todo:
        a = dzen_article.write(api, item)
        if not a:
            item['art_tries'] = item.get('art_tries', 0) + 1; save_st(st); continue
        pg = ctx.new_page()
        try:
            dzen_article.publish(pg, STUDIO, a, item)
            item['dzen_art'] = a['title']; save_st(st)
            log(f"  Дзен 📝 {item['id']} статья «{a['title'][:60]}»")
        except Exception as e:
            item['art_tries'] = item.get('art_tries', 0) + 1; save_st(st)
            log(f"  Дзен 📝❌ {item['id']}: {str(e)[:150]}")
            try: shot(pg, 'artfail_' + item['id'])
            except Exception: pass
        finally:
            time.sleep(3)
            try: pg.close()
            except Exception: pass


def save_st(st):
    from common import save
    save(st)


def art_due(st):
    return any(str(i.get('posted', {}).get('dzen', '')).startswith(('ok', 'backlog')) and not i.get('dzen_art') and i.get('art_tries', 0) < 3 for i in st['items'])
