"""Работа с проваленными вакансиями: повторная обработка и файл-накопитель."""
import os

FAILED_FILE = "failed_links.txt"


def write_failed_links(failed):
    """Сохраняет неразобранные вакансии в файл: ссылка + название через таб."""
    if not failed:
        return
    mode = "a" if os.path.exists(FAILED_FILE) else "w"
    with open(FAILED_FILE, mode, encoding="utf-8") as f:
        for item in failed:
            f.write(f"{item['link']}\t{item['title']}\n")
    print(f"Неразобранных сохранено в {FAILED_FILE}: {len(failed)}")


def load_failed_links():
    """Читает файл провалов обратно в список (для догоняющего прогона).
    Если файла нет — возвращает пустой список."""
    if not os.path.exists(FAILED_FILE):
        return []
    result = []
    with open(FAILED_FILE, encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t", 1)
            if len(parts) == 2 and parts[0].strip():
                result.append({"link": parts[0].strip(), "title": parts[1]})
    return result


def retry_failed(enrich_func, failed):
    """Повторная попытка разобрать провалы через тот же пул Хромов.
    enrich_func — функция enrich_batch_parallel из основного файла.
    Возвращает (разобранные, оставшиеся провалы)."""
    if not failed:
        return [], []
    print(f"\nПровалов с первого захода: {len(failed)}. Пробуем ещё раз...")
    retry_batch = [(f["link"], f["title"]) for f in failed]
    enriched, still_failed = enrich_func(retry_batch)
    print(f"Повтор вернул: разобрано {len(enriched)}, снова провалено {len(still_failed)}")
    return enriched, still_failed
