# Тест 04.11: короткие ролики-петли 7–10 с (только YouTube, 1 в день в 10:00 МСК) — конец перетекает в начало
#   python loops.py build N      — собрать N петель и поставить в очередь (YouTube-only)
#   python loops.py one          — собрать одну пробную в папку shots (без очереди)
import json, os, random, re, subprocess, sys, time
import datetime as dt
from common import CFG, HERE, MSK, log, load, save, VIDEO_DIR
import generate as g

SLOT = (10, 0)                                   # время выхода петли, МСК (обычные ролики идут вечером)
XF = 0.4                                        # склейка конца с началом, с

PROMPT = """Ты автор коротких вертикальных роликов-петель (YouTube Shorts) на русском для канала про {niche}.
Придумай ОДНУ новую тему и напиши текст ролика на 7–9 секунд (16–22 слова всего).

Темы, которые УЖЕ были (не повторяй):
{used}

Это ПЕТЛЯ: ролик крутится по кругу, и последняя фраза должна грамматически и по смыслу ПЕРЕТЕКАТЬ в первую, чтобы зритель не заметил стык и посмотрел ещё раз.
Приём: последняя фраза обрывается на связке («…и всё потому, что», «…а знаешь, почему?», «…и именно поэтому»), а первая фраза ролика — её продолжение и одновременно сильный хук.
Пример стыка (НЕ копируй тему): начало «У осьминога три сердца.» … конец «…и вот почему, если коротко:» → снова «У осьминога три сердца.»

Требования:
- тема — один удивительный правдивый факт про животных, тело, природу, космос или историю, понятный без контекста; НЕ про блогинг, нейросети, магазины;
- ровно 2 сцены: "t" — текст сцены (первая — хук-факт, вторая — неожиданное следствие + связка в конце), без эмодзи, хэштегов и призывов;
- ВЕСЬ текст — одно-два предложения на одном дыхании: внутри только запятые и тире, точка максимум одна (на точке голос делает паузу почти в секунду — для петли это смерть);
- "q" — запрос стокового видео на английском, 2–4 слова; ОБЕ сцены — один и тот же объект в одном месте (чтобы картинка на стыке совпадала);
- "kw" — 1–2 ключевых слова сцены ЗАГЛАВНЫМИ;
- "topic" — заголовок до 60 символов, интрига без ответа, НЕ начинай с «Почему мы».

Ответь ТОЛЬКО JSON: {{"topic": "...", "scenes": [{{"t": "...", "q": "...", "kw": "..."}}, {{"t": "...", "q": "...", "kw": "..."}}]}}"""


def write(api, used):
    prompt = PROMPT.format(niche=CFG['niche'], used='\n'.join('- ' + u for u in used[-150:]))
    for attempt in range(5):
        ok, out = api._ai_call(prompt, max_tokens=1500)
        if not ok:
            log('  ИИ ошибка:', str(out)[:150]); time.sleep(30 * 2 ** attempt); continue
        try:
            v = json.loads(re.search(r'\{.*\}', out, re.S).group(0))
            sc = [s for s in v['scenes'] if s.get('t') and s.get('q')]
            words = sum(len(s['t'].split()) for s in sc)
            if len(sc) == 2 and 13 <= words <= 26 and v['topic'].strip().lower() not in {u.lower() for u in used}:
                return {'topic': v['topic'].strip(), 'scenes': sc}
            why = 'не прошёл проверку (число сцен/длина/повтор темы)'
        except Exception as e:
            why = f'{type(e).__name__}: {str(e)[:80]}'
        log('  ИИ вернул не тот формат, повтор —', why)
    return None


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode:
        raise RuntimeError(r.stderr[-400:])
    return r.stderr


def speech_end(path):
    """Конец голоса: хвост тишины после последнего слова срезаем, иначе на стыке пауза"""
    err = _run(['ffmpeg', '-hide_banner', '-i', path, '-af', 'silencedetect=n=-35dB:d=0.25', '-f', 'null', '-'])
    h, m, s = re.search(r'Duration: (\d+):(\d+):([\d.]+)', err).groups()
    dur = int(h) * 3600 + int(m) * 60 + float(s)
    starts = [float(x) for x in re.findall(r'silence_start: ([\d.]+)', err)]
    ends = [float(x) for x in re.findall(r'silence_end: ([\d.]+)', err)]
    tail = starts[-1] if starts and (len(ends) < len(starts) or ends[-1] >= dur - 0.05) else dur
    head = ends[0] if ends and starts and starts[0] < 0.05 else 0.0
    return head, tail, dur


def make_loop(src, dst):
    """Петля: берём [head .. tail+0.12], конец плавно (XF) перетекает в первый кадр — последний кадр = первому"""
    head, tail, dur = speech_end(src)
    a, b = 0.0, min(dur, tail + 0.12)            # начало не режем: 04.11 срезало первое «У»
    L = b - a
    fc = (f"[0:v]trim={a}:{b},setpts=PTS-STARTPTS,split[v1][v2];"
          f"[v2]trim=0:{XF},setpts=PTS-STARTPTS[head];"
          f"[v1][head]xfade=transition=fade:duration={XF}:offset={L - XF:.3f}[v];"
          f"[0:a]atrim={a}:{b},asetpts=PTS-STARTPTS,afade=t=in:d=0.04,afade=t=out:st={L - 0.06:.3f}:d=0.06[aa]")
    _run(['ffmpeg', '-y', '-hide_banner', '-i', src, '-filter_complex', fc, '-map', '[v]', '-map', '[aa]',
          '-c:v', 'libx264', '-preset', 'medium', '-crf', '19', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k',
          '-movflags', '+faststart', dst])
    return L


def build_one(app, api, vid, v, out):
    api.promo_on = False                         # плашка выезжает с 3-й с — на стыке петли прыгала бы
    api.promo_style = 'none'
    api.reel_seconds = 8
    api._reset_scene_media(drop_locked=True)
    api._reel_used_clips = set()
    text = ' '.join(s['t'].strip() for s in v['scenes'])   # одна сцена = один клип и один голос: на стыке сцен была пауза 0.6 с и смена картинки
    api.reel_scenes = [{'text': text, 'orig_text': text, 'query': v['scenes'][0]['q'],
                        'kw': ' '.join(s.get('kw', '') for s in v['scenes']).strip(), 'clip': '', 'preview': ''}]
    api.reel_caption = api.reel_hashtags = api.reel_topic = ''
    api._session_hooks = []
    api.scene_previews_all()
    if not api._prep_preview_scenes():
        raise RuntimeError('пустой сценарий')
    sub = random.choice(g.SUB_STYLES)
    path = api._build_reel_worker(sub, batch=True, out_name=f'autopilot_loop_{vid}.mp4')
    if not path or not os.path.exists(path):
        raise RuntimeError('сборка не вернула файл')
    import qa
    ok, probs, _ = qa.check(path, ' '.join(s['t'] for s in v['scenes']))
    if not ok:
        raise RuntimeError('звучание не прошло проверку: ' + '; '.join(probs[:3]))
    v['sub'], v['hook_look'] = sub, 'none'
    return make_loop(path, out)


def slots(n):
    """Свободные дни для петель в 10:00 МСК, начиная с завтра"""
    taken = {g_.date() for g_ in (dt.datetime.fromisoformat(i['at']).astimezone(MSK) for i in load()['items'] if i.get('loop'))}
    day = dt.datetime.now(MSK).date() + dt.timedelta(days=1)
    out = []
    while len(out) < n:
        if day not in taken:
            out.append(dt.datetime(day.year, day.month, day.day, *SLOT, tzinfo=MSK))
        day += dt.timedelta(days=1)
    return out


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'one'
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    app, api = g.lite()
    for t in (slots(n) if mode == 'build' else [None] * n):
        st = load()
        v = write(api, [i['topic'] for i in st['items']])
        if not v:
            log('петля: нет сценария'); break
        vid = str(st['next_id'])
        out = os.path.join(VIDEO_DIR, f'{vid}.mp4') if mode == 'build' else os.path.join(HERE, 'shots', f'loop_test_{vid}.mp4')
        try:
            L = build_one(app, api, vid, v, out)
        except Exception as e:
            log(f'петля {vid} упала: {e}'); st['next_id'] += 1; save(st); continue
        st = load()
        st['next_id'] = int(vid) + 1
        if mode == 'build':
            st['items'].append({'id': vid, 'topic': v['topic'], 'at': t.isoformat(), 'scenes': v['scenes'], 'loop': True,
                                'sub': v['sub'], 'hook_look': 'none', 'posted': {'tiktok': 'skip', 'vk': 'skip', 'facebook': 'skip'}})
        save(st)
        log(f'  🔁 петля {vid} «{v["topic"]}» {L:.1f}с → {t:%d.%m %H:%M} МСК' if t else f'  🔁 петля {vid} «{v["topic"]}» {L:.1f}с → {out}')
        print(json.dumps(v, ensure_ascii=False))


if __name__ == '__main__':
    main()
