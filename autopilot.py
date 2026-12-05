# Автопилот VideoRils: раз в день достраивает очередь роликов и расставляет их по площадкам.
#   python autopilot.py            — всё: сборка + публикация
#   python autopilot.py auto       — то же, но не чаще раза в день (Планировщик: при входе в Windows и в 12:00)
#   python autopilot.py post       — только публикация (без сборки)
#   python autopilot.py build [N]  — только сборка
#   python autopilot.py status     — что в очереди
import os, sys, time, traceback, msvcrt, datetime as dt
from common import CFG, HERE, VN, MSK, STAGE, log, load, save, at, mark, video_path, ensure_chrome, connect, notify

PROBLEMS = []                                   # что показать в окне в конце
TRIES, RETRY_PAUSE = 3, 45                      # попыток на ролик; пауза 45с, 90с
DONE = os.path.join(HERE, 'last_run.txt')       # дата последнего полного прохода

os.makedirs(os.path.join(HERE, 'shots'), exist_ok=True)


def due(st, platform, days):
    """Ролики, которые ещё не выставлены на площадку и попадают в окно планирования."""
    now = dt.datetime.now(MSK)
    lo, hi = now + dt.timedelta(minutes=40), now + dt.timedelta(days=days)
    return [i for i in sorted(st['items'], key=at)
            if platform not in i.get('posted', {}) and lo < at(i) <= hi and os.path.exists(video_path(i))]


def post_youtube(ctx, st):
    import yt
    pg = ctx.new_page()
    try:
        for vid in yt.fix_drafts(pg, st['items']):
            mark(st, next(i for i in st['items'] if i['id'] == vid), 'youtube')
            log(f'  YT черновик {vid} → запланирован')
        n = 0
        stop = False
        per_day = CFG.get('youtube_per_day')        # 04.11: YouTube душил канал при 5/день — не больше N в сутки, остальные только на другие площадки
        for item in due(st, 'youtube', CFG['youtube_ahead_days'])[:CFG['youtube_max_per_run']]:
            day = at(item).astimezone(MSK).date()
            if per_day and not item.get('loop') and sum(1 for i in st['items'] if not i.get('loop') and i.get('posted', {}).get('youtube') == 'ok'
                                                        and at(i).astimezone(MSK).date() == day) >= per_day:   # петли — отдельный тест 10:00, в лимит не входят
                mark(st, item, 'youtube', 'skip'); continue
            for attempt in range(1, TRIES + 1):
                STAGE['submitted'] = False
                try:
                    yt.upload(pg, item); mark(st, item, 'youtube'); n += 1
                    log(f'  YT ✅ {item["id"]} → {at(item).astimezone(MSK):%d.%m %H:%M} МСК')
                    break
                except yt.LimitError as e:
                    log('  YT стоп:', e); stop = True; break
                except Exception as e:
                    log(f'  YT ❌ {item["id"]} (попытка {attempt}): {str(e)[:150]}')
                    for vid in yt.fix_drafts(pg, st['items']):      # мог остаться черновиком — доводим
                        mark(st, next(i for i in st['items'] if i['id'] == vid), 'youtube'); n += 1
                        log(f'  YT черновик {vid} → запланирован')
                    if 'youtube' in item.get('posted', {}): break
                    if STAGE['submitted'] or attempt == TRIES:
                        PROBLEMS.append(f'YouTube: ролик {item["id"]} не загрузился'); stop = True; break
                    log(f'  YT: повтор {item["id"]} через {RETRY_PAUSE * attempt}с')
                    time.sleep(RETRY_PAUSE * attempt)
            if stop: break
        log(f'YouTube: +{n}')
    finally:
        pg.close()


def pin_youtube(ctx, st, limit=8):
    """Под вышедшими Shorts — закреплённый комментарий со ссылкой на videorils.com (в отложке комментировать нельзя).
    Каждый ролик — не больше 3 попыток, за проход — не больше limit (комментарии пачкой YouTube считает спамом)"""
    if CFG.get('yt_pin_off'):                    # выкл. 01.11: после пачки одинаковых комментариев со ссылкой (с 30.10 17:49 МСК) новые Shorts получают 0–2 просмотра — спам-сигнал
        return
    import yt
    now = dt.datetime.now(MSK)
    todo = [i for i in st['items'] if i.get('posted', {}).get('youtube') == 'ok' and not i.get('yt_pin') and i.get('pin_tries', 0) < 3
            and at(i) < now - dt.timedelta(minutes=10)]
    if not todo: return
    ids = yt.published_ids()
    pg = ctx.new_page()
    n = 0
    try:
        for i in sorted(todo, key=at, reverse=True):          # свежие вперёд — им комментарий важнее
            vid = ids.get(yt.title(i).strip())
            if not vid: continue                               # ещё не в списке канала — в следующий раз
            try:
                yt.pin_comment(pg, vid); i['yt_pin'] = vid; n += 1
                log(f'  YT 📌 {i["id"]} ссылка на сайт закреплена')
            except Exception as e:
                i['pin_tries'] = i.get('pin_tries', 0) + 1
                log(f'  YT 📌❌ {i["id"]}: {str(e)[:120]}')
            save(st)
            if n >= limit: break
            time.sleep(20)
    finally:
        pg.close()


def post_tabbed(ctx, st, platform, mod, tag, days):
    """TikTok / VK: каждый ролик в новой вкладке (уход со страницы загрузки вызывает beforeunload)."""
    n = fails = 0
    for item in due(st, platform, days):
        if fails >= 2: break                    # два ролика подряд не прошли даже с повторами — площадка лежит, остальное в след. запуск
        for attempt in range(1, TRIES + 1):
            ok, err = upload_once(ctx, mod, item, tag, attempt)
            if ok:
                mark(st, item, platform); n += 1; fails = 0
                log(f'  {tag} ✅ {item["id"]} → {at(item).astimezone(MSK):%d.%m %H:%M} МСК'
                    + (f' (с {attempt}-й попытки)' if attempt > 1 else ''))
                break
            if STAGE['submitted']:              # финальная кнопка уже нажата — повтор может задвоить ролик
                PROBLEMS.append(f'{tag}: ролик {item["id"]} — сбой после нажатия «Запланировать», проверьте вручную')
                fails += 1; break
            if attempt < TRIES:
                log(f'  {tag}: повтор {item["id"]} через {RETRY_PAUSE * attempt}с')
                time.sleep(RETRY_PAUSE * attempt)
        else:
            fails += 1
            PROBLEMS.append(f'{tag}: ролик {item["id"]} не загрузился за {TRIES} попытки ({err})')
    log(f'{platform}: +{n}')


def upload_once(ctx, mod, item, tag, attempt):
    """Одна попытка в свежей вкладке. → (успех, короткая причина)."""
    STAGE['submitted'] = False
    pg = ctx.new_page()
    pg.on('dialog', lambda d: None)
    try:
        mod.upload(pg, item)
        return True, ''
    except Exception as e:
        log(f'  {tag} ❌ {item["id"]} (попытка {attempt}): {str(e)[:150]}')
        try: mod.shot(pg, 'fail_' + item['id'])
        except Exception: pass
        return False, str(e).splitlines()[0][:80]
    finally:
        time.sleep(8)
        try: pg.close()
        except Exception: pass


def post_tiktok(ctx, st):
    import tt
    post_tabbed(ctx, st, 'tiktok', tt, 'TT', CFG['tiktok_ahead_days'])


def post_vk(ctx, st):
    import vk
    post_tabbed(ctx, st, 'vk', vk, 'VK', CFG['vk_ahead_days'])


def post_facebook(ctx, st):
    import fb
    post_tabbed(ctx, st, 'facebook', fb, 'FB', CFG['facebook_ahead_days'])


def post():
    from playwright.sync_api import sync_playwright
    try:
        ensure_chrome()
    except Exception as e:
        PROBLEMS.append(f'Chrome не открылся: {e}'); return
    st = load()
    with sync_playwright() as p:
        ctx = connect(p)
        for name, fn in (('youtube', post_youtube), ('tiktok', post_tiktok), ('vk', post_vk), ('facebook', post_facebook)):
            if name not in CFG['platforms']: continue
            try:
                fn(ctx, st)
            except Exception:
                log(f'{name}: сбой\n' + traceback.format_exc())
                PROBLEMS.append(f'{name}: сбой — {traceback.format_exc().strip().splitlines()[-1][:100]}')
        if 'youtube' in CFG['platforms']:
            try:
                pin_youtube(ctx, st)
            except Exception:
                log('закреп YouTube: сбой\n' + traceback.format_exc()[-400:])


def check(st):
    """Итог: ближайшие 2 дня выставлены везде, роликов хватает хотя бы на 3 дня."""
    now = dt.datetime.now(MSK)
    for p in CFG['platforms']:
        miss = [i for i in st['items'] if now < at(i) <= now + dt.timedelta(days=2) and p not in i.get('posted', {})]
        if miss:
            PROBLEMS.append(f'{p}: не выставлено {len(miss)} шт. на ближайшие 2 дня — проверьте вход в аккаунт в Chrome автопилота')
    # 18.11: запас по конфигу = keep_ahead_items (4 шт ≈ 2 дня), старое «>3 дней» срабатывало ложно при нормальной работе.
    # Тревога только если реальных (не skip-репостов) роликов впереди меньше чем на сутки — значит сборка правда стоит
    real = [i for i in st['items'] if at(i) > now and (i.get('posted') or {}).get('youtube') not in ('skip', 'deleted')]
    if len(real) < len(CFG['slots_msk']):
        PROBLEMS.append(f'Впереди всего {len(real)} ролик(а) — новые не собираются (ИИ / ключ Gemini?)')


def status():
    st = load()
    now = dt.datetime.now(MSK)
    left = [i for i in st['items'] if at(i) > now]
    print(f'В очереди {len(left)} роликов, последний выходит {max(map(at, left)).astimezone(MSK):%d.%m %H:%M} МСК' if left else 'Очередь пуста')
    for p in CFG['platforms']:
        print(f'  {p}: запланировано {sum(1 for i in left if p in i.get("posted", {}))} из {len(left)}')


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if cmd == 'status':
        status(); sys.exit()
    today = str(dt.date.today())
    if cmd == 'auto':
        if os.path.exists(DONE) and open(DONE).read().strip() == today:
            sys.exit()                           # сегодня уже отработал
        cmd = 'all'
    lock = open(os.path.join(HERE, 'autopilot.lock'), 'w')
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)   # снимается сам, когда процесс завершится
    except OSError:
        print('Автопилот уже работает в другом окне'); sys.exit()
    import threading                             # 11.11: сторож — зависший Chrome/ИИ не держит замок вечно (у соседнего автопилота такой же)
    def _watchdog():
        log(f"сбой ❌ прогон идёт дольше {CFG.get('run_max_min', 240)} мин — завис, снимаю (следующий запуск по расписанию)")
        os._exit(3)
    _wd = threading.Timer(CFG.get('run_max_min', 240) * 60, _watchdog); _wd.daemon = True; _wd.start()
    if cmd == 'pin':                             # ежечасно из соседнего автопилота (планировщик): ссылка на сайт под только что вышедшими Shorts + Дзен в момент слота
        from playwright.sync_api import sync_playwright
        import dzen
        st = load()
        pin = not CFG.get('yt_pin_off') and any(i.get('posted', {}).get('youtube') == 'ok' and not i.get('yt_pin') and i.get('pin_tries', 0) < 3
                  and at(i) < dt.datetime.now(MSK) - dt.timedelta(minutes=10) for i in st['items'])
        dz = not CFG.get('dzen_off')               # Дзен выключен 31.10: капча «Я не робот» на загрузках — автоматики нет
        if pin or (dz and (dzen.todo(st) or dzen.art_due(st))):
            ensure_chrome()
            with sync_playwright() as p:
                ctx = connect(p)
                for fn in ((dzen.post, dzen.articles) if dz else ()):   # ролики — в момент слота; статья к вышедшему ролику
                    try:
                        fn(ctx, st)
                    except Exception:
                        log('Дзен: сбой\n' + traceback.format_exc()[-400:])
                if pin:
                    pin_youtube(ctx, st)
        sys.exit()
    log(f'=== запуск ({cmd}) ===')
    if cmd in ('all', 'build'):
        try:
            import generate
            cwd = os.getcwd()
            generate.run(int(sys.argv[2]) if len(sys.argv) > 2 else CFG['max_builds_per_run'])
            os.chdir(cwd)
        except Exception:
            log('сборка: сбой\n' + traceback.format_exc())
    if cmd in ('all', 'post'):
        post()
    try:
        check(load())
    except Exception as e:
        PROBLEMS.append(f'проверка: {e}')
    status()
    if cmd == 'all':
        open(DONE, 'w').write(today)
    if PROBLEMS:
        log('ПРОБЛЕМЫ: ' + ' | '.join(PROBLEMS))
        notify('Что не так:\n\n' + '\n'.join('• ' + x for x in dict.fromkeys(PROBLEMS))
               + '\n\nПодробно: ' + os.path.join(HERE, 'autopilot.log')
               + '\nОстальное автопилот повторит при следующем запуске.')
    try:                                         # уборка вкладок — общий модуль с соседним автопилотом (тот же Chrome); необязателен
        if CFG.get('tabs_module_dir'):
            sys.path.insert(0, CFG['tabs_module_dir']); import tabs; tabs.tidy_after(tabs.NA_LOCK, (CFG['cdp_port'],))
    except Exception:
        pass
    log('=== готово ===')
