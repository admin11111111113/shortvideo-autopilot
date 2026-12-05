# Общее для автопилота: настройки, очередь роликов, журнал, Chrome с входами в площадки
import json, os, socket, subprocess, time, datetime as dt
import winpos

HERE = os.path.dirname(os.path.abspath(__file__))
_CFG_PATH = os.environ.get('AUTOPILOT_CONFIG') or os.path.join(HERE, 'config.json')
if not os.path.exists(_CFG_PATH):
    raise SystemExit('config.json not found: copy config.example.json to config.json and fill it in')
CFG = json.load(open(_CFG_PATH, encoding='utf-8'))
STATE = os.path.join(HERE, 'state.json')
LOGF = os.path.join(HERE, 'autopilot.log')
VN = dt.timezone(dt.timedelta(hours=7))
MSK = dt.timezone(dt.timedelta(hours=3))
VIDEO_DIR = CFG['video_dir']

CAPTION = "{topic}"                              # старый шаблон (одинаковый текст + ссылка у всех роликов) — YouTube перестал показывать, 03.11
TAG_POOL = ['факты', 'интересныефакты', 'наука', 'мозг', 'психология', 'природа', 'животные', 'тело', 'знания', 'этоинтересно', 'познавательно', 'космос']


TAG_RULES = [(r'животн|собак|кош|ворон|дельфин|осьмин|птиц|рыб|акул|пчел|муравь|слон|кит', ['животные', 'природа']),
             (r'тел[оау]|кров|серд|кож|зевот|щекот|глаз|рост|выше|тяжел|позвон|мышц|вкусн|чеш', ['тело', 'наука']),
             (r'космос|планет|звёзд|звезд|луна|солнц|марс', ['космос', 'наука']),
             (r'гор[аыеу]|океан|море|лес|вулкан|погод|мёд|мед\b|растен', ['природа', 'наука']),
             (r'истори|древн|век[аеу]?\b|римлян|египт', ['история', 'знания']),
             (r'мозг|памят|эффект|психолог|страх|боимся|сон|сны|засып|внимани|ищем|хотим', ['мозг', 'психология'])]

def item_tags(item):
    """3 тега по смыслу темы (не случайные): тема → 1–2 тега + общий"""
    import random, re
    tags = []
    for txt in (item.get('topic', '').lower(), str(item.get('scenes', ''))[:300].lower()):   # сначала по заголовку, сценарий — если в нём пусто
        for rx, tg in TAG_RULES:
            if re.search(rx, txt):
                tags += [t for t in tg if t not in tags]
            if len(tags) >= 2: break
        if tags: break
    rnd = random.Random(str(item.get('id')) + item.get('topic', ''))
    rest = [t for t in ('факты', 'интересныефакты', 'этоинтересно', 'познавательно', 'знания') if t not in tags]
    return (tags[:2] + rnd.sample(rest, 3))[:3]


def caption(item, shorts=False, tags=True):
    """Своё описание у каждого ролика: тема + первые фразы сценария + 3 разных тега; без ссылки и без одинакового текста"""
    import ast, random
    sc = item.get('scenes') or []
    if isinstance(sc, str):
        try: sc = ast.literal_eval(sc)
        except Exception: sc = []
    lead = ' '.join(s.get('t', '') for s in sc[:2]).strip()
    tg = ' '.join('#' + t for t in item_tags(item) + (['shorts'] if shorts else [])) if tags else ''
    return '\n\n'.join(x for x in (item['topic'], lead, tg) if x)


LINKS = {p: f'https://videorils.com/?utm_source={p}&utm_medium={m}&utm_campaign=exp30'
         for p, m in [('youtube', 'shorts'), ('vk', 'clips'), ('tiktok', 'video'), ('facebook', 'reels')]}


def log(*a):
    line = f'{dt.datetime.now():%d.%m %H:%M:%S} ' + ' '.join(str(x) for x in a)
    print(line, flush=True)
    with open(LOGF, 'a', encoding='utf-8') as f:
        f.write(line + '\n')


def load():
    try:
        return json.load(open(STATE, encoding='utf-8'))
    except FileNotFoundError:
        return {'items': [], 'next_id': 1}


def save(st):
    tmp = STATE + '.tmp'
    json.dump(st, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def at(item):
    return dt.datetime.fromisoformat(item['at'])


def video_path(item):
    return os.path.join(VIDEO_DIR, item['id'] + '.mp4')


def mark(st, item, platform, value='ok'):
    item.setdefault('posted', {})[platform] = value
    save(st)


def next_slot(st):
    """Ближайший свободный слот публикации: сначала дыры в уже расписанных днях (новый слот добавили), потом после очереди."""
    slots = [tuple(map(int, s.split(':'))) for s in CFG['slots_msk']]
    busy = {at(i).astimezone(MSK).replace(second=0, microsecond=0) for i in st['items']}
    now = dt.datetime.now(MSK) + dt.timedelta(hours=6)   # сборка 10 роликов + выкладка на 4 площадки идут ~2 ч: FB доходит последним, ближний слот успевал уйти (#78)
    day = now.date()
    while True:
        for h, m in slots:
            t = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=MSK)
            if t > now and t not in busy:
                return t
        day += dt.timedelta(days=1)


STAGE = {'submitted': False}    # загрузчик ставит True перед финальной кнопкой — после неё повтор = риск дубля


def submitting():
    STAGE['submitted'] = True


def open_page(pg, url, ready, tries=3):
    """Открыть страницу площадки и дождаться нужного элемента. Не ждём событие «load» —
    у TikTok/VK его держат трекеры и реклама минутами; при зависании — перезагрузка."""
    for k in range(tries):
        try:
            if k == 0: pg.goto(url, wait_until='domcontentloaded', timeout=90000)
            else: pg.reload(wait_until='domcontentloaded', timeout=90000)
            pg.wait_for_selector(ready, state='attached', timeout=60000)
            return
        except Exception as e:
            if k == tries - 1: raise
            log(f'  страница не открылась ({str(e).splitlines()[0][:80]}) — перезагружаю')
            time.sleep(10)


def chrome_up():
    try:
        socket.create_connection(('127.0.0.1', CFG['cdp_port']), timeout=2).close()
        return True
    except OSError:
        return False


def chrome_pid(port):
    """PID главного процесса Chrome на порту (любой, со звуком или без)"""
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-Command',
                              "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | Where-Object { $_.CommandLine -match "
                              f"'remote-debugging-port={port}' -and $_.CommandLine -notmatch '--type=' }} | "
                              "ForEach-Object { $_.ProcessId }"], capture_output=True, text=True, timeout=30).stdout.split()
        return int(out[0]) if out else None
    except Exception:
        return None


def unmuted_pid(port):
    """PID рабочего Chrome на порту, если он запущен БЕЗ --mute-audio (звук видео будил ночью)"""
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-Command',
                              "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | Where-Object { $_.CommandLine -match "
                              f"'remote-debugging-port={port}' -and $_.CommandLine -notmatch '--type=' -and $_.CommandLine -notmatch 'mute-audio' }} | "
                              "ForEach-Object { $_.ProcessId }"], capture_output=True, text=True, timeout=30).stdout.split()
        return int(out[0]) if out else None
    except Exception:
        return None


def ensure_chrome():
    """Окно Chrome с входами в YouTube/TikTok/VK/Facebook. Если закрыто — открываем. Запущено со звуком — перезапускаем без звука."""
    if chrome_up():
        pid = unmuted_pid(CFG['cdp_port'])
        if not pid:
            return
        log('Chrome был со звуком — перезапускаю без звука')
        subprocess.run(['taskkill', '/PID', str(pid), '/F'], capture_output=True)
        for _ in range(15):
            time.sleep(1)
            if not chrome_up(): break
    log('Chrome не запущен — открываю')
    subprocess.Popen([CFG['chrome'], f"--remote-debugging-port={CFG['cdp_port']}", '--mute-audio', *winpos.BG_FLAGS,
                      f"--user-data-dir={CFG['chrome_profile']}", 'about:blank'],
                     creationflags=0x00000008)          # DETACHED_PROCESS: не закрывается вместе со скриптом
    for _ in range(30):
        time.sleep(2)
        if chrome_up():
            time.sleep(5); return
    raise RuntimeError('Chrome не открылся')


def connect(p):
    try:
        br = p.chromium.connect_over_cdp(f"http://127.0.0.1:{CFG['cdp_port']}", timeout=90000)
    except Exception as e:                           # 04.11 окно зависло: порт отвечает, CDP нет — перезапуск (входы в профиле сохраняются)
        pid = chrome_pid(CFG['cdp_port'])
        if not pid: raise
        log(f'Chrome завис ({str(e).splitlines()[0][:60]}) — перезапускаю')
        subprocess.run(['taskkill', '/PID', str(pid), '/F'], capture_output=True)
        for _ in range(15):
            time.sleep(1)
            if not chrome_up(): break
        ensure_chrome()
        br = p.chromium.connect_over_cdp(f"http://127.0.0.1:{CFG['cdp_port']}", timeout=90000)
    winpos.hide(br)                                      # работаем за краем экрана — не мешаем человеку
    return br.contexts[0]



def tg_owner(text, who):
    """27.11 (владелец): каждая тревога автопилота — ещё и в Телеграм владельцу (окно на ПК он не видит).
    Токен бота и chat_id — из config.json (telegram_bot_token / telegram_chat_id); пусто — не шлём."""
    import threading, urllib.request, urllib.parse, json as _j, time as _t
    token, chat = CFG.get('telegram_bot_token') or os.environ.get('AUTOPILOT_TG_TOKEN'), CFG.get('telegram_chat_id') or os.environ.get('AUTOPILOT_TG_CHAT')
    if not token or not chat:
        return
    def _send():
        try:
            d = urllib.parse.urlencode({'chat_id': chat, 'text': f'⚠️ {who}\n\n{text}'[:3900],
                                        'disable_web_page_preview': 'true'}).encode()
            for _ in range(3):
                try:
                    if _j.load(urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", d, timeout=30)).get('ok'):
                        return
                except Exception:
                    pass
                _t.sleep(20)
        except Exception:
            pass
    threading.Thread(target=_send).start()


def notify(text):
    """Окно поверх всех окон с проблемами автопилота (не ждём, пока его закроют)."""
    tg_owner(text, 'Автопилот VideoRils')
    ps = os.path.join(HERE, 'notify.ps1')
    body = text.replace("'", "''")
    with open(ps, 'w', encoding='utf-8-sig') as f:
        f.write("Add-Type -AssemblyName System.Windows.Forms\n"
                "$f = New-Object System.Windows.Forms.Form -Property @{TopMost=$true}\n"
                f"[System.Windows.Forms.MessageBox]::Show($f, '{body}', 'Автопилот VideoRils', 'OK', 'Warning') | Out-Null\n")
    subprocess.Popen(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', ps],
                     creationflags=0x08000000)          # CREATE_NO_WINDOW


def set_file(loc, path, timeout=300000):
    """22.11: Playwright через CDP не передаёт файлы >50 МБ («not co-located», #134 59 МБ падал везде).
    Хром на этом же ПК — большие файлы отдаём ему путём через CDP DOM.setFileInputFiles."""
    path = os.path.abspath(path)
    if os.path.getsize(path) < 45 * 1024 * 1024:
        return loc.set_input_files(path, timeout=timeout)
    loc.wait_for(state='attached', timeout=60000)
    loc.evaluate("e => e.setAttribute('data-ap-up', '1')")
    pg = loc.page
    cdp = pg.context.new_cdp_session(pg)
    try:
        r = cdp.send('Runtime.evaluate', {'expression': """(() => { const walk = (root) => { const e = root.querySelector('[data-ap-up]'); if (e) return e;
            for (const n of root.querySelectorAll('*')) if (n.shadowRoot) { const f = walk(n.shadowRoot); if (f) return f; } return null; }; return walk(document); })()"""})
        oid = r['result'].get('objectId')
        if not oid:
            raise RuntimeError('не нашёл input[type=file] для загрузки')
        cdp.send('DOM.setFileInputFiles', {'files': [path], 'objectId': oid})
    finally:
        cdp.detach()
