# Хук ролика VideoRils: приём первой фразы для сценария + надпись-хук сверху кадра в первые секунды.
# Приёмы и подачи — по разбору залетевших Shorts (ресёрч топовых роликов, 10.2026).
# Каждый ролик получает свою пару «приём × подача», последние ролики не повторяются ни по одной оси.
import os, random, re, subprocess
from common import CFG, HERE

FONTS = CFG.get('fonts_dir') or os.path.join(HERE, 'fonts')   # Montserrat / Oswald .ttf

HOOK_MOVES = [
    'цифра-шок первой фразой: конкретное число из темы, без вступления',
    'миф → правда: «все думают, что X. На самом деле — Y»',
    'прямое обращение: «если ты ведёшь блог — это про тебя»',
    'вопрос «почему» про то, что зритель делает каждый день и не замечает',
    'запрет: «никогда не делай X в первых секундах ролика» — и тут же почему',
    'середина действия: начать так, будто разговор уже идёт («…и вот поэтому ты листаешь дальше»)',
    'проверка зрителя: «у тебя три секунды, чтобы заметить подвох» / «угадай, что сработает»',
    'контраст «ожидание/реальность» одной фразой',
    'тайна: «есть один приём, из-за которого ты смотришь этот ролик прямо сейчас»',
    'спорное утверждение, с которым хочется поспорить в комментариях',
    'выгода: «этот приём удерживает зрителя вдвое дольше» — без выдуманных цифр, если нет факта, без числа',
    'признание от первого лица: «я годами делал это неправильно»',
    'странный факт об обычной вещи (лента, лайк, уведомление, обложка)',
    'сравнение с известным: «твой мозг в ленте — как …»',
    'стоп-слово первой фразой: «Стоп.» — и сразу конкретная деталь',
    'эксперимент: «учёные проверили, что происходит, когда…»',
    'обещание результата: «за 30 секунд объясню, почему…»',
    'анти-совет: «как гарантированно потерять зрителя» — от обратного',
]

# надпись-хук: marker — чёрное на жёлтом маркере; blackbox — белое на чёрной плашке; plain — чистый белый с тенью;
# twotone — первое слово жёлтым, крупно; redtitle — красный заголовок; none — хук только голосом
HOOK_LOOKS = ['marker', 'blackbox', 'plain', 'twotone', 'redtitle', 'none']
_STYLES = {
    'marker':   'Style: H,Montserrat,90,&H00111111,&H00111111,&H0000E5FF,&H0000E5FF,-1,0,0,0,100,100,0,0,3,16,0,8,80,80,{mv},1',
    'blackbox': 'Style: H,Arial,80,&H00FFFFFF,&H00FFFFFF,&H30000000,&H30000000,-1,0,0,0,100,100,0,0,3,18,0,8,80,80,{mv},1',
    'plain':    'Style: H,Montserrat,88,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,3,6,8,70,70,{mv},1',
    'twotone':  'Style: H,Montserrat,120,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,7,0,8,60,60,{mv},1',
    'redtitle': 'Style: H,Oswald,148,&H002D2DE6,&H002D2DE6,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,3,8,60,60,{mv},1',
}
TOP = 380        # отступ сверху: ниже бегущей строки-промо (она около 270 px)


def pick(recent, pool, k):
    """Случайный элемент, которого не было в последних k роликах"""
    fresh = [x for x in pool if x not in recent[-k:]]
    return random.choice(fresh or pool)


def _ts(t):
    h, t = divmod(t, 3600); m, s = divmod(t, 60)
    return f'{int(h)}:{int(m):02d}:{s:05.2f}'


def _text(look, text):
    text = re.sub(r'\s+', ' ', text).strip().rstrip('.')
    if look in ('twotone', 'redtitle'):
        text = text.upper()
    if look == 'twotone':                        # первое слово жёлтое, остальное белое
        w = text.split(' ', 1)
        text = r'{\c&H00E5FF&}' + w[0] + r'{\c&HFFFFFF&}' + (r'\N' + w[1] if len(w) > 1 else '')
    anim = r'{\fad(180,150)}' if look == 'plain' else r'{\fscx60\fscy60\t(0,160,\fscx106\fscy106)\t(160,260,\fscx100\fscy100)\fad(0,150)}'
    return anim + text


def burn(src, dst, look, text, dur=3.0):   # 3 с — ровно до выхода промо-плашки (generate.PROMO_FROM)
    """Надпись-хук поверх готового ролика (звук копируется без перекодирования)"""
    if look == 'none' or not text:
        os.replace(src, dst); return
    ass = os.path.splitext(dst)[0] + '_hook.ass'
    with open(ass, 'w', encoding='utf-8') as f:
        f.write('\n'.join(['[Script Info]', 'ScriptType: v4.00+', 'PlayResX: 1080', 'PlayResY: 1920', 'WrapStyle: 0', '',
                           '[V4+ Styles]',
                           'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',
                           _STYLES[look].format(mv=TOP), '',
                           '[Events]', 'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text',
                           f'Dialogue: 1,{_ts(0)},{_ts(dur)},H,,0,0,0,,{_text(look, text)}', '']))
    esc = lambda p: p.replace('\\', '/').replace(':', r'\:')
    r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-vf', f"ass='{esc(ass)}':fontsdir='{esc(FONTS)}'",
                        '-c:v', 'libx264', '-preset', 'medium', '-crf', '21', '-pix_fmt', 'yuv420p', '-c:a', 'copy', '-movflags', '+faststart', dst],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    os.remove(ass)
    if r.returncode or not os.path.exists(dst):
        raise RuntimeError('надпись-хук: ' + r.stderr[-300:])
    os.remove(src)
