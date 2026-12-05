# Проверка звучания: распознаём озвучку готового ролика (Groq whisper-large-v3) и сверяем со сценарием.
# Ловит то, что слышит зритель: «нейросет мягкий знак», слово прочитано по буквам, исковеркано или пропало.
# Ударение распознавание не видит — его держим словарём (style.json pron), этот проверщик ловит поломки слов.
import difflib, json, os, re, subprocess, sys, uuid, urllib.request
import datetime as dt

SPELL = re.compile(r'мягк\w* знак|тв[её]рд\w* знак|\bзнак ударения\b')
NUM = {'0': 'ноль'}


def _keys():
    """Ключи Groq: config.json groq_api_keys (список, перебор по кругу при сбое) или переменная GROQ_API_KEY"""
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        keys = list(json.load(open(os.path.join(here, 'config.json'), encoding='utf-8')).get('groq_api_keys') or [])
    except (OSError, ValueError):
        keys = []
    return [k for k in keys + [os.environ.get('GROQ_API_KEY', '')] if k]


def transcribe(video):
    mp3 = os.path.splitext(video)[0] + '.qa.mp3'
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', video, '-vn', '-ac', '1', '-b:a', '64k', mp3], check=True, creationflags=0x08000000)
    b = uuid.uuid4().hex
    body = b''.join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                    for k, v in (('model', 'whisper-large-v3'), ('language', 'ru'), ('response_format', 'json'), ('temperature', '0')))
    body += (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.mp3"\r\nContent-Type: audio/mpeg\r\n\r\n'.encode()
             + open(mp3, 'rb').read() + f'\r\n--{b}--\r\n'.encode())
    os.remove(mp3)
    err = None
    for k in _keys():
        try:
            r = urllib.request.Request('https://api.groq.com/openai/v1/audio/transcriptions', body,
                                       {'Authorization': 'Bearer ' + k, 'Content-Type': f'multipart/form-data; boundary={b}', 'User-Agent': 'Mozilla/5.0'})
            return json.load(urllib.request.urlopen(r, timeout=300))['text']
        except Exception as e:
            err = e
    raise RuntimeError(f'распознавание не сработало: {err}')


def words(t):
    t = t.lower().replace('ё', 'е')
    t = re.sub(r'video\s*-?\s*ri[lc]+s|видео\s*-?\s*рилс', 'видеорилс', t)   # распознавание пишет латиницей/раздельно — то же слово
    return [w for w in re.findall(r'[a-zа-я0-9]+', t)]


def check(video, script=None):
    """→ (ok, проблемы, что услышано). script — текст сценария (сцены через пробел) или None (только грубые поломки)"""
    heard = transcribe(video)
    probs = [f'читает знак вслух: «{m.group(0)}»' for m in SPELL.finditer(heard.lower())]
    if script:
        a, h = words(script), words(heard)
        sm = difflib.SequenceMatcher(None, a, h, autojunk=False)
        for op, i1, i2, j1, j2 in sm.get_opcodes():
            if op == 'equal':
                continue
            want, got = ' '.join(a[i1:i2]), ' '.join(h[j1:j2])
            if any(c.isdigit() for c in want + got):          # «30» ↔ «тридцать» — не ошибка
                continue
            if op == 'replace' and difflib.SequenceMatcher(None, want, got).ratio() >= 0.75:
                continue                                       # окончание/буква — распознавание, не голос
            if op == 'insert' and len(got) <= 3 or op == 'delete' and len(want) <= 3:
                continue                                       # короткие «и/в/а» распознавание теряет само
            probs.append(f'в сценарии «{want}» → слышно «{got}»' if want else f'лишнее: «{got}»' if op == 'insert' else f'не слышно: «{want}»')
        ratio = sm.ratio()
        if ratio < 0.8:
            probs.append(f'совпадение с текстом всего {ratio:.0%}')
    bad = [p for p in probs if p.startswith(('читает знак', 'совпадение'))] or len(probs) >= 3
    return not bad, probs, heard


if __name__ == '__main__':                       # python qa.py — проверить все ролики в очереди, что ещё не вышли
    sys.stdout.reconfigure(encoding='utf-8')
    here = os.path.dirname(os.path.abspath(__file__))
    cfg = json.load(open(os.path.join(here, 'config.json'), encoding='utf-8'))
    st = json.load(open(os.path.join(here, 'state.json'), encoding='utf-8'))
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).isoformat()
    only = set(sys.argv[1:])
    res = {}
    for i in st['items']:
        if (only and i['id'] not in only) or (not only and i['at'] < now):
            continue
        v = os.path.join(cfg['video_dir'], i['id'] + '.mp4')
        sc = ' '.join(s['t'] for s in i.get('scenes') or []) or None
        try:
            ok, probs, heard = check(v, sc)
        except Exception as e:
            print(i['id'], 'ОШИБКА', e); continue
        res[i['id']] = {'ok': ok, 'probs': probs, 'heard': heard, 'at': i['at'], 'topic': i['topic']}
        print(f"{'✅' if ok else '❌'} #{i['id']} {i['at'][5:16]} {i['topic'][:50]}" + ''.join('\n     - ' + p for p in probs), flush=True)
    json.dump(res, open(os.path.join(here, 'qa_report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
