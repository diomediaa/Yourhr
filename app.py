# -*- coding: utf-8 -*-
"""
Точка входа HR-системы: FastAPI-сервер поверх CSV с вакансиями.
Запуск: uvicorn app:app --reload --port 8000
Документация API: http://127.0.0.1:8000/docs
"""

import csv
import re
import os
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from typing import Optional

load_dotenv()

CSV_PATH = os.getenv("CSV_PATH", "vacancies.csv")

# Названия колонок в CSV (как у тебя в файле)
COLS = {
    "id": None,              # id-колонки нет — достаём номер из ссылки
    "title": "Название",
    "company": "Компания",
    "skills": None,          # колонки со навыками в CSV нет — отдаём пустой список
    "salary_raw": "Зарплата",
    "link": "Ссылка",
}

NUM_RE = re.compile(r"\d[\d\s\u00a0]+")

app = FastAPI(
    title="YourHR API",
    description="API вакансий: список, поиск, фильтры, статистика",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5500",
        "http://localhost:5500",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def parse_salary(raw):
    """'100 000 – 250 000 ₽ за месяц' -> (100000, 250000);
    'от 300 000 ₽' -> (300000, None); 'Зарплата не указана' -> (None, None)."""
    if not raw:
        return None, None
    nums = [int(re.sub(r"\s+", "", n)) for n in NUM_RE.findall(raw)]
    if not nums:
        return None, None
    if len(nums) >= 2:
        return nums[0], nums[1]
    # одно число: «от X» — минимум; «до X» — максимум
    if "от" in raw:
        return nums[0], None
    return None, nums[0]



def extract_id(link):
    """https://ufa.hh.ru/vacancy/132620965?... -> 132620965"""
    if not link:
        return None
    m = re.search(r"/vacancy/(\d+)", link)
    return int(m.group(1)) if m else None


def load_rows():
    """Читает CSV, парсит зарплаты, достаёт id, убирает дубли по ссылке."""
    if not os.path.exists(CSV_PATH):
        raise RuntimeError(f"Файл {CSV_PATH} не найден рядом с app.py")
    with open(CSV_PATH, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    seen = set()
    result = []
    for r in rows:
        link = r.get(COLS["link"]) or ""
        key = link.split("?")[0]  # отрезаем query — повторные парсинги дают одинаковые вакансии
        if key and key in seen:
            continue
        seen.add(key)

        sal_from, sal_to = parse_salary(r.get(COLS["salary_raw"]))
        result.append({
            "id": extract_id(link),
            "title": (r.get(COLS["title"]) or "").strip(),
            "company": (r.get(COLS["company"]) or "").strip(),
            "salary_from": sal_from,
            "salary_to": sal_to,
            "salary_raw": (r.get(COLS["salary_raw"]) or "").strip(),
            "link": link,
            "skills": [],
        })
    return result


@app.get("/")
def root():
    return {"service": "YourHR API", "docs": "/docs",
            "endpoints": ["/vacancies", "/vacancies/{id}", "/stats/salary"]}


@app.get("/vacancies")
def list_vacancies(
    q: Optional[str] = Query(None, description="поиск по названию"),
    company: Optional[str] = Query(None, description="фильтр по компании"),
    salary_from: Optional[int] = Query(None, description="минимальная зарплата"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    """Список вакансий с фильтрами. Пример: /vacancies?q=Python&company=Тензор"""
    items = load_rows()

    if q:
        needle = q.lower()
        items = [r for r in items if needle in r["title"].lower()]
    if company:
        items = [r for r in items
                 if company.lower() in r["company"].lower()]
    if salary_from is not None:
        items = [r for r in items
                 if (r["salary_from"] or r["salary_to"] or 0) >= salary_from]

    total = len(items)
    items = items[offset:offset + limit]
    return {"total": total, "limit": limit, "offset": offset, "items": items}


@app.get("/vacancies/{vacancy_id}")
def get_vacancy(vacancy_id: int):
    """Одна вакансия по числовому id из ссылки hh.ru."""
    for r in load_rows():
        if r["id"] == vacancy_id:
            return r
    raise HTTPException(status_code=404, detail="Вакансия не найдена")


@app.get("/stats/salary")
def salary_stats():
    """Средняя, минимальная и максимальная зарплата."""
    rows = [r for r in load_rows() if r["salary_from"] or r["salary_to"]]
    if not rows:
        return {"message": "в файле нет вакансий с зарплатой"}
    froms = [r["salary_from"] for r in rows if r["salary_from"]]
    tos = [r["salary_to"] for r in rows if r["salary_to"]]
    return {
        "vacancies_with_salary": len(rows),
        "avg_from": round(sum(froms) / len(froms)) if froms else None,
        "avg_to": round(sum(tos) / len(tos)) if tos else None,
        "min_from": min(froms) if froms else None,
        "max_to": max(tos) if tos else None,
    }
