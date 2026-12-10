"""Convert local original lesson slides into static, distributable handouts."""

import json
import re
from pathlib import Path

from bs4 import BeautifulSoup

from app.materials import cleaner

ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / 'backend' / 'seed'

EXAMPLES = [
    ('Как классифицировать векторный процессор по Флинну?', 'SIMD: одна команда применяется параллельно к нескольким данным.'),
    ('Зачем распределённой системе дублировать данные?', 'Реплики позволяют продолжить работу при отказе узла, но требуют согласовывать изменения.'),
    ('Какие имена найдёт маска *.txt?', 'Она выбирает имена с расширением txt: notes.txt подходит, notes.txt.bak — нет.'),
    ('Сколько времени передаётся 24 Мбит по каналу 6 Мбит/с?', '24 ÷ 6 = 4 секунды без учёта накладных расходов.'),
    ('Что делает термостат при цели 20 °C и измерении 17 °C?', 'Он включает нагрев; следующее измерение сообщает, приблизилась ли температура к цели.'),
    ('Разверните 231₄ по степеням основания.', '2 × 4² + 3 × 4 + 1 = 45.'),
    ('Как записать 7B₁₆ в двоичной системе?', '7 → 0111, B → 1011. Вместе 01111011₂.'),
    ('Сколько места занимает «AЖ🙂» в UTF-8?', '1 + 2 + 4 = 7 байт.'),
    ('Сколько байт занимает секунда моно PCM 8000 Гц и 16 бит?', '8000 × 16 × 1 ÷ 8 = 16 000 байт без заголовка.'),
]


def transform(source: str, example: tuple[str, str]) -> str:
    source = source.replace('3₄ × 2₄ = 12₁₀ = 30₄', '3₄ × 2₄ = 6₁₀ = 12₄')
    doc = BeautifulSoup(source, 'html.parser')
    body = doc.body or doc
    for node in body.select('nav, footer, script, style, form, .controls, .demo, svg, [role="navigation"], #calculator'):
        if node.parent is not None:
            node.decompose()
    for button in body.select('button[data-reveal]'):
        answer = body.find(id=button['data-reveal'])
        if answer is not None:
            details = doc.new_tag('details')
            heading = doc.new_tag('summary')
            heading.string = button.get_text(' ', strip=True)
            details.append(heading)
            details.append(answer.extract())
            button.replace_with(details)
    for answer in body.select('button.opt'):
        p = doc.new_tag('p')
        p.string = answer.get_text(' ', strip=True) + (' (верно)' if answer.has_attr('data-ok') else '')
        answer.replace_with(p)
    details = doc.new_tag('details')
    heading, text = doc.new_tag('summary'), doc.new_tag('p')
    heading.string, text.string = example
    details.extend([heading, text])
    body.append(details)
    return cleaner.clean(re.sub(r"\$\{\s*'[^']*'\.repeat\(\d+\)\s*\}", '', body.decode_contents())).strip() + '\n'


def main():
    manifest = json.loads((SEED / 'manifest.json').read_text(encoding='utf-8'))
    lectures = [entry for entry in manifest if entry['kind'] == 'lecture']
    for entry, example in zip(lectures, EXAMPLES, strict=True):
        source = (ROOT / 'lessons' / entry['source']).read_text(encoding='utf-8-sig')
        path = SEED / entry['file']
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(transform(source, example), encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main()
