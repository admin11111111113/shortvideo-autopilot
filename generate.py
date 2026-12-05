# Новые ролики: тема+сценарий от ИИ (ключ Gemini из настроек Лайт) → сборка движком Лайт → очередь
import importlib.util, json, os, random, re, shutil, sys, time, traceback
import datetime as dt
from datetime import datetime
from common import CFG, HERE, MSK, log, load, save, next_slot, VIDEO_DIR
import hookfx

STYLE = json.load(open(os.path.join(HERE, 'style.json'), encoding='utf-8'))   # плашки, произношения
BADGES = ['ticker', 'fire', 'glass', 'sticker', 'neon']
SUB_STYLES = [0, 1, 2, 3, 4, 5, 6, 8, 10, 16, 17, 18, 19, 21, 22]   # стили субтитров Лайт; подряд не повторяются
ENDINGS = [                                      # концовка ролика: каждый раз случайная, чтобы не приедалась
    'А этот ролик собран в ВидеоРилс за пару минут. Заходи и попробуй бесплатно.',
    'Кстати, этот ролик сделал ВидеоРилс. Попробуй бесплатно — ссылка в профиле.',
    'Этот ролик я не монтировал — его собрал ВидеоРилс. Заходи, попробуй бесплатно.',
    'Озвучка, видео и субтитры — всё сделал ВидеоРилс. Попробуй сам, это бесплатно.',
    'Хочешь так же? Этот ролик собран в ВидеоРилс. Заходи и попробуй бесплатно.',
    'Ролик собран в ВидеоРилс без монтажёра. Попробуй бесплатно, ссылка в профиле.',
    'Весь этот ролик сделал ВидеоРилс за минуту. Заходи, пробуй бесплатно.',
    'Сделано в ВидеоРилс. Свой ролик соберёшь за пару минут — попробуй бесплатно.',
    'Такие ролики собирает ВидеоРилс. Заходи и сделай свой бесплатно.',
    'Монтаж? Не нужен. Этот ролик собрал ВидеоРилс. Попробуй бесплатно.',
    'Этот ролик — из ВидеоРилс. Текст на входе, готовое видео на выходе. Попробуй бесплатно.',
    'Собрал этот ролик в ВидеоРилс, пока пил чай. Попробуй бесплатно — ссылка в профиле.',
    'А теперь секрет: этот ролик сделал ВидеоРилс. Заходи и попробуй бесплатно.',
    'Ролик целиком собран в ВидеоРилс. Свой первый сделаешь бесплатно — заходи.',
    'Без камеры и без монтажа — это ВидеоРилс. Попробуй бесплатно, ссылка в профиле.',
    'Хочешь свой канал с такими роликами? ВидеоРилс соберёт их за тебя. Попробуй бесплатно.',
]

PROMPT = """Ты автор коротких вертикальных роликов (Shorts/Reels/TikTok) на русском для канала про {niche}.
Придумай ОДНУ новую тему и напиши сценарий ролика на 30–45 секунд.

Темы, которые УЖЕ были (не повторяй их и не бери очень похожие):
{used}

Требования:
- тема — конкретный удивительный факт, понятный без контекста. ЧЕРЕДУЙ: животные, тело человека, природа, космос, история; психология/«эффект мозга» — не чаще 1 ролика из 3 (именно такие факты про осьминога, мёд, зевоту, красные машины у нас набирали по 1000+, а однотипные «почему мы…» про психологию — по 0–3). Заголовок до 70 символов; НЕ начинай с «Почему мы», если в последних 5 темах это уже было — бери парадоксальную цифру или прямое утверждение;
- зритель — обычный человек, НЕ блогер: НЕ бери темы про блогинг, ролики, Shorts, алгоритмы, монтаж, подписчиков, нейросети для контента, а также уловки магазинов, цены и скидки — они у нас проваливаются;
- 6–7 коротких сцен (картинка меняется каждые 3–5 секунд); первая сцена — хук именно по этой теме. Приём хука этого ролика: {hook_move}. Хук — сразу суть, без «привет» и «сегодня расскажу»;
- "hook" — надпись крупно сверху кадра на первые 3 секунды: 2–6 слов, НЕ повтор первой фразы, а её усиление (интрига, цифра, вызов);
- текст сцены ("t") — 1–2 коротких разговорных предложения, без эмодзи, без хэштегов, без слова «подписывайся»;
- последняя сцена — неожиданный вывод или как это использовать в жизни (без призывов и рекламы — концовку допишем сами);
- "q" — запрос для поиска стокового видео на английском, 2–5 слов, конкретная картинка (предмет, действие, место), без имён знаменитостей;
- "kw" — 1–3 ключевых слова из текста этой сцены ЗАГЛАВНЫМИ буквами;
- факты должны быть правдивыми, без выдуманных цифр.
{lessons}

Ответь ТОЛЬКО JSON без пояснений, по схеме:
{{"topic": "...", "hook": "...", "scenes": [{{"t": "...", "q": "...", "kw": "..."}}]}}"""


def lite():
    sys.path.insert(0, CFG['lite_dir'])
    os.chdir(CFG['lite_dir'])
    spec = importlib.util.spec_from_file_location('lite_app', os.path.join(CFG['lite_dir'], 'app.py'))
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    app.save_settings = lambda *a, **k: None        # настройки пользователя Лайт не трогаем
    api = app.Api()
    api._ask_edge_choice = lambda *a, **k: {'action': 'wait'}
    api._user_pron = dict(getattr(api, '_user_pron', {}) or {})
    api._user_pron.update(STYLE.get('pron', {}))
    api._rebuild_pron()
    # ударение-акут перед «ь/ъ» Edge ломает: «нейросе́ть» читал как «нейросет мягкий знак» — такие слова голосу отдаём чистыми
    for k, f in list(api._TTS_FIX.items()):
        if re.search('́[^аеёиоуыэюя]*[ьъ]', f):
            api._TTS_FIX[k] = k
    api.promo_on = True
    api.hook_cover = False
    _delay_promo()
    return app, api


def _analysis():
    """Ежедневный разбор статистики (внешний скрипт аналитики → JSON, путь в config: analysis_json), раздел 'vr'"""
    return json.load(open(CFG.get('analysis_json') or '', encoding='utf-8')).get('vr', {})


PROMO_FROM = 3.0    # промо-плашка «ролик сделал ИИ / videorils.com» с 1-го кадра = сигнал «реклама» → 70% листали в первую секунду (удержание YouTube 26–57%, 31.10).
                    # Первые 3 с — только крючок; плашка выезжает своей анимацией с 3-й секунды


def _delay_promo():
    import promo_badge as pb
    if getattr(pb, '_delayed', False):
        return
    make = pb._make

    class Blank:
        def tobytes(self):
            return bytes(pb.CW * pb.CH * 4)

    def delayed(*a, **k):
        p = make(*a, **k)
        frame = p.frame
        p.frame = lambda t: Blank() if t < PROMO_FROM else frame(t - PROMO_FROM)
        return p
    pb._make, pb._delayed = delayed, True


def lessons():
    """Уроки ежедневного разбора (config analysis_json → vr): правила сценариев и какие темы брать чаще/реже"""
    try:
        a = _analysis()
    except (OSError, ValueError):
        return ''
    out = ''
    if a.get('script_tips'):
        out += '\nУроки по цифрам прошлых роликов (учитывай):\n' + '\n'.join('- ' + t for t in a['script_tips'][:6])
    if a.get('topics_more'):
        out += '\nТемы, которые стрельнули (в приоритете — бери их и близкие): ' + ', '.join(a['topics_more'][:12])
    if a.get('topics_less'):
        out += '\nТемы, которые провалились (НЕ бери их и похожие): ' + ', '.join(a['topics_less'][:8])
    if a.get('best'):                            # залетевшие ролики — повторяй ПРИЁМ (крючок/угол), не тему слово в слово
        out += '\nЗалетели (возьми их приём, не копируй тему): ' + '; '.join(f"«{b.get('title', '')}» — {b.get('why', '')}" for b in a['best'][:4])
    if a.get('worst'):
        out += '\nПровалились (не повторяй их ошибку): ' + '; '.join(f"«{b.get('title', '')}» — {b.get('why', '')}" for b in a['worst'][:3])
    return out


def prefer(axis, options, fallback):
    """Разбор дня (analysis.json → vr.apply) выбрал по цифрам лучший вариант оси — берём его в 2 роликах из 3,
    третий идёт обычной очередью без повторов, чтобы проверять и другие"""
    try:
        v = (_analysis().get('apply') or {}).get(axis)
    except (OSError, ValueError):
        v = None
    return v if v in options and random.random() < 2 / 3 else fallback


def pain_weights():
    """Из разбора дня: какие боли контент-плана заходят (брать чаще) и какие провалились (реже)"""
    try:
        a = _analysis()
        return set(a.get('pains_more') or []), set(a.get('pains_less') or [])
    except (OSError, ValueError):
        return set(), set()


def _lab():
    """Общий редактор сценариев (script_lab.py из папки config script_lab_dir) — тот же, что у соседнего автопилота"""
    try:
        d = CFG.get('script_lab_dir')
        if d and d not in sys.path:
            sys.path.append(d)
        import script_lab
        return script_lab
    except Exception as e:
        log('  редактор сценария недоступен:', e)
        return None


def _edit(api, prompt, v, sc):
    """Хук первой сцены, штампы ИИ, длинные фразы → один круг правки тем же ИИ; берём, только если замечаний стало меньше"""
    lab = _lab()
    if not lab:
        return sc, v
    issues = lab.review_scenes({'scenes': sc})
    if not issues:
        return sc, v
    log('  редактор:', ' / '.join(issues)[:300])
    fix = (prompt + '\n\nТВОЙ ЧЕРНОВИК:\n' + json.dumps({'topic': v['topic'], 'hook': v.get('hook', ''), 'scenes': sc}, ensure_ascii=False)
           + '\n\nЗАМЕЧАНИЯ РЕДАКТОРА — исправь их, тему и факты не меняй, сцен столько же или ±1:\n- ' + '\n- '.join(issues)
           + '\nПервая фраза — до 10 слов: конкретная деталь или цифра + загадка/контраст. Пиши как живой человек рассказывает другу, без канцелярита.'
           + '\nОтветь ТОЛЬКО JSON по той же схеме.')
    try:
        ok, out = api._ai_call(fix, max_tokens=3000)
        m = re.search(r'\{.*\}', out or '', re.S) if ok else None
        v2 = json.loads(m.group(0)) if m else {}
        sc2 = [s for s in v2.get('scenes', []) if s.get('t') and s.get('q')
               and not re.search(r'(?i)видеорилс|videorils|подпис', s['t'])]   # проба 11.11: ИИ сам дописал рекламную сцену — концовку ставим мы
        if (4 <= len(sc2) <= 9 and len(sc2) >= len(sc) - 1 and sum(len(s['t'].split()) for s in sc2) >= 40 and sum(len(s['t'].split()) <= 3 for s in sc2) <= 1
                and len(lab.review_scenes({'scenes': sc2})) < len(issues)):
            v2['topic'] = v['topic']
            log('  редактор: правка принята')
            return sc2, v2
        log('  редактор: правка не лучше — оставляю черновик')
    except Exception as e:
        log('  редактор: правка не вышла —', str(e)[:120])
    return sc, v


def write_script(api, used, topic=None, pain=None):
    move = prefer('hook_move', hookfx.HOOK_MOVES, hookfx.pick([i.get('hook_move') for i in load()['items']], hookfx.HOOK_MOVES, 8))
    lab = _lab()
    prompt = PROMPT.format(niche=CFG['niche'], used='\n'.join('- ' + u for u in used[-150:]) or '- (пока нет)',
                           lessons=lessons() + ((lab and lab.titles_retention('vr')) or ''), hook_move=move)
    if pain:                                     # тема из контент-плана: ролик бьёт по конкретной боли зрителя
        prompt = prompt.replace('Требования:', f"Боль зрителя, по которой бьёт ролик: «{pain['pain']}». Цель: {pain['aim']}.\n\nТребования:", 1)
    if topic:                                    # пересборка: тема уже задана (слот и заголовок на площадках те же)
        prompt = prompt.replace('Придумай ОДНУ новую тему и напиши', f'Тема задана: «{topic}». Оставь её дословно в "topic" и напиши')
        used = []
    for attempt in range(5):
        ok, out = api._ai_call(prompt, max_tokens=3000)
        if not ok:                             # Gemini часто 503 «перегружен» — ждём дольше с каждой попыткой
            log('  ИИ ошибка:', str(out)[:150]); time.sleep(60 * 2 ** attempt); continue
        m = re.search(r'\{.*\}', out, re.S)
        try:
            v = json.loads(m.group(0))
            sc = [s for s in v['scenes'] if s.get('t') and s.get('q')]
            low = {u.lower() for u in used}
            short = sum(len(s['t'].split()) <= 3 for s in sc)   # #84: ИИ положил ключевое слово вместо текста сцены — ролик 18с из одних слов
            if (4 <= len(sc) <= 9 and v['topic'].strip() and v['topic'].strip().lower() not in low
                    and short <= 1 and sum(len(s['t'].split()) for s in sc) >= 40):
                sc, v = _edit(api, prompt, v, sc)       # 11.11 редактор: слабый хук / канцелярит / длинные фразы → 1 круг правки
                sc[-1]['t'] = sc[-1]['t'].rstrip() + ' ' + random.choice(ENDINGS)   # концовка — случайная из списка
                return {'topic': topic or v['topic'].strip(), 'scenes': sc, 'hook': str(v.get('hook') or '').strip()[:60], 'hook_move': move}
            why = 'не прошёл проверку (число сцен/длина/повтор темы)'
        except Exception as e:
            why = f'{type(e).__name__}: {str(e)[:80]}'
        log('  ИИ вернул не тот формат, повтор —', why)
    return None


def hist(line):
    with open(CFG['history'], 'a', encoding='utf-8') as f:
        f.write(line + '\n')


def build(app, api, vid, v, clean=False):
    fix = dict(api._TTS_FIX)
    if clean:                                    # повторная сборка: словарь ударений выключен (слова как есть)
        api._TTS_FIX.update({k: k for k in fix})
    try:
        return _build(app, api, vid, v, clean)
    finally:
        api._TTS_FIX.clear(); api._TTS_FIX.update(fix)


def _build(app, api, vid, v, clean):
    api.promo_style = random.choice(BADGES)
    api.promo_phrases = random.choice(STYLE['phrase_sets'])
    api.reel_seconds = random.choice([30, 35, 40, 45])
    api._reset_scene_media(drop_locked=True)
    api._reel_used_clips = set()
    api.reel_scenes = [{'text': s['t'], 'orig_text': s['t'], 'query': s['q'], 'kw': s.get('kw', ''),
                        'clip': '', 'preview': ''} for s in v['scenes']]
    api.reel_caption = ''
    api.reel_hashtags = ''
    api.reel_topic = ''
    api._session_hooks = []
    api.scene_previews_all()
    if not api._prep_preview_scenes():
        raise RuntimeError('пустой сценарий')
    recent = load()['items']
    sub = prefer('sub', SUB_STYLES, hookfx.pick([i.get('sub') for i in recent], SUB_STYLES, 5))
    v['sub'], v['hook_look'] = sub, prefer('hook_look', hookfx.HOOK_LOOKS, hookfx.pick([i.get('hook_look') for i in recent], [x for x in hookfx.HOOK_LOOKS if x != 'none'], 3))   # без крючка первая секунда пустая
    path = api._build_reel_worker(sub, batch=True, out_name=f'autopilot_{vid}.mp4')
    if not path or not os.path.exists(path):
        raise RuntimeError('сборка не вернула файл')
    import qa                                    # слушаем готовый ролик: голос не должен коверкать слова
    script = ' '.join(s['t'] for s in v['scenes'])
    ok, probs, _ = qa.check(path, script)
    if not ok and not clean:
        log('  звучание не прошло проверку (' + '; '.join(probs[:3]) + ') — пересобираю чистым голосом без ударений')
        os.remove(path)
        return build(app, api, vid, v, clean=True)
    if not ok:
        raise RuntimeError('звучание не прошло проверку: ' + '; '.join(probs[:3]))
    v['qa'] = probs
    dst = os.path.join(VIDEO_DIR, f'{vid}.mp4')
    hookfx.burn(path, dst, v['hook_look'], v.get('hook'))   # надпись-хук сверху, первые ~3 с
    dur = float(app.ffprobe_duration(dst))
    hist(f"| {vid} | {vid}.mp4 | {v['topic']} | {dur:.0f} с | {api.promo_style} | {sub} · {v['hook_look']} | ✅ автопилот {datetime.now():%d.%m %H:%M} |")
    return dur


def run(limit):
    """Достраивает очередь, чтобы роликов хватало на keep_ahead_days вперёд."""
    horizon = dt.datetime.now(MSK) + dt.timedelta(days=CFG['keep_ahead_days'])
    probe = {'items': list(load()['items'])}
    need = 0
    while (t := next_slot(probe)) <= horizon:
        probe['items'].append({'at': t.isoformat()}); need += 1
    if CFG.get('keep_ahead_items'):              # 04.11: держим только N роликов в запасе — пока отложка больше, не генерируем
        now = dt.datetime.now(MSK)
        need = min(need, max(0, CFG['keep_ahead_items'] - sum(1 for i in load()['items'] if dt.datetime.fromisoformat(i['at']) > now and (i.get('posted') or {}).get('youtube') not in ('skip', 'deleted'))))   # 16.11: старые TT-only перезаливы (46–52, YT skip) считались запасом → с 11.11 ни одного нового ролика
    need = min(need, limit)
    if need <= 0:
        log('Генерация: роликов в очереди хватает'); return 0
    log(f'Генерация: нужно {need} новых')
    app, api = lite()
    import content_plan
    plan = content_plan.load()
    try:
        if CFG.get('content_plan', True): content_plan.extend(plan, api._ai_call, [i['topic'] for i in load()['items']], log=log)
    except Exception as e:
        log('  контент-план: дописать темы не вышло:', str(e)[:100])
    made = 0
    for _ in range(need):
        st = load()
        used = [i['topic'] for i in st['items']]
        pick = content_plan.next_topic(plan, *pain_weights()) if CFG.get('content_plan', True) else None   # план по болям блогеров выключен: такие темы не заходят   # тема из плана по болям (удачные — чаще); план кончился — ИИ придумает в рамках ниши
        v = write_script(api, used, pick['t'] if pick else None, pick)
        if not v:
            log('  не удалось получить сценарий — стоп на сегодня'); break
        vid = str(st['next_id'])
        t0 = time.time()
        try:
            dur = build(app, api, vid, v)
        except Exception as e:
            log(f'  сборка {vid} упала: {e}'); traceback.print_exc()
            hist(f"| {vid} | — | {v['topic']} | — | — | — | ❌ {str(e)[:80]} |")
            if pick: content_plan.mark(plan, pick['pain_id'], pick['t'], vid, ok=False)
            st['next_id'] += 1; save(st); continue
        st = load()
        slot = next_slot(st)
        st['items'].append({'id': vid, 'topic': v['topic'], 'at': slot.isoformat(), 'scenes': v['scenes'], 'qa': v.get('qa', []), 'posted': {},
                            'pain': pick['pain_id'] if pick else None, 'hook': v.get('hook'), 'hook_move': v.get('hook_move'),
                            'hook_look': v.get('hook_look'), 'sub': v.get('sub')})
        st['next_id'] = int(vid) + 1
        save(st); made += 1
        if pick: content_plan.mark(plan, pick['pain_id'], pick['t'], vid)
        log(f'  ✅ {vid} «{v["topic"]}» {dur:.0f}с за {time.time() - t0:.0f}с → {slot:%d.%m %H:%M} МСК')
    return made


def remake(ids):
    """Пересобрать ролики очереди (битое звучание): та же тема и тот же слот, новый сценарий, проверка звучания"""
    app, api = lite()
    for vid in ids:
        it = next(i for i in load()['items'] if i['id'] == vid)
        v = write_script(api, [], it['topic'])
        if not v:
            log(f'  #{vid}: сценарий не получен'); continue
        try:
            dur = build(app, api, vid, v)
        except Exception as e:
            log(f'  пересборка #{vid} упала: {e}'); continue
        st = load()
        for i in st['items']:
            if i['id'] == vid:
                i.update(scenes=v['scenes'], qa=v.get('qa', []), remade=datetime.now().isoformat(timespec='minutes'),
                         hook=v.get('hook'), hook_move=v.get('hook_move'), hook_look=v.get('hook_look'), sub=v.get('sub'))
        save(st)
        log(f'  ✅ #{vid} пересобран «{v["topic"]}» {dur:.0f}с')


if __name__ == '__main__':
    if sys.argv[1:2] == ['remake']:
        remake(sys.argv[2:]); sys.exit()
    run(int(sys.argv[1]) if len(sys.argv) > 1 else CFG['max_builds_per_run'])
