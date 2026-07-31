"""Проверка frontmatter собранного скилла. Без внешних зависимостей.

Зачем свой, если есть quick_validate.py у skill-creator: тот лежит внутри плагина, который
установлен не у всех, и путь к нему зависит от версии маркетплейса. Здесь проверяется ровно то,
из-за чего скилл не грузится, и работает это везде, где есть Python 3.

Запуск:
  python scripts/validate_frontmatter.py <каталог-скилла> [ещё каталоги...]
  python scripts/validate_frontmatter.py books/<slug>/*/

Коды возврата: 0 — всё валидно, 1 — есть ошибки.
"""
import sys, os, re

# Ровно эти ключи допускаются в КОРНЕ frontmatter. Всё служебное — внутрь metadata:.
ALLOWED_ROOT = {"name", "description", "metadata", "allowed-tools", "license", "compatibility"}
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
DESC_SOFT_LIMIT = 500  # не ошибка, но повод переписать: длинное описание размывает триггер


def split_frontmatter(text):
    """Возвращает (строки frontmatter, ошибка или None). YAML не парсим — не нужен."""
    if not text.startswith("---"):
        return None, "файл не начинается с '---': frontmatter отсутствует"
    end = text.find("\n---", 3)
    if end == -1:
        return None, "frontmatter не закрыт вторым '---'"
    return text[3:end].split("\n"), None


def root_keys(lines):
    """Ключи нулевого отступа. Строки внутри блочных значений (| и >) пропускаем."""
    keys, in_block = [], False
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indented = line[0] in " \t"
        if in_block and indented:
            continue
        in_block = False
        if indented:
            continue
        m = re.match(r"^([A-Za-z0-9_-]+)\s*:(.*)$", line)
        if not m:
            continue
        keys.append(m.group(1))
        if m.group(2).strip() in ("|", ">", "|-", ">-", "|+", ">+"):
            in_block = True
    return keys


def value_of(lines, key):
    """Значение ключа как одна строка — хватает и для inline, и для блочного вида."""
    out, capturing, inline = [], False, None
    for line in lines:
        m = re.match(rf"^{re.escape(key)}\s*:(.*)$", line)
        if m:
            rest = m.group(1).strip()
            if rest in ("|", ">", "|-", ">-", "|+", ">+"):
                capturing = True
            else:
                inline = rest.strip("\"'")
            continue
        if capturing:
            if line and line[0] in " \t":
                out.append(line.strip())
            elif line.strip():
                break
    return inline if inline is not None else " ".join(out)


def check(skill_dir):
    """Возвращает (ошибки, предупреждения)."""
    errors, warnings = [], []
    path = os.path.join(skill_dir, "SKILL.md")
    if not os.path.isfile(path):
        return [f"нет файла {path}"], []

    with open(path, encoding="utf-8") as f:
        text = f.read()

    lines, err = split_frontmatter(text)
    if err:
        return [err], []

    keys = root_keys(lines)
    extra = [k for k in keys if k not in ALLOWED_ROOT]
    if extra:
        errors.append(
            f"лишние ключи в КОРНЕ frontmatter: {', '.join(extra)}. "
            f"Служебное переносится внутрь metadata:. Разрешены только: "
            f"{', '.join(sorted(ALLOWED_ROOT))}")

    for required in ("name", "description"):
        if required not in keys:
            errors.append(f"нет обязательного поля {required}")

    name = value_of(lines, "name")
    if name:
        if not NAME_RE.match(name):
            errors.append(f"name «{name}» не подходит под ^[a-z0-9]+(-[a-z0-9]+)*$ "
                          f"(нижний регистр, дефисы; двоеточие недопустимо — "
                          f"плагин:скилл собирает рантайм)")
        folder = os.path.basename(os.path.abspath(skill_dir))
        if folder != name:
            errors.append(f"имя каталога «{folder}» не совпадает с name «{name}» — "
                          f"хост такой скилл не увидит")

    desc = value_of(lines, "description")
    if not desc:
        errors.append("description пуст: по нему решается, вызовется скилл или нет")
    elif len(desc) > DESC_SOFT_LIMIT:
        warnings.append(f"description длиной {len(desc)} знаков — длинное описание размывает "
                        f"триггер; ориентир ~300")

    if "{{" in text:
        warnings.append("в файле остались {{плейсхолдеры}} из шаблона")

    return errors, warnings


def main():
    targets = [d for d in sys.argv[1:] if os.path.isdir(d)]
    if not targets:
        print("Укажите каталоги скиллов: python validate_frontmatter.py <каталог> [...]")
        sys.exit(1)

    bad = 0
    for d in targets:
        errors, warnings = check(d)
        label = os.path.basename(os.path.abspath(d))
        if errors:
            bad += 1
            print(f"[БРАК] {label}")
            for e in errors:
                print(f"    ✗ {e}")
        else:
            print(f"[ок]   {label}")
        for w in warnings:
            print(f"    ⚠ {w}")

    print(f"\nПроверено: {len(targets)}, с ошибками: {bad}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
