"""Стадия 4.5 — проверка живой маршрутизации установленных скиллов.

Гоняет реальные запросы через `claude -p` и считает, какие скиллы фактически вызвались.
В отличие от `run_eval.py` из skill-creator:

  * не создаётся временный command-файл — проверяются РЕАЛЬНО установленные скиллы,
    то есть маршрутизация среди всех скиллов машины, а не эмуляция описания;
  * stdout читается целиком через subprocess.run(timeout=...), без select.select(),
    который на Windows работает только с сокетами и падает с WinError 10093.

★ Главный принцип: инструмент обязан отличать «скилл не сработал» от «я сломан».
   Сломанный измеритель, рисующий правдоподобный процент, опаснее отсутствия измерения:
   он запускает починку исправного скилла. Поэтому при любом сомнении процент НЕ печатается,
   а код возврата ≠ 0 читается как «мне нельзя верить», НИКОГДА как «скилл плохой».

Запуск (без пайпов! `| tail` крадёт код возврата):
  python trigger_check.py <eval.json> <ожидаемое-имя> --out result.json > run.log 2>&1

«Ожидаемое имя» — то, что видит рантайм: для плагина `<ns>:<slug>`, для россыпи `<slug>`.

Коды возврата:
  0 — измерение состоялось, все запросы прошли
  1 — измерение состоялось, есть провалы (чинить скилл)
  2 — измерения НЕ БЫЛО: скилл не установлен, или инструмент себе не доверяет
"""
import json, subprocess, sys, os, argparse
from concurrent.futures import ThreadPoolExecutor

# Запрос для негативного контроля: осмысленный, но не задевающий ни одной методики.
# Если на нём «сработало» много скиллов сразу — врёт парсер, а не маршрутизатор.
NEGATIVE_CONTROL = "Сколько будет 17 умножить на 23? Ответь одним числом."

# Столько разных скиллов в одном ответе — уже не маршрутизация, а поломка разбора.
IMPOSSIBLE_FANOUT = 4


def run_claude(query, model, timeout):
    """Один прогон. Возвращает (список сработавших скиллов, инвентарь или None, аномалия или None)."""
    cmd = ["claude", "-p", query, "--output-format", "stream-json", "--verbose"]
    if model:
        cmd += ["--model", model]
    # CLAUDECODE выставлен, когда скрипт запущен изнутри сессии; вложенный запуск с ним ломается.
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, env=env,
                           cwd=os.path.expanduser("~"))
    except subprocess.TimeoutExpired:
        return [], None, "timeout"
    except FileNotFoundError:
        return [], None, "нет исполняемого файла claude в PATH"

    out = r.stdout.decode("utf-8", errors="replace")
    if not out.strip():
        err = r.stderr.decode("utf-8", errors="replace")[:300]
        return [], None, f"пустой stdout, код {r.returncode}; stderr: {err}"

    fired, inventory = [], None
    for line in out.split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue

        # Инвентарь установленных скиллов. NB: событие init идёт НЕ первым —
        # ему предшествуют hook_started / hook_response. Искать по всему потоку.
        if ev.get("type") == "system" and ev.get("subtype") == "init":
            sk = ev.get("skills")
            if isinstance(sk, list):
                inventory = sk

        # Фактические вызовы. Считаем ТОЛЬКО блоки tool_use с name == "Skill".
        # Регексом по stdout искать нельзя: init перечисляет ВСЕ доступные скиллы,
        # и «не сработало ничего» прочитается как «сработали все» (реальный баг прогона).
        msg = ev.get("message") or {}
        content = msg.get("content") if isinstance(msg, dict) else None
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            if block.get("name") != "Skill":
                continue
            inp = block.get("input") or {}
            s = inp.get("skill") or inp.get("name") or ""
            if s:
                fired.append(s)

    return sorted(set(fired)), inventory, None


def die(verdict, reason, out_path, extra=None):
    """Отказ от измерения. Процент НЕ печатается — иначе его прочитают как оценку скилла."""
    print(f"\n{'=' * 70}\n{verdict}\n{reason}\n{'=' * 70}")
    print("Процент не печатается сознательно: измерения не было.")
    payload = {"status": "invalid", "verdict": verdict, "reason": reason}
    if extra:
        payload.update(extra)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print(f"Вердикт записан: {out_path}")
    sys.exit(2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("eval_set", help="JSON: [{query, should_trigger}, ...]")
    ap.add_argument("expected_slug", help="имя, каким его видит рантайм: <ns>:<slug> или <slug>")
    ap.add_argument("--runs", type=int, default=1, help="прогонов на запрос (claude -p недетерминирован)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--model", default=None)
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--out", default=None, help="куда положить вердикт JSON (настоятельно рекомендуется)")
    ap.add_argument("--skip-controls", action="store_true",
                    help="пропустить предусловие и негативный контроль (для отладки, не для приёмки)")
    a = ap.parse_args()

    items = json.load(open(a.eval_set, encoding="utf-8"))
    if not items:
        die("ПУСТОЙ НАБОР", f"{a.eval_set} не содержит запросов", a.out)

    # ── Контроль 1: предусловие ─────────────────────────────────────────────
    # Отделяет «не установлен» от «не маршрутизируется» ДО измерения.
    if not a.skip_controls:
        print("Контроль 1/2 — предусловие: скилл вообще установлен?")
        _, inventory, anomaly = run_claude(NEGATIVE_CONTROL, a.model, a.timeout)
        if anomaly:
            die("ИНСТРУМЕНТ СЛОМАН", f"пробный запуск не состоялся: {anomaly}", a.out)
        if inventory is None:
            die("ИНСТРУМЕНТ СЛОМАН",
                "в потоке нет события system/init — формат вывода claude изменился, "
                "парсер устарел и его результатам верить нельзя", a.out)
        if a.expected_slug not in inventory:
            near = [s for s in inventory if a.expected_slug.split(":")[-1] in s]
            die("НЕ УСТАНОВЛЕНО",
                f"скилла «{a.expected_slug}» нет среди {len(inventory)} установленных.\n"
                f"Похожие имена: {near or '—'}\n"
                f"Проверьте: упаковку, /reload-plugins, полное имя <плагин>:<скилл>.",
                a.out, {"inventory_size": len(inventory), "near_matches": near})
        print(f"  ✓ найден среди {len(inventory)} установленных скиллов")

        # ── Контроль 2: негативный контроль ─────────────────────────────────
        # Ловит враньё парсера: на арифметике не может сработать полпачки.
        print("Контроль 2/2 — негативный контроль: парсер не выдумывает срабатывания?")
        fired_neg, _, anomaly = run_claude(NEGATIVE_CONTROL, a.model, a.timeout)
        if anomaly:
            die("ИНСТРУМЕНТ СЛОМАН", f"негативный контроль не состоялся: {anomaly}", a.out)
        if len(fired_neg) >= IMPOSSIBLE_FANOUT:
            die("ПАРСЕР ВРЁТ",
                f"на арифметическом запросе «сработало» {len(fired_neg)} скиллов: {fired_neg}.\n"
                f"Столько одновременных вызовов невозможно — разбор читает инвентарь "
                f"как срабатывания.", a.out, {"negative_control_fired": fired_neg})
        if fired_neg:
            print(f"  ⚠ на контрольном запросе сработало: {fired_neg} — не блокирует, но странно")
        else:
            print("  ✓ ничего не сработало, как и ожидалось")

    # ── Измерение ───────────────────────────────────────────────────────────
    print(f"\nИзмерение: {len(items)} запросов × {a.runs} прогон(ов)\n")
    jobs = [(i, it, r) for i, it in enumerate(items) for r in range(a.runs)]

    def work(job):
        i, it, _ = job
        fired, _, anomaly = run_claude(it["query"], a.model, a.timeout)
        return i, fired, anomaly

    tally = {i: [] for i in range(len(items))}
    anomalies = []
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        for i, fired, anomaly in ex.map(work, jobs):
            if anomaly:
                anomalies.append({"query": items[i]["query"][:80], "anomaly": anomaly})
            tally[i].append(fired)

    # Больше трети прогонов не состоялись — считать по остатку нельзя.
    if len(anomalies) > len(jobs) / 3:
        die("ИЗМЕРЕНИЕ НЕ СОСТОЯЛОСЬ",
            f"{len(anomalies)} из {len(jobs)} прогонов упали (таймауты, пустой вывод). "
            f"Считать процент по остатку значит соврать.", a.out, {"anomalies": anomalies})

    rows, ok = [], 0
    for i, it in enumerate(items):
        runs = tally[i]
        hits = sum(1 for f in runs if a.expected_slug in f)
        rate = hits / len(runs)
        want = it["should_trigger"]
        passed = (rate >= 0.5) if want else (rate == 0)
        ok += passed
        others = sorted({s for f in runs for s in f if s != a.expected_slug})
        rows.append({"query": it["query"], "should_trigger": want, "rate": rate,
                     "pass": passed, "other_skills": others})
        mark = "OK  " if passed else "FAIL"
        oth = f"  [ещё: {', '.join(others)}]" if others else ""
        print(f"{mark} want={str(want):5s} rate={rate:.2f}  {it['query'][:64]}{oth}")

    # ── Контроль 4: эвристика нулей, последний рубеж ─────────────────────────
    # Недостаточна сама по себе (ложные позитивы она не ловит), потому и последняя.
    musts = [r for r in rows if r["should_trigger"]]
    if musts and all(r["rate"] == 0 for r in musts):
        die("ПОДОЗРЕНИЕ НА ПОЛОМКУ",
            f"все {len(musts)} обязательных запросов дали ровно ноль. Скилл установлен "
            f"(предусловие прошло), значит вероятнее сломан разбор или запуск, "
            f"чем описание скилла. Проверьте инструмент прежде, чем править скилл.",
            a.out, {"rows": rows})

    print(f"\nИТОГО: {ok}/{len(items)} ({ok / len(items):.0%})")
    if anomalies:
        print(f"⚠ аномалий при прогоне: {len(anomalies)} — результат считан по остальным")

    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"status": "valid", "skill": a.expected_slug,
                       "score": f"{ok}/{len(items)}", "anomalies": anomalies,
                       "rows": rows}, f, ensure_ascii=False, indent=2)
        print(f"Вердикт записан: {a.out}")

    sys.exit(0 if ok == len(items) else 1)


if __name__ == "__main__":
    main()
