# Статья в Дзен к каждому ролику: Дзен платит за ЧТЕНИЕ статей (не за просмотры роликов), поэтому текст должен дочитываться.
# Текст пишет ИИ (Gemini через Лайт) по сценарию ролика, картинки — 2 кадра из самого ролика без плашки и субтитров.
import os, re, json, time, subprocess
from common import HERE, video_path, log, open_page, submitting

SITE = 'videorils.com/?utm_source=dzen&utm_medium=article'
PROMPT = """Ты — автор научно-популярного канала в Дзене. Пиши статью, которую ДОЧИТЫВАЮТ до конца: Дзен платит автору за время чтения.
Тема: «{topic}»
Короткий сценарий ролика на эту тему (опора по фактам, но статья глубже и шире): {script}

Требования к тексту:
- 3500–5000 знаков, грамотный живой русский язык, без канцелярита, без воды и повторов; короткие абзацы по 2–4 предложения;
- заголовок до 90 знаков: интрига или вопрос, без капса и без обмана — ВСЁ, что обещает заголовок, прямо раскрыто в тексте (никаких «инопланетян», «магии» и сравнений, которые статья не объясняет);
- первый абзац (лид) — 2–3 предложения: узнаваемая ситуация из жизни читателя и обещание объяснения; без «в этой статье мы рассмотрим»;
- 4–6 разделов с подзаголовками; в каждом разделе новая мысль: механизм, пример из жизни, неожиданный поворот, что с этим делать;
- держи интригу: в конце раздела — крючок к следующему (вопрос или «но есть нюанс»), раскрывай главное объяснение не сразу;
- ТОЛЬКО правдивые факты. Не выдумывай цифры, проценты, годы, названия исследований и имена учёных; если не уверен в точной цифре — пиши без неё. Общеизвестные эффекты (например, эффект Зейгарник) называть можно;
- финал: если тема про психологию, поведение, тело или деньги — практическая польза (как применить в жизни); если про животных, природу, космос или историю — самый неожиданный вывод, БЕЗ натянутой морали и «уроков» для читателя;
- в самом конце — один вопрос читателям, на который хочется ответить в комментариях;
- не упоминай нейросети, ИИ, ролики и видео; без эмодзи, без хэштегов, без ссылок.

Ответь ТОЛЬКО JSON без пояснений:
{{"title": "...", "lead": "...", "sections": [{{"h": "подзаголовок", "p": ["абзац", "абзац"]}}], "outro": "вывод и польза", "question": "вопрос читателям"}}"""


def write(api, item, tries=2):
    """→ dict статьи или None (ИИ занят — попробуем в следующий проход)"""
    script = ' '.join(s.get('t', '') for s in item.get('scenes') or [])
    script = re.sub(r'\s*(Ролик целиком|Этот ролик|Без камеры|Хочешь свой канал|Такой ролик).*$', '', script)   # концовка про ВидеоРилс статье не нужна
    for k in range(tries):
        ok, out = api._ai_call(PROMPT.format(topic=item['topic'], script=script[:2500] or '(нет)'), max_tokens=8000)
        if not ok:
            log('  статья: ИИ ошибка', str(out)[:120]); time.sleep(30 * (k + 1)); continue
        try:
            a = json.loads(re.search(r'\{.*\}', out, re.S).group(0))
            n = len(a['lead']) + sum(len(p) for s in a['sections'] for p in s['p']) + len(a.get('outro', ''))
            if a['title'].strip() and 4 <= len(a['sections']) <= 7 and n >= 2800:
                return a
            log(f'  статья: слишком короткая ({n} знаков), повтор')
        except (AttributeError, KeyError, TypeError, ValueError):
            log('  статья: ИИ вернул не тот формат, повтор')
    return None


def frames(item):
    """2 кадра из ролика (35% и 70% длины), вырезаем середину кадра — без промо-плашки сверху и субтитров снизу"""
    src = video_path(item)
    dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', src],
                               capture_output=True, text=True, creationflags=0x08000000).stdout.strip() or 30)
    out = []
    for k, f in enumerate((0.35, 0.7)):
        dst = os.path.join(HERE, 'shots', f"art_{item['id']}_{k}.jpg")
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-ss', f'{dur * f:.2f}', '-i', src, '-frames:v', '1',
                        '-vf', 'crop=1080:900:0:500', '-q:v', '3', dst], creationflags=0x08000000)
        if os.path.exists(dst):
            out.append(dst)
    return out


def _para(pg, text):
    pg.keyboard.insert_text(text.strip()); pg.keyboard.press('Enter'); time.sleep(0.2)


def _image(pg, path):
    """Пустая строка → «+» сбоку → «Загрузите файл» (input[type=file] с картинками)"""
    plus = [b for b in pg.query_selector_all('button') if b.is_visible() and not b.get_attribute('data-testid') and (b.bounding_box() or {}).get('x', 0) > 100]
    plus[-1].click(); time.sleep(1.2)
    pg.locator('input[type=file][accept*="image"]').last.set_input_files(path); time.sleep(6)
    pg.keyboard.press('Control+End'); pg.keyboard.press('Enter'); time.sleep(0.5)


def publish(pg, studio, a, item):
    open_page(pg, studio, '[data-testid=add-publication-button]'); time.sleep(3)
    pg.keyboard.press('Escape'); time.sleep(1)
    pg.click('[data-testid=add-publication-button]'); time.sleep(1.5)
    pg.get_by_text('Написать статью', exact=True).click()
    pg.wait_for_selector('[data-testid=article-publish-btn]', timeout=60000); pg.wait_for_selector('[contenteditable=true]'); time.sleep(3)
    ed = pg.query_selector_all('[contenteditable=true]')
    ed[0].click(); pg.keyboard.insert_text(a['title'].strip()[:120]); time.sleep(0.5)
    ed[1].click()
    imgs = frames(item)
    _para(pg, a['lead'])
    if imgs: _image(pg, imgs[0])
    for k, s in enumerate(a['sections']):
        pg.keyboard.type('## '); pg.keyboard.insert_text(s['h'].strip()); pg.keyboard.press('Enter'); time.sleep(0.2)
        for p in s['p']:
            _para(pg, p)
        if k == len(a['sections']) // 2 and len(imgs) > 1:
            _image(pg, imgs[1])
    if a.get('outro'): _para(pg, a['outro'])
    if a.get('question'): _para(pg, a['question'])
    _para(pg, f'Короткая видеоверсия — в ролике «{item["topic"]}» на канале. Ролик собран в приложении ВидеоРилс: {SITE}')
    time.sleep(4)                               # автосохранение черновика
    submitting()
    pg.click('[data-testid=article-publish-btn]'); time.sleep(3)
    pg.locator('[data-testid=publish-btn]').last.click()
    pg.wait_for_selector('[data-testid=publish-btn]', state='detached', timeout=60000); time.sleep(3)
